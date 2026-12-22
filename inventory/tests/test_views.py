import pytest
from django.urls import reverse

from inventory.models import Item, ItemType, Room

pytestmark = pytest.mark.django_db

DRIVE_URL = "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/view"


@pytest.fixture
def data():
    tch = Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)
    cls = Room.objects.create(name="11А", prefix="11A-NB-FL2", floor=2)
    hall = Room.objects.create(name="Фойе 3 ЭТ", prefix="HALL3-NB", floor=3)
    chair = ItemType.objects.create(code="CH-YLW", name="Стул желтый")
    items = {
        "tch_chair": Item.objects.create(
            inventory_code="TCH-NB-CH-YLW-1", room=tch, item_type=chair, description="Стул желтый"
        ),
        "cls_chair": Item.objects.create(
            inventory_code="11A-NB-FL2-CH-YLW-24", room=cls, item_type=chair, description="Стул"
        ),
        "hall_sofa": Item.objects.create(
            inventory_code="HALL3-NB-SF-WOW-GR-1", room=hall, description="Диван плетёный серый"
        ),
        "extinguisher": Item.objects.create(inventory_code="ОГ-12", description="Огнетушитель"),
    }
    return {"rooms": {"tch": tch, "cls": cls, "hall": hall}, "chair": chair, "items": items}


def codes(response):
    return {item.inventory_code for item in response.context["page"]}


def search(client, **params):
    return client.get(reverse("inventory:search"), params)


def test_type_code_finds_items_in_every_room(guest_client, data):
    # R-8: the code without a room prefix finds the item regardless of floor and class.
    assert codes(search(guest_client, q="CH-YLW")) == {"TCH-NB-CH-YLW-1", "11A-NB-FL2-CH-YLW-24"}


def test_cyrillic_code_query(guest_client, data):
    assert codes(search(guest_client, q="11А")) == {"11A-NB-FL2-CH-YLW-24"}  # Cyrillic А


def test_text_query_is_case_insensitive_and_all_words_must_match(guest_client, data):
    assert codes(search(guest_client, q="ДИВАН")) == {"HALL3-NB-SF-WOW-GR-1"}
    assert codes(search(guest_client, q="стул учительская")) == {"TCH-NB-CH-YLW-1"}


def test_cyrillic_series_found(guest_client, data):
    assert codes(search(guest_client, q="ог-12")) == {"ОГ-12"}


def test_filters(guest_client, data):
    room = data["rooms"]["cls"]
    assert codes(search(guest_client, room=room.pk)) == {"11A-NB-FL2-CH-YLW-24"}
    assert codes(search(guest_client, floor=3)) == {"HALL3-NB-SF-WOW-GR-1"}
    assert codes(search(guest_client, q="стул", floor=1)) == {"TCH-NB-CH-YLW-1"}


def test_empty_query_lists_all_and_no_match_is_empty(guest_client, data):
    assert len(codes(search(guest_client))) == 4
    response = search(guest_client, q="нет-такого")
    assert codes(response) == set()
    assert "Ничего не найдено" in response.content.decode()


def test_htmx_request_returns_only_results(guest_client, data):
    response = guest_client.get(reverse("inventory:search"), {"q": "CH"}, HTTP_HX_REQUEST="true")
    body = response.content.decode()
    assert "<html" not in body and "Найдено: 2" in body


def test_pagination(guest_client):
    for n in range(55):
        Item.objects.create(inventory_code=f"X-{n:03}")
    first = search(guest_client)
    assert len(first.context["page"]) == 50
    assert len(search(guest_client, page=2).context["page"]) == 5


def test_detail_shows_photo(guest_client, data):
    item = data["items"]["tch_chair"]
    item.photo_url = DRIVE_URL
    item.save()
    body = guest_client.get(reverse("inventory:item_detail", args=[item.pk])).content.decode()
    assert "drive.google.com/thumbnail?id=1AbCdEfGhIjKlMnOpQrStUvWxYz012345" in body
    assert "Изменить" not in body  # guest has no edit buttons


