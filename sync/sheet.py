"""The app's own tab in the customer's spreadsheet (D-2): one row per item, fixed columns.

``GspreadSheetClient`` holds all the logic (header check, finding a row by id, append, delete);
it talks to anything with the small subset of the gspread ``Worksheet`` API used here, so tests run
the same client over an in-memory worksheet (``sync.fake_sheet.FakeWorksheet``).
"""

from dataclasses import astuple, dataclass, field

from django.conf import settings

from inventory.codes import normalize_code

HEADER = [
    "id",
    "inventory_code",
    "type_code",
    "type_name",
    "room_prefix",
    "room_name",
    "floor",
    "description",
    "photo_url",
    "updated_at",
]
# Columns the customer may edit; the rest are derived from the database and ignored on read-back.
EDITABLE = ("inventory_code", "type_code", "room_prefix", "description", "photo_url")
_CODE_COLUMNS = ("inventory_code", "type_code", "room_prefix")


class ProtectedSheetError(Exception):
    """GOOGLE_SHEET_ID names a spreadsheet the app must not touch (D-20)."""


class SheetHeaderError(Exception):
    """The tab's first row is not the expected header: refuse to read or write it."""


@dataclass(frozen=True)
class SheetRow:
    id: str
    inventory_code: str = ""
    type_code: str = ""
    type_name: str = ""
    room_prefix: str = ""
    room_name: str = ""
    floor: str = ""
    description: str = ""
    photo_url: str = ""
    updated_at: str = ""
    # 1-based sheet row; set when read from the sheet, not part of the row's value.
    row_number: int | None = field(default=None, compare=False)

    def to_values(self) -> list[str]:
        return list(astuple(self)[: len(HEADER)])

    @classmethod
    def from_values(cls, values: list, row_number: int | None = None) -> "SheetRow":
        """Parse a sheet row: pad short rows, trim cells, normalise code columns."""
        cells = [("" if v is None else str(v).strip()) for v in values[: len(HEADER)]]
        cells += [""] * (len(HEADER) - len(cells))
        data = dict(zip(HEADER, cells, strict=True))
        for column in _CODE_COLUMNS:
            data[column] = normalize_code(data[column])
        return cls(**data, row_number=row_number)

    def item_id(self) -> int | None:
        """Database id of the row: None for a new row, ValueError for a malformed id."""
        if not self.id:
            return None
        if not self.id.isdigit():
            raise ValueError(f"malformed id {self.id!r}")
        return int(self.id)

    def editable(self) -> dict[str, str]:
        return {name: getattr(self, name) for name in EDITABLE}


def item_to_row(item) -> SheetRow:
    item_type, room = item.item_type, item.room
    return SheetRow(
        id=str(item.pk),
        inventory_code=item.inventory_code,
        type_code=item_type.code if item_type else "",
        type_name=item_type.name if item_type else "",
        room_prefix=room.prefix if room else "",
        room_name=room.name if room else "",
        floor="" if room is None or room.floor is None else str(room.floor),
        description=item.description,
        photo_url=item.photo_url,
        updated_at=item.updated_at.isoformat(timespec="seconds") if item.updated_at else "",
    )


