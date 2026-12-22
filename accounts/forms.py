from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import Group
from django.db import transaction

from .roles import GUEST_GROUP


class GuestCreateForm(UserCreationForm):
    """Creates a user that can only search: member of the guest group, no staff rights."""

    class Meta(UserCreationForm.Meta):
        fields = ("username",)

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=True)
        user.groups.add(Group.objects.get(name=GUEST_GROUP))
        return user
