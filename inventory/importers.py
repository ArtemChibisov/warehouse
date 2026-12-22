"""One-time import of the customer's 2026 inventory tabs from an xlsx export (research F-1…F-8).

Layout of the source:
* ``Префиксы помещений 2026``: room name in column A, code prefix in column B; a free-text
  status legend follows the rooms and has nothing in column B.
* ``Этаж N NB``: header row 1; a row with text in column A is a room header (``Учительская
  TCH-NB``), item rows below it leave column A empty; column B is the inventory code, column C
  the description; column D (``Количество``) is a sequence number and is ignored (F-7). One tab
  puts the first item on the header row itself.
"""

import re
from dataclasses import dataclass, field

from django.db import transaction

from .codes import normalize_code
from .models import Item, Room

PREFIX_TAB = "Префиксы помещений 2026"
FLOOR_TAB = re.compile(r"^Этаж (\d+) NB$")


@dataclass
class ParsedRoom:
    name: str
    prefix: str
    floor: int | None = None


@dataclass
class ParsedItem:
    code: str
    raw_code: str
    description: str
    room_name: str | None
    tab: str
    row: int


@dataclass
class ImportResult:
    rooms: list[ParsedRoom] = field(default_factory=list)
    items: list[ParsedItem] = field(default_factory=list)
    changed_codes: list[tuple[str, str]] = field(default_factory=list)
    unknown_headers: list[tuple[str, int, str]] = field(default_factory=list)
    skipped: list[tuple[str, int, str]] = field(default_factory=list)
    created: int = 0
    updated: int = 0

    def report(self) -> str:
        lines = [
            f"rooms: {len(self.rooms)}",
            f"items: {len(self.items)} (created {self.created}, updated {self.updated})",
            f"codes changed by normalisation: {len(self.changed_codes)}",
            f"unknown room headers: {len(self.unknown_headers)}",
            f"skipped rows: {len(self.skipped)}",
            "",
            "## Codes changed by normalisation (raw -> stored)",
            *(f"{raw!r} -> {code}" for raw, code in self.changed_codes),
            "",
            "## Unknown room headers (items below them have no room)",
            *(f"{tab} row {row}: {text!r}" for tab, row, text in self.unknown_headers),
            "",
            "## Skipped rows",
            *(f"{tab} row {row}: {reason}" for tab, row, reason in self.skipped),
            "",
            "## Rooms without items on the floor tabs (floor unknown)",
            *(f"{r.name} ({r.prefix})" for r in self.rooms if r.floor is None),
        ]
        return "\n".join(lines) + "\n"


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _cells(row, n=3):
    row = list(row) + [None] * n
    return [_text(v) for v in row[:n]]


def parse_rooms(sheet) -> list[ParsedRoom]:
    rooms = []
    for row in sheet.iter_rows(values_only=True):
        name, prefix = _cells(row, 2)
        if name and prefix:
            rooms.append(ParsedRoom(name=name, prefix=normalize_code(prefix).strip("-")))
    return rooms


def match_room(header: str, rooms: list[ParsedRoom]) -> ParsedRoom | None:
    """Room for a header row: the longest room name the header starts with, else a prefix token."""
    by_name = [r for r in rooms if header.startswith(r.name)]
    if by_name:
        return max(by_name, key=lambda r: len(r.name))
    tokens = set(normalize_code(header).split(" "))
    by_prefix = [r for r in rooms if r.prefix in tokens]
    return by_prefix[0] if len(by_prefix) == 1 else None


def parse_workbook(workbook) -> ImportResult:
    if PREFIX_TAB not in workbook.sheetnames:
        raise ValueError(f"tab {PREFIX_TAB!r} not found")
    result = ImportResult(rooms=parse_rooms(workbook[PREFIX_TAB]))
    floor_tabs = [
        (name, int(m.group(1))) for name in workbook.sheetnames if (m := FLOOR_TAB.match(name))
    ]
    if not floor_tabs:
        raise ValueError("no floor tabs ('Этаж N NB') found")
    seen: dict[str, ParsedItem] = {}
    for tab, floor in floor_tabs:
        room = None
        for row_no, row in enumerate(workbook[tab].iter_rows(values_only=True), start=1):
            header, raw_code, description = _cells(row)
            if row_no == 1 and raw_code.startswith("Инвентарный"):
                continue
            if header:
                room = match_room(header, result.rooms)
                if room is None:
                    result.unknown_headers.append((tab, row_no, header))
                elif room.floor is None:
                    room.floor = floor
            if not raw_code:
                if description:
                    result.skipped.append((tab, row_no, f"no inventory code: {description!r}"))
                continue
            code = normalize_code(raw_code)
            if not code:
                result.skipped.append(
                    (tab, row_no, f"code is empty after normalisation: {raw_code!r}")
                )
                continue
            if code in seen:
                first = seen[code]
                result.skipped.append(
                    (tab, row_no, f"duplicate of {code} ({first.tab} row {first.row})")
                )
                continue
            if code != raw_code:
                result.changed_codes.append((raw_code, code))
            item = ParsedItem(
                code=code,
                raw_code=raw_code,
                description=description,
                room_name=room.name if room else None,
                tab=tab,
                row=row_no,
            )
            seen[code] = item
            result.items.append(item)
    return result


@transaction.atomic
def apply_import(result: ImportResult, dry_run: bool = False) -> ImportResult:
    """Write rooms and items; re-running updates existing rows by name / inventory code.

    A value the workbook does not know (a room with no items, so no floor; an item under an
    unrecognised header, so no room) is never written over a stored one: an admin may have filled
    it in by hand since the last run.
    """
    from sync.signals import bulk_changes

    with bulk_changes():
        _write(result)
    if dry_run:
        transaction.set_rollback(True)
    return result


def _write(result: ImportResult) -> None:
    rooms = {}
    for parsed in result.rooms:
        defaults = {"prefix": parsed.prefix}
        if parsed.floor is not None:
            defaults["floor"] = parsed.floor
        rooms[parsed.name], _ = Room.objects.update_or_create(name=parsed.name, defaults=defaults)
    for parsed in result.items:
        defaults = {"description": parsed.description}
        room = rooms.get(parsed.room_name)
        if room is not None:
            defaults["room"] = room
        _, created = Item.objects.update_or_create(inventory_code=parsed.code, defaults=defaults)
        if created:
            result.created += 1
        else:
            result.updated += 1
