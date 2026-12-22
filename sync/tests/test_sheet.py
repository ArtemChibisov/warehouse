from dataclasses import fields
from datetime import UTC, datetime

import pytest

from inventory.models import Item, ItemType, Room
from sync.fake_sheet import FakeWorksheet
from sync.sheet import (
    EDITABLE,
    HEADER,
    GspreadSheetClient,
    SheetHeaderError,
    SheetRow,
    get_sheet_client,
    item_to_row,
)


def row(item_id, code="X-1", **kw):
    return SheetRow(id=str(item_id), inventory_code=code, **kw)


def test_row_fields_match_header():
    assert [f.name for f in fields(SheetRow)][: len(HEADER)] == HEADER
    assert set(EDITABLE) <= set(HEADER)


@pytest.mark.django_db
def test_item_to_row():
    room = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    item_type = ItemType.objects.create(code="CH-YLW", name="Стул желтый")
    item = Item.objects.create(
        inventory_code="TCH-NB-CH-YLW-1",
        item_type=item_type,
        room=room,
        description="Стул",
        photo_url="https://drive.google.com/file/d/abc1234567/view",
    )
    r = item_to_row(item)
    assert r.to_values()[:9] == [
        str(item.pk),
        "TCH-NB-CH-YLW-1",
        "CH-YLW",
        "Стул желтый",
        "TCH-NB",
        "Учительская",
        "1",
        "Стул",
        "https://drive.google.com/file/d/abc1234567/view",
    ]
    assert r.updated_at.startswith(str(item.updated_at.year))


@pytest.mark.django_db
def test_item_to_row_without_type_room_or_floor():
    item = Item.objects.create(
        inventory_code="ОГ-1", room=Room.objects.create(name="Двор", prefix="P")
    )
    r = item_to_row(item)
    assert (r.type_code, r.type_name, r.room_prefix, r.floor) == ("", "", "P", "")


def test_from_values_pads_trims_and_normalises():
    r = SheetRow.from_values(["7", " 11А-nb-1 ", "сн-уlw"], row_number=3)
    assert r.id == "7" and r.row_number == 3
    assert r.inventory_code == "11A-NB-1" and r.type_code == "CH-YLW"
    assert r.description == "" and len(r.to_values()) == len(HEADER)


def test_from_values_ignores_extra_columns_and_none():
    r = SheetRow.from_values(["1", None, *[""] * 8, "extra"])
    assert r.inventory_code == "" and len(r.to_values()) == len(HEADER)


@pytest.mark.parametrize(("raw", "expected"), [("12", 12), ("", None)])
def test_item_id(raw, expected):
    assert SheetRow(id=raw).item_id() == expected


@pytest.mark.parametrize("raw", ["abc", "1.0", "-3"])
def test_item_id_malformed(raw):
    with pytest.raises(ValueError, match="malformed id"):
        SheetRow(id=raw).item_id()


def test_row_number_is_not_part_of_equality():
    assert SheetRow(id="1", row_number=2) == SheetRow(id="1", row_number=9)


def client(rows=None):
    ws = FakeWorksheet(rows)
    return GspreadSheetClient(ws), ws


def test_ensure_header_writes_it_on_an_empty_tab():
    c, ws = client()
    c.ensure_header()
    assert ws.rows == [HEADER]


def test_header_mismatch_refuses_reads_and_writes():
    c, ws = client([["Инвентарный №", "Описание"], ["X-1", "стул"]])
    with pytest.raises(SheetHeaderError, match="unexpected header"):
        c.read_all()
    with pytest.raises(SheetHeaderError):
        c.upsert(row(1))
    with pytest.raises(SheetHeaderError):
        c.delete(1)
    assert ws.rows[1] == ["X-1", "стул"]  # nothing written


def test_header_with_trailing_empty_cells_is_accepted():
    c, _ = client([HEADER + ["", ""]])
    assert c.read_all() == []


def test_read_all_of_an_empty_tab_fails():
    c, _ = client()
    with pytest.raises(SheetHeaderError, match="empty"):
        c.read_all()


def test_upsert_appends_then_updates_in_place():
    c, ws = client([HEADER])
    c.upsert(row(1, "A-1"))
    c.upsert(row(2, "B-1"))
    c.upsert(row(1, "A-2", description="новое"))
    rows = c.read_all()
    assert [(r.id, r.inventory_code, r.description, r.row_number) for r in rows] == [
        ("1", "A-2", "новое", 2),
        ("2", "B-1", "", 3),
    ]


def test_upsert_does_not_match_the_header_or_a_prefix_of_another_id():
    c, _ = client([HEADER, row(12).to_values()])
    c.upsert(row(1, "NEW-1"))
    assert [r.id for r in c.read_all()] == ["12", "1"]


def test_delete_removes_the_row_and_shifts_the_rest():
    c, _ = client([HEADER, row(1).to_values(), row(2, "B").to_values(), row(3, "C").to_values()])
    c.delete(2)
    assert [(r.id, r.row_number) for r in c.read_all()] == [("1", 2), ("3", 3)]
    c.delete(99)  # unknown id: nothing happens
    assert len(c.read_all()) == 2


def test_read_all_skips_blank_rows_and_keeps_rows_without_id():
    c, _ = client(
        [HEADER, row(1).to_values(), [""] * 10, ["", "NEW-7", "", "", "", "", "", "Новый"]]
    )
    rows = c.read_all()
    assert [(r.id, r.inventory_code, r.row_number) for r in rows] == [
        ("1", "X-1", 2),
        ("", "NEW-7", 4),
    ]


def test_replace_all_is_one_batch_write():
    c, ws = client([HEADER, row(9).to_values()])
    ws.calls.clear()
    c.replace_all([row(1), row(2, "B")])
    assert ws.calls == ["clear", "update"]
    assert [r.id for r in c.read_all()] == ["1", "2"]


def test_get_sheet_client_uses_the_fake_in_tests(fake_sheet):
    c = get_sheet_client()
    c.ensure_header()
    assert fake_sheet.rows == [HEADER]


def test_errors_from_the_worksheet_propagate():
    c, ws = client([HEADER])
    ws.fail_with = ConnectionError("network down")
    with pytest.raises(ConnectionError):
        c.upsert(row(1))


def test_updated_at_format():
    item = Item(
        pk=1, inventory_code="X", updated_at=datetime(2026, 12, 22, 10, 0, 5, 123, tzinfo=UTC)
    )
    assert item_to_row(item).updated_at == "2026-12-22T10:00:05+00:00"
