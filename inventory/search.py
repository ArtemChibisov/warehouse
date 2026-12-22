from django.db.models import Q, QuerySet

from .codes import normalize_code
from .models import Item


def search_items(query: str = "", room=None, floor: int | None = None) -> QuerySet[Item]:
    """Every word of the query must match at least one field.

    Code fields are compared in normalised form, so a Cyrillic "11А" finds "11A";
    text fields are compared as typed, case-insensitively.
    """
    items = Item.objects.select_related("item_type", "room")
    for word in query.split():
        code = normalize_code(word)
        items = items.filter(
            Q(inventory_code__icontains=code)
            | Q(item_type__code__icontains=code)
            | Q(room__prefix__icontains=code)
            | Q(item_type__name__icontains=word)
            | Q(description__icontains=word)
            | Q(room__name__icontains=word)
        )
    if room is not None:
        items = items.filter(room=room)
    if floor is not None:
        items = items.filter(room__floor=floor)
    return items