def test_detail_shows_edit_buttons_to_admin(admin_client, data):
    item = data["items"]["tch_chair"]
    body = admin_client.get(reverse("inventory:item_detail", args=[item.pk])).content.decode()
    assert "Изменить" in body and "Удалить" in body and "Фото нет" in body


@pytest.mark.parametrize("name", ["item_update", "item_delete"])
def test_guest_cannot_open_edit_pages(guest_client, data, name):
    item = data["items"]["tch_chair"]
    assert guest_client.get(reverse(f"inventory:{name}", args=[item.pk])).status_code == 403


def test_guest_cannot_create_or_delete(guest_client, data):
    item = data["items"]["tch_chair"]
    assert guest_client.get(reverse("inventory:item_create")).status_code == 403
    assert guest_client.post(reverse("inventory:item_delete", args=[item.pk])).status_code == 403
    assert Item.objects.filter(pk=item.pk).exists()


def test_admin_creates_item_with_normalised_code(admin_client, data):
    response = admin_client.post(
        reverse("inventory:item_create"),
        {
            "inventory_code": " tch-nb-ch-ylw-2 ",
            "item_type": data["chair"].pk,
            "room": data["rooms"]["tch"].pk,
            "description": "Стул желтый",
            "photo_url": DRIVE_URL,
        },
    )
    item = Item.objects.get(inventory_code="TCH-NB-CH-YLW-2")
    assert response.status_code == 302
    assert response["Location"] == reverse("inventory:item_detail", args=[item.pk])


def test_admin_updates_item(admin_client, data):
    item = data["items"]["hall_sofa"]
    admin_client.post(
        reverse("inventory:item_update", args=[item.pk]),
        {"inventory_code": item.inventory_code, "description": "Диван новый", "photo_url": ""},
    )
    item.refresh_from_db()
    assert item.description == "Диван новый"


def test_admin_deletes_item(admin_client, data):
    item = data["items"]["extinguisher"]
    response = admin_client.post(reverse("inventory:item_delete", args=[item.pk]))
    assert response.status_code == 302
    assert not Item.objects.filter(pk=item.pk).exists()


def test_duplicate_code_after_normalisation_is_a_form_error(admin_client, data):
    response = admin_client.post(
        reverse("inventory:item_create"),
        {"inventory_code": "11А-NB-FL2-CH-YLW-24"},  # Cyrillic А, same as an existing item
    )
    assert response.status_code == 200
    assert "inventory_code" in response.context["form"].errors
    assert Item.objects.count() == 4


@pytest.mark.parametrize("code", ["", "   ", "..."])
def test_empty_code_is_rejected(admin_client, code):
    response = admin_client.post(reverse("inventory:item_create"), {"inventory_code": code})
    assert response.status_code == 200
    assert "inventory_code" in response.context["form"].errors


def test_non_drive_photo_is_rejected(admin_client):
    response = admin_client.post(
        reverse("inventory:item_create"),
        {"inventory_code": "X-1", "photo_url": "https://example.com/photo.jpg"},
    )
    assert response.status_code == 200
    assert "photo_url" in response.context["form"].errors


def test_htmx_history_restore_gets_the_full_page(guest_client, data):
    response = guest_client.get(
        reverse("inventory:search"),
        {"q": "CH"},
        HTTP_HX_REQUEST="true",
        HTTP_HX_HISTORY_RESTORE_REQUEST="true",
    )
    body = response.content.decode()
    assert "<html" in body and 'id="results"' in body


def test_search_response_varies_on_htmx_headers(guest_client, data):
    vary = search(guest_client, q="CH")["Vary"]
    assert "HX-Request" in vary and "HX-History-Restore-Request" in vary


def test_invalid_filter_is_dropped_but_query_still_applies(guest_client, data):
    # A bookmark with a room that no longer exists.
    assert codes(search(guest_client, q="диван", room=999999)) == {"HALL3-NB-SF-WOW-GR-1"}
    assert codes(search(guest_client, q="стул", floor=9)) == {
        "TCH-NB-CH-YLW-1",
        "11A-NB-FL2-CH-YLW-24",
    }
