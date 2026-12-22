from django.core.exceptions import ValidationError
from django.db import models

from .codes import normalize_code


class NormalizedCodeMixin:
    """Stores the code field in canonical form on every write path.

    ``clean()`` runs inside ModelForm validation before the unique check, so a look-alike
    duplicate (``11А`` in Cyrillic vs ``11A``) is a form error in every form, Django admin
    included, instead of an IntegrityError on save. ``save()`` covers writes that skip
    validation (import, shell).
    """

    code_field: str

    def _normalize_code_field(self) -> str:
        value = normalize_code(getattr(self, self.code_field))
        setattr(self, self.code_field, value)
        return value

    def clean(self):
        super().clean()
        if not self._normalize_code_field():
            raise ValidationError({self.code_field: "Код не может быть пустым."})

    def save(self, *args, **kwargs):
        self._normalize_code_field()
        super().save(*args, **kwargs)


class Room(NormalizedCodeMixin, models.Model):
    """A room or area of the school; its prefix starts the inventory codes of items in it."""

    name = models.CharField("название", max_length=100, unique=True)
    prefix = models.CharField("префикс", max_length=30, unique=True)
    floor = models.PositiveSmallIntegerField("этаж", null=True, blank=True)

    code_field = "prefix"

    class Meta:
        ordering = ["floor", "name"]
        verbose_name = "помещение"
        verbose_name_plural = "помещения"

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix})"


class ItemType(NormalizedCodeMixin, models.Model):
    """A kind of item, identified by the code without a room prefix (e.g. CH-YLW)."""

    code = models.CharField("код", max_length=50, unique=True)
    name = models.CharField("название", max_length=200)

    code_field = "code"

    class Meta:
        ordering = ["code"]
        verbose_name = "тип предмета"
        verbose_name_plural = "типы предметов"

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class Item(NormalizedCodeMixin, models.Model):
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
    # Sheet sync (stage 2): every change bumps sheet_version; a push records the version it wrote.
    # A push clears "dirty" only if no newer change arrived meanwhile.
    sheet_version = models.PositiveIntegerField(default=1, editable=False)
    sheet_pushed_version = models.PositiveIntegerField(default=0, editable=False)

    code_field = "inventory_code"

    class Meta:
        ordering = ["inventory_code"]
        verbose_name = "предмет"
        verbose_name_plural = "предметы"

    def __str__(self) -> str:
        return self.inventory_code

    @property
    def sheet_dirty(self) -> bool:
        return self.sheet_version != self.sheet_pushed_version
