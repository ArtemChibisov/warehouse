from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, UpdateView

from .drive import photo_src
from .forms import ItemForm, SearchForm
from .models import Item
from .search import search_items

PAGE_SIZE = 50


def search(request):
    form = SearchForm(request.GET or None)
    data = form.cleaned_data if form.is_valid() else {}
    items = search_items(data.get("q", ""), data.get("room"), data.get("floor"))
    page = Paginator(items, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {"form": form, "page": page, "query": query.urlencode()}
    # HTMX live search asks only for the results block.
    is_htmx = request.headers.get("HX-Request")
    template = "inventory/_results.html" if is_htmx else "inventory/search.html"
    return render(request, template, context)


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
