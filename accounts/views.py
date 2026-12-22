from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import FormView, ListView

from .forms import GuestCreateForm
from .roles import ADMIN_GROUP, GUEST_GROUP, MANAGE_GUESTS_PERM

User = get_user_model()


def guest_queryset():
    """Only plain guests: never staff, superusers or warehouse admins."""
    return (
        User.objects.filter(groups__name=GUEST_GROUP, is_staff=False, is_superuser=False)
        .exclude(groups__name=ADMIN_GROUP)
        .order_by("username")
    )


class ManageGuestsMixin(PermissionRequiredMixin):
    permission_required = MANAGE_GUESTS_PERM
    raise_exception = True


class GuestListView(ManageGuestsMixin, ListView):
    template_name = "accounts/user_list.html"
    context_object_name = "guests"

    def get_queryset(self):
        return guest_queryset()


class GuestCreateView(ManageGuestsMixin, FormView):
    template_name = "accounts/user_form.html"
    form_class = GuestCreateForm
    success_url = reverse_lazy("accounts:guest_list")
    extra_context = {"title": "Новый гость"}

    def form_valid(self, form):
        user = form.save()
        messages.success(self.request, f"Гость {user.username} создан.")
        return super().form_valid(form)


class GuestPasswordView(ManageGuestsMixin, FormView):
    template_name = "accounts/user_form.html"
    form_class = SetPasswordForm
    success_url = reverse_lazy("accounts:guest_list")

    @cached_property
    def guest(self):
        # Looked up lazily, after the permission check in dispatch().
        return get_object_or_404(guest_queryset(), pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.guest}

    def get_context_data(self, **kwargs):
        return super().get_context_data(title=f"Новый пароль: {self.guest.username}", **kwargs)

    def form_valid(self, form):
        form.save()
        messages.success(self.request, f"Пароль гостя {self.guest.username} изменён.")
        return super().form_valid(form)


class GuestToggleActiveView(ManageGuestsMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        guest = get_object_or_404(guest_queryset(), pk=pk)
        guest.is_active = not guest.is_active
        guest.save(update_fields=["is_active"])
        state = "включён" if guest.is_active else "отключён"
        messages.success(request, f"Гость {guest.username} {state}.")
        return redirect("accounts:guest_list")
