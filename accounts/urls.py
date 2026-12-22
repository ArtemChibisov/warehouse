from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.GuestListView.as_view(), name="guest_list"),
    path("new/", views.GuestCreateView.as_view(), name="guest_create"),
    path("<int:pk>/password/", views.GuestPasswordView.as_view(), name="guest_password"),
    path("<int:pk>/toggle/", views.GuestToggleActiveView.as_view(), name="guest_toggle"),
]
