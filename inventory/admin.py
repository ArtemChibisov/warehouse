from django.contrib import admin
from django.db import models

from .models import Item, ItemType, Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ["name", "prefix", "floor"]
    list_filter = ["floor"]
    search_fields = ["name", "prefix"]


@admin.register(ItemType)
class ItemTypeAdmin(admin.ModelAdmin):
    list_display = ["code", "name"]
    search_fields = ["code", "name"]


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ["inventory_code", "item_type", "room", "description"]
    list_filter = ["room__floor", "room"]
    list_select_related = ["item_type", "room"]
    search_fields = ["inventory_code", "description", "item_type__code", "room__prefix"]
    autocomplete_fields = ["item_type", "room"]
    formfield_overrides = {models.URLField: {"assume_scheme": "https"}}
