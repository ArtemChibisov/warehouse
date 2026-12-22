import pytest
from django.core.management import CommandError, call_command

from inventory.models import Item, Room
from sync.sheet import HEADER, SheetRow, get_sheet_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def items():
    room = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    return [Item.objects.create(inventory_code=f"TCH-NB-{n}", room=room) for n in range(3)]


def test_fills_an_empty_tab_in_one_write(items, fake_sheet):
    call_command("sheet_fill")
    assert fake_sheet.rows[0] == HEADER
    assert {r.inventory_code for r in get_sheet_client().read_all()} == {
        i.inventory_code for i in items
    }
    assert fake_sheet.calls.count("update") == 1
    assert not any(Item.objects.get(pk=i.pk).sheet_dirty for i in items)


def test_fills_a_tab_with_only_the_header(items, fake_sheet):
    fake_sheet.rows = [HEADER]
    call_command("sheet_fill")
    assert len(get_sheet_client().read_all()) == 3


def test_refuses_a_tab_with_rows(items, fake_sheet):
    fake_sheet.rows = [HEADER, SheetRow(id="1", inventory_code="OLD-1").to_values()]
    with pytest.raises(CommandError, match="already has 1 rows"):
        call_command("sheet_fill")
    assert fake_sheet.rows[1][1] == "OLD-1"


def test_refuses_an_unexpected_header(items, fake_sheet):
    fake_sheet.rows = [["Инвентарный №", "Описание"]]
    with pytest.raises(CommandError, match="unexpected header"):
        call_command("sheet_fill")


def test_force_replaces(items, fake_sheet):
    fake_sheet.rows = [HEADER, SheetRow(id="999", inventory_code="OLD-1").to_values()]
    call_command("sheet_fill", "--force")
    codes = {r.inventory_code for r in get_sheet_client().read_all()}
    assert "OLD-1" not in codes and len(codes) == 3
