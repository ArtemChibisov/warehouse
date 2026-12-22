"""Import tests on a small synthetic workbook that reproduces the quirks of the real one."""

import openpyxl
import pytest
from django.core.management import CommandError, call_command

from inventory.importers import ParsedRoom, apply_import, match_room, parse_workbook
from inventory.models import Item, Room


def build_workbook(path=None):
    wb = openpyxl.Workbook()
    prefixes = wb.active
    prefixes.title = "Префиксы помещений 2026"
    for row in [
        ("Двор", "P-"),
        ("Учительская", "TCH-NB"),
        ("Фойе 3 ЭТ", "HALL3-NB"),
        ("Лаборатория", "LAB -NB"),
        ("11А", "11А"),
        ("11К", "11С"),
        ("Кухня", "KITCH-NB"),  # not on any floor tab
        (None, None),
        ("Статус предметов", None),  # legend, no prefix
        ("на балансе", None),
    ]:
        prefixes.append(row)

    floor1 = wb.create_sheet("Этаж 1 NB")
    for row in [
        (None, "Инвентарный №", "Описание", "Количество"),
        ("Учительская TCH-NB", None, None, None),
        (None, "TCH-NB-CH-YLW-1", "Стул желтый", 1),
        (None, "TCH-NB-CH-YLW-4...", "Стул желтый", 4),
        (None, "TCH-NB-WBDBL+ - 1", "Шкаф двойной", 1),
        (None, "ОГ-1", "Огнетушитель", 1),
        ("Непонятная комната", None, None, None),
        (None, "XX-1", "Что-то", 1),
    ]:
        floor1.append(row)

    floor2 = wb.create_sheet("Этаж 2 NB")
    for row in [
        (None, "Инвентарный №", "Описание", "Количество"),
        ("11А-NB-FL2", None, None, None),
        (None, "11А-NB-FL2-DK-GR-12", "Парта серая", 12),
        (None, " 11A-NB-FL2-DK-GR-12", "Дубль после нормализации", 13),
        ("11К 11С-NB-FL2", None, None, None),
        (None, "11С-NB-FL2-CH-YLW-1", "Стул", 1),
        (None, None, "Часы настенные", 1),  # no code
    ]:
        floor2.append(row)

    floor3 = wb.create_sheet("Этаж 3 NB")
    for row in [
        (None, "Инвентарный №", "Описание", "Количество"),
        ("Фойе 3 ЭТ HALL3-NB", "HALL3-NB-SF-WOW-GR-1", "Диван", 1),  # item on the header row
        (None, "HALL3-NB-SF-WOW-GR-2", "Диван", 2),
        ("Лаборатория LAB-NB", None, None, None),
        (None, "LAB-NB-TB-1", "Стол", 1),
    ]:
        floor3.append(row)

    wb.create_sheet("Инвентар. 2024").append(("ignored", "ADM-SUP-1", "old"))
    if path:
        wb.save(path)
    return wb


@pytest.fixture
def parsed():
    return parse_workbook(build_workbook())


def test_rooms_parsed_without_legend(parsed):
    rooms = {r.name: r for r in parsed.rooms}
    assert set(rooms) == {"Двор", "Учительская", "Фойе 3 ЭТ", "Лаборатория", "11А", "11К", "Кухня"}
    assert rooms["Двор"].prefix == "P"
    assert rooms["Лаборатория"].prefix == "LAB-NB"
    assert rooms["11К"].prefix == "11C"


def test_room_floor_comes_from_the_tab(parsed):
    floors = {r.name: r.floor for r in parsed.rooms}
    assert floors == {
        "Двор": None,
        "Учительская": 1,
        "Фойе 3 ЭТ": 3,
        "Лаборатория": 3,
        "11А": 2,
        "11К": 2,
        "Кухня": None,
    }


def test_items_get_room_from_nearest_header(parsed):
    rooms = {i.code: i.room_name for i in parsed.items}
    assert rooms["TCH-NB-CH-YLW-1"] == "Учительская"
    assert rooms["ОГ-1"] == "Учительская"
    assert rooms["11A-NB-FL2-DK-GR-12"] == "11А"
    assert rooms["11C-NB-FL2-CH-YLW-1"] == "11К"
    assert rooms["HALL3-NB-SF-WOW-GR-1"] == "Фойе 3 ЭТ"  # item on the header row
    assert rooms["LAB-NB-TB-1"] == "Лаборатория"
    assert rooms["XX-1"] is None  # below an unknown header


def test_codes_normalised_and_changes_reported(parsed):
    assert ("TCH-NB-CH-YLW-4...", "TCH-NB-CH-YLW-4") in parsed.changed_codes
    assert ("TCH-NB-WBDBL+ - 1", "TCH-NB-WBDBL+-1") in parsed.changed_codes
    assert all(raw != code for raw, code in parsed.changed_codes)