class GspreadSheetClient:
    """Reads and writes the app tab. All values are written RAW: no formulas, no number parsing."""

    def __init__(self, worksheet):
        self.ws = worksheet

    # -- reading -------------------------------------------------------------------------------

    def _check_header(self, first_row: list) -> None:
        actual = [str(v).strip() for v in first_row]
        while actual and not actual[-1]:
            actual.pop()
        if actual != HEADER:
            raise SheetHeaderError(
                f"unexpected header in the app tab: {actual!r}, expected {HEADER!r}"
            )

    def read_all(self) -> list[SheetRow]:
        values = self.ws.get_all_values()
        if not values:
            raise SheetHeaderError("the app tab is empty: no header row")
        self._check_header(values[0])
        return [
            SheetRow.from_values(row, row_number=number)
            for number, row in enumerate(values[1:], start=2)
            if any(str(cell).strip() for cell in row)
        ]

    def _find_row_number(self, item_id: int) -> int | None:
        target = str(item_id)
        for number, value in enumerate(self.ws.col_values(1), start=1):
            if number > 1 and str(value).strip() == target:
                return number
        return None

    def find_row_number(self, row_id: str, inventory_code: str = "") -> int | None:
        """Current number of the row with this id; a row without an id is matched by its code.

        Rows shift when others are deleted, so a row reported by a reconcile is looked up again
        when the admin acts on it.
        """
        for row in self.read_all():
            if row.id != row_id:
                continue
            if row_id or row.inventory_code == normalize_code(inventory_code):
                return row.row_number
        return None

    # -- writing -------------------------------------------------------------------------------

    def write_row(self, number: int, row: SheetRow) -> None:
        self.ws.update(range_name=f"A{number}", values=[row.to_values()], value_input_option="RAW")

    def delete_row_number(self, number: int) -> None:
        self.ws.delete_rows(number)

    def ensure_header(self) -> None:
        first = self.ws.row_values(1)
        if not any(str(v).strip() for v in first):
            self.ws.update(range_name="A1", values=[HEADER], value_input_option="RAW")
            return
        self._check_header(first)

    def upsert(self, row: SheetRow) -> None:
        self.ensure_header()
        number = self._find_row_number(int(row.id))
        if number is None:
            self.ws.append_row(row.to_values(), value_input_option="RAW")
        else:
            self.ws.update(
                range_name=f"A{number}", values=[row.to_values()], value_input_option="RAW"
            )

    def upsert_many(self, rows: list[SheetRow]) -> None:
        """Bulk upsert: one read of the id column, one batch update, one append."""
        if not rows:
            return
        self.ensure_header()
        numbers = {
            str(value).strip(): number
            for number, value in enumerate(self.ws.col_values(1), start=1)
            if number > 1 and str(value).strip()
        }
        updates, appends = [], []
        for row in rows:
            number = numbers.get(row.id)
            if number is None:
                appends.append(row.to_values())
            else:
                updates.append({"range": f"A{number}", "values": [row.to_values()]})
        if updates:
            self.ws.batch_update(updates, value_input_option="RAW")
        if appends:
            self.ws.append_rows(appends, value_input_option="RAW")

    def delete(self, item_id: int) -> None:
        self.ensure_header()
        number = self._find_row_number(item_id)
        if number is not None:
            self.ws.delete_rows(number)

    def replace_all(self, rows: list[SheetRow]) -> None:
        """One batch write of the whole tab (initial fill)."""
        self.ws.clear()
        self.ws.update(
            range_name="A1",
            values=[HEADER] + [row.to_values() for row in rows],
            value_input_option="RAW",
        )


def _open_worksheet():
    import gspread

    client = gspread.service_account(filename=settings.GOOGLE_SERVICE_ACCOUNT_FILE)
    spreadsheet = client.open_by_key(settings.GOOGLE_SHEET_ID)
    try:
        return spreadsheet.worksheet(settings.SHEET_TAB)
    except gspread.WorksheetNotFound:
        return spreadsheet.add_worksheet(title=settings.SHEET_TAB, rows=1000, cols=len(HEADER))


def check_not_protected(sheet_id: str) -> None:
    """Refuse a protected spreadsheet before it is even opened: opening can create the app tab."""
    if sheet_id and sheet_id in settings.GOOGLE_SHEET_PROTECTED_IDS:
        raise ProtectedSheetError(
            "GOOGLE_SHEET_ID is listed in GOOGLE_SHEET_PROTECTED_IDS: the app must not touch this "
            "spreadsheet; point GOOGLE_SHEET_ID at the working copy"
        )


def get_sheet_client() -> GspreadSheetClient:
    """The real tab, or the in-memory one when ``SHEET_BACKEND = "fake"`` (tests)."""
    check_not_protected(settings.GOOGLE_SHEET_ID)
    if settings.SHEET_BACKEND == "fake":
        from .fake_sheet import shared_worksheet

        return GspreadSheetClient(shared_worksheet())
    return GspreadSheetClient(_open_worksheet())
