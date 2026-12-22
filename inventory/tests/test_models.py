import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from inventory.models import Item, ItemType, Room

pytestmark = pytest.mark.django_db


@pytest.fixture
def room():
    return Room.objects.create(name="Учительская", prefix="TCH-NB", floor=1)


@pytest.fixture
def chair_type():
    return ItemType.objects.create(code="CH-YLW", name="Стул желтый пластмассовый")


def test_item_with_type_and_room(room, chair_type):
    item = Item.objects.create(
        inventory_code="TCH-NB-CH-YLW-1", item_type=chair_type, room=room, description="Стул"
    )
    assert list(chair_type.items.all()) == [item]
    assert list(room.items.all()) == [item]
    assert item.created_at is not None and item.updated_at is not None


def test_item_without_type_and_room():
    # Types arrive in stage 3; rooms may be unknown after import.
    item = Item.objects.create(inventory_code="ОГ-1", description="Огнетушитель")
    assert item.item_type is None and item.room is None
    assert item.photo_url == ""


@pytest.mark.parametrize(
    ("model", "kwargs_a", "kwargs_b"),
    [
        (Item, {"inventory_code": "X-1"}, {"inventory_code": "X-1"}),
        (ItemType, {"code": "CH", "name": "a"}, {"code": "CH", "name": "b"}),
        (Room, {"name": "A", "prefix": "P1"}, {"name": "B", "prefix": "P1"}),
        (Room, {"name": "A", "prefix": "P1"}, {"name": "A", "prefix": "P2"}),
    ],
)
def test_unique_fields(model, kwargs_a, kwargs_b):
    model.objects.create(**kwargs_a)
    with pytest.raises(IntegrityError):
        model.objects.create(**kwargs_b)


def test_room_and_type_with_items_cannot_be_deleted(room, chair_type):
    Item.objects.create(inventory_code="TCH-NB-CH-YLW-1", item_type=chair_type, room=room)
    with pytest.raises(ProtectedError):
        room.delete()
    with pytest.raises(ProtectedError):
        chair_type.delete()


def test_str(room, chair_type):
    assert str(room) == "Учительская (TCH-NB)"
    assert str(chair_type) == "CH-YLW — Стул желтый пластмассовый"
    assert str(Item(inventory_code="TCH-NB-CH-YLW-1")) == "TCH-NB-CH-YLW-1"


def test_ordering():
    Room.objects.create(name="Б", prefix="B", floor=2)
    Room.objects.create(name="А", prefix="A", floor=2)
    Room.objects.create(name="В", prefix="C", floor=1)
    assert [r.name for r in Room.objects.all()] == ["В", "А", "Б"]
    Item.objects.create(inventory_code="B-2")
    Item.objects.create(inventory_code="A-1")
    assert [i.inventory_code for i in Item.objects.all()] == ["A-1", "B-2"]