def test_problems_reported(parsed):
    assert parsed.unknown_headers == [("Этаж 1 NB", 7, "Непонятная комната")]
    reasons = [reason for _, _, reason in parsed.skipped]
    assert any("duplicate of 11A-NB-FL2-DK-GR-12" in r for r in reasons)
    assert any("no inventory code: 'Часы настенные'" in r for r in reasons)
    assert len(parsed.items) == 10


def test_quantity_column_is_ignored(parsed):
    assert {i.description for i in parsed.items if i.code.startswith("TCH-NB-CH")} == {
        "Стул желтый"
    }


def test_match_room_by_prefix_token():
    rooms = [ParsedRoom("Медкабинет", "MEDRM-NB"), ParsedRoom("Учительская", "TCH-NB")]
    assert match_room("Медицинский кабинет MEDRM-NB", rooms).name == "Медкабинет"
    assert match_room("Что-то ещё", rooms) is None


def test_missing_tabs_raise():
    wb = openpyxl.Workbook()
    with pytest.raises(ValueError, match="Префиксы"):
        parse_workbook(wb)
    wb.active.title = "Префиксы помещений 2026"
    with pytest.raises(ValueError, match="floor tabs"):
        parse_workbook(wb)


@pytest.mark.django_db
def test_apply_creates_and_rerun_updates(parsed):
    apply_import(parsed)
    assert Room.objects.count() == 7
    assert Item.objects.count() == 10
    item = Item.objects.select_related("room").get(inventory_code="HALL3-NB-SF-WOW-GR-1")
    assert (item.room.name, item.room.floor, item.description) == ("Фойе 3 ЭТ", 3, "Диван")

    again = apply_import(parse_workbook(build_workbook()))
    assert (again.created, again.updated) == (0, 10)
    assert Room.objects.count() == 7 and Item.objects.count() == 10


@pytest.mark.django_db
def test_dry_run_writes_nothing(parsed):
    result = apply_import(parsed, dry_run=True)
    assert result.created == 10
    assert Room.objects.count() == 0 and Item.objects.count() == 0


@pytest.mark.django_db
def test_command_writes_report(tmp_path, capsys):
    xlsx = tmp_path / "export.xlsx"
    build_workbook(xlsx)
    report = tmp_path / "report.txt"
    call_command("import_2026", str(xlsx), "--report", str(report))
    text = report.read_text(encoding="utf-8")
    assert "items: 10 (created 10, updated 0)" in text
    assert "'TCH-NB-CH-YLW-4...' -> TCH-NB-CH-YLW-4" in text
    assert "Кухня (KITCH-NB)" in text
    assert Item.objects.count() == 10


@pytest.mark.django_db
def test_command_dry_run_and_errors(tmp_path):
    xlsx = tmp_path / "export.xlsx"
    build_workbook(xlsx)
    call_command("import_2026", str(xlsx), "--dry-run", "--report", str(tmp_path / "r.txt"))
    assert Item.objects.count() == 0
    with pytest.raises(CommandError, match="file not found"):
        call_command("import_2026", str(tmp_path / "missing.xlsx"))
    empty = tmp_path / "empty.xlsx"
    openpyxl.Workbook().save(empty)
    with pytest.raises(CommandError, match="not found"):
        call_command("import_2026", str(empty), "--report", str(tmp_path / "r2.txt"))


@pytest.mark.django_db
def test_rerun_keeps_values_the_workbook_does_not_know():
    apply_import(parse_workbook(build_workbook()))
    yard = Room.objects.get(name="Двор")  # no items on any floor tab: floor unknown
    yard.floor = 1
    yard.save()
    orphan = Item.objects.get(inventory_code="XX-1")  # under an unknown header: room unknown
    orphan.room = yard
    orphan.save()

    apply_import(parse_workbook(build_workbook()))

    yard.refresh_from_db()
    orphan.refresh_from_db()
    assert yard.floor == 1
    assert orphan.room == yard
    # Known values are still refreshed from the workbook.
    assert Room.objects.get(name="Учительская").floor == 1


def test_code_of_only_dots_is_skipped():
    wb = build_workbook()
    wb["Этаж 1 NB"].append((None, "...", "Пустой код", 1))
    wb["Этаж 1 NB"].append((None, " … ", "Ещё пустой", 1))
    result = parse_workbook(wb)
    assert "" not in {i.code for i in result.items}
    reasons = [reason for _, _, reason in result.skipped]
    assert sum("code is empty after normalisation" in r for r in reasons) == 2


@pytest.mark.django_db
def test_rerun_with_stacked_trailing_dots_is_idempotent():
    wb = build_workbook()
    wb["Этаж 1 NB"].append((None, "TCH-NB-X-1... ...", "Точки", 1))
    apply_import(parse_workbook(wb))
    again = apply_import(parse_workbook(wb))
    assert again.created == 0
    assert Item.objects.filter(inventory_code="TCH-NB-X-1").count() == 1
