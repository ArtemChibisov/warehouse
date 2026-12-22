from django import forms

from .codes import normalize_code
from .drive import extract_file_id
from .models import Item


class ItemForm(forms.ModelForm):
    photo_url = forms.URLField(
        label="Ссылка на фото",
        max_length=500,
        required=False,
        assume_scheme="https",
        help_text="Ссылка на фото в Google Drive с доступом «всем, у кого есть ссылка».",
    )

    class Meta:
        model = Item
        fields = ["inventory_code", "item_type", "room", "description", "photo_url"]

    def clean_inventory_code(self):
        # Normalise before the unique check, otherwise "11А-…" (Cyrillic) would pass the check
        # and then collide with "11A-…" in the database on save.
        code = normalize_code(self.cleaned_data["inventory_code"])
        if not code:
            raise forms.ValidationError("Укажите инвентарный номер.")
        return code

    def clean_photo_url(self):
        url = self.cleaned_data["photo_url"].strip()
        if url and extract_file_id(url) is None:
            raise forms.ValidationError("Нужна ссылка на файл в Google Drive.")
        return url


class SearchForm(forms.Form):
    q = forms.CharField(label="Поиск", required=False)
    room = forms.ModelChoiceField(label="Помещение", queryset=None, required=False)
    floor = forms.TypedChoiceField(label="Этаж", coerce=int, required=False, empty_value=None)

    def __init__(self, *args, **kwargs):
        from .models import Room

        super().__init__(*args, **kwargs)
        self.fields["room"].queryset = Room.objects.all()
        floors = Room.objects.exclude(floor=None).order_by("floor").values_list("floor", flat=True)
        self.fields["floor"].choices = [("", "Все этажи")] + [
            (f, f"{f} этаж") for f in dict.fromkeys(floors)
        ]
