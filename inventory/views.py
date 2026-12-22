from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.utils.cache import patch_vary_headers
from django.views.generic import CreateView, DeleteView, DetailView, UpdateView

from .drive import photo_src
from .forms import ItemForm, SearchForm
from .models import Item
from .search import search_items

PAGE_SIZE = 50


def search(request):
    form = SearchForm(request.GET or None)
    form.is_valid()
    # Fields that failed validation (a deleted room in an old bookmark) are dropped one by one;
    # the query and the other filters still apply.
    data = getattr(form, "cleaned_data", {})
    items = search_items(data.get("q", ""), data.get("room"), data.get("floor"))
    page = Paginator(items, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {"form": form, "page": page, "query": query.urlencode()}
    # Live search asks only for the results block. A history restore (Back past htmx's cache) also
    # sends HX-Request but swaps the whole body, so it must get the full page.
    partial = request.headers.get("HX-Request") and not request.headers.get(
        "HX-History-Restore-Request"
    )
    template = "inventory/_results.html" if partial else "inventory/search.html"
    response = render(request, template, context)
    patch_vary_headers(response, ["HX-Request", "HX-History-Restore-Request"])
    return response


class ItemDetailView(DetailView):
    model = Item
    queryset = Item.objects.select_related("item_type", "room")

    def get_context_data(self, **kwargs):
        return super().get_context_data(photo=photo_src(self.object.photo_url), **kwargs)


class ItemPermissionMixin(PermissionRequiredMixin):
    raise_exception = True


class ItemCreateView(ItemPermissionMixin, CreateView):
    model = Item
    form_class = ItemForm
    permission_required = "inventory.add_item"
    extra_context = {"title": "Новый предмет"}

    def get_success_url(self):
        messages.success(self.request, f"Предмет {self.object} добавлен.")
        return reverse("inventory:item_detail", args=[self.object.pk])


class ItemUpdateView(ItemPermissionMixin, UpdateView):
    model = Item
    form_class = ItemForm
    permission_required = "inventory.change_item"

    def get_context_data(self, **kwargs):
        return super().get_context_data(title=f"Изменить {self.object}", **kwargs)

    def get_success_url(self):
        messages.success(self.request, f"Предмет {self.object} сохранён.")
        return reverse("inventory:item_detail", args=[self.object.pk])


class ItemDeleteView(ItemPermissionMixin, DeleteView):
    model = Item
    permission_required = "inventory.delete_item"
    success_url = reverse_lazy("inventory:search")

    def form_valid(self, form):
        messages.success(self.request, f"Предмет {self.object} удалён.")
        return super().form_valid(form)
