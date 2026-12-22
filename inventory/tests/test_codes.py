import pytest

from inventory.codes import normalize_code, split_code
from inventory.models import Item, ItemType, Room


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # real shapes from the customer's 2026 tabs (research F-6)
        ("11А-NB-FL2-DK-GR-12", "11A-NB-FL2-DK-GR-12"),  # Cyrillic А
        (" IT3-NB-DK-GR-20", "IT3-NB-DK-GR-20"),  # leading space
        ("TCH-NB-CH-YLW-4...", "TCH-NB-CH-YLW-4"),  # trailing dots
        ("TCH-NB-WBDBL+ - 1", "TCH-NB-WBDBL+-1"),  # spaces around dash
        ("HALL3-NB-BRD-WD-BIG+ - 1", "HALL3-NB-BRD-WD-BIG+-1"),
        ("BС-GR", "BC-GR"),  # Cyrillic С
        ("LAB -NB", "LAB-NB"),  # prefix with a space
        ("9К 9C-NB-FL3", "9K 9C-NB-FL3"),
        ("ОГ-12", "ОГ-12"),  # Cyrillic by design: Г has no Latin twin
        ("ог-3", "ОГ-3"),
        ("tch-nb-ch-ylw-1", "TCH-NB-CH-YLW-1"),
        ("ASUS  X1504V", "ASUS X1504V"),  # inner spaces collapsed, kept
        ("CH-YLW-5…", "CH-YLW-5"),  # unicode ellipsis
    ],
)
def test_normalize_code(raw, expected):
    assert normalize_code(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "\t\n"])
def test_normalize_empty(raw):
    assert normalize_code(raw) == ""


@pytest.mark.parametrize("code", ["TCH-NB-CH-YLW-1", "ОГ-1", "8A-NB-FL3-TV1", "P-SD0-6"])
def test_normalize_is_idempotent(code):
    assert normalize_code(code) == code
    assert normalize_code(normalize_code(code)) == code


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("X-1... ...", "X-1"),  # dropping one "..." exposes another
        ("X-1 … ...", "X-1"),
        ("X-1 -...", "X-1-"),
        ("...", ""),
        (" … ", ""),
    ],
)
def test_normalize_reaches_a_fixed_point(raw, expected):
    once = normalize_code(raw)
    assert once == expected
    assert normalize_code(once) == once


PREFIXES = ["TCH-NB", "HALL2-NB", "HALL3-NB", "8A", "P"]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("TCH-NB-CH-YLW-1", ("TCH-NB", "CH-YLW-1")),
        ("HALL2-NB-SF-SML-GR-2", ("HALL2-NB", "SF-SML-GR-2")),
        ("8A-NB-FL3-TV1", ("8A", "NB-FL3-TV1")),
        ("P-SD0-6", ("P", "SD0-6")),
        ("TCH-NB", ("TCH-NB", "")),
        ("ОГ-12", (None, "ОГ-12")),
        ("TCHX-NB-1", (None, "TCHX-NB-1")),  # prefix must end at a dash
    ],
)
def test_split_code(code, expected):
    assert split_code(code, PREFIXES) == expected


def test_split_code_prefers_longest_prefix():
    assert split_code("FL3-NB-DK-1", ["FL3", "FL3-NB"]) == ("FL3-NB", "DK-1")


@pytest.mark.django_db
def test_models_store_normalised_codes():
    room = Room.objects.create(name="Лаборатория", prefix="LAB -NB")
    item_type = ItemType.objects.create(code="bс-gr", name="x")
    item = Item.objects.create(inventory_code=" 11А-NB-FL2-DK-GR-12...")
    for obj in (room, item_type, item):
        obj.refresh_from_db()
    assert room.prefix == "LAB-NB"
    assert item_type.code == "BC-GR"
    assert item.inventory_code == "11A-NB-FL2-DK-GR-12"


ADMIN_ADD_CASES = [
    (
        "inventory_item",
        {"inventory_code": "x-1"},
        lambda: Item.objects.create(inventory_code="X-1"),
        "inventory_code",
    ),
    (
        "inventory_room",
        {"name": "Другая", "prefix": "tch-nb"},
        lambda: Room.objects.create(name="Учительская", prefix="TCH-NB"),
        "prefix",
    ),
    (
        "inventory_itemtype",
        {"code": "сн-уlw", "name": "x"},
        lambda: ItemType.objects.create(code="CH-YLW", name="y"),
        "code",
    ),
]


@pytest.mark.django_db
@pytest.mark.parametrize(("model", "data", "existing", "field"), ADMIN_ADD_CASES)
def test_django_admin_reports_lookalike_duplicate_as_form_error(
    admin_client_su, model, data, existing, field
):
    # Django admin builds its own ModelForms; model clean() normalises before the unique check.
    existing()
    response = admin_client_su.post(f"/admin/inventory/{model.split('_', 1)[1]}/add/", data)
    assert response.status_code == 200
    assert field in response.context["adminform"].form.errors


@pytest.mark.django_db
def test_django_admin_rejects_code_that_normalises_to_empty(admin_client_su):
    response = admin_client_su.post("/admin/inventory/item/add/", {"inventory_code": "..."})
    assert response.status_code == 200
    assert "inventory_code" in response.context["adminform"].form.errors
    assert not Item.objects.exists()
