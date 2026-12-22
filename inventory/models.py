from django.db import models

from .codes import normalize_code


class Room(models.Model):
    """A room or area of the school; its prefix starts the inventory codes of items in it."""

    name = models.CharField("название", max_length=100, unique=True)
    prefix = models.CharField("префикс", max_length=30, unique=True)
    floor = models.PositiveSmallIntegerField("этаж", null=True, blank=True)

    class Meta:
        ordering = ["floor", "name"]
        verbose_name = "помещение"
        verbose_name_plural = "помещения"

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix})"

    def save(self, *args, **kwargs):
        self.prefix = normalize_code(self.prefix)
        super().save(*args, **kwargs)


class ItemType(models.Model):
    """A kind of item, identified by the code without a room prefix (e.g. CH-YLW)."""

    code = models.CharField("код", max_length=50, unique=True)
    name = models.CharField("название", max_length=200)

    class Meta:
        ordering = ["code"]
        verbose_name = "тип предмета"
        verbose_name_plural = "типы предметов"

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"

    def save(self, *args, **kwargs):
        self.code = normalize_code(self.code)
        super().save(*args, **kwargs)


class Item(models.Model):
    """One physical item with its own inventory number."""

    inventory_code = models.CharField("инвентарный номер", max_length=80, unique=True)
    item_type = models.ForeignKey(
        ItemType,
        verbose_name="тип",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="items",
    )
    room = models.ForeignKey(
        Room,
        verbose_name="помещение",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="items",
    )
    description = models.CharField("описание", max_length=300, blank=True)
    photo_url = models.URLField("ссылка на фото", max_length=500, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)
    updated_at = models.DateTimeField("изменён", auto_now=True)

    class Meta:
        ordering = ["inventory_code"]
        verbose_name = "предмет"
        verbose_name_plural = "предметы"

    def __str__(self) -> str:
        return self.inventory_code

    def save(self, *args, **kwargs):
        self.inventory_code = normalize_code(self.inventory_code)
        super().save(*args, **kwargs)
