from django.urls import path

from . import views

app_name = "sync"

urlpatterns = [
    path("", views.discrepancies, name="discrepancies"),
    path("run/", views.run_now, name="run_now"),
    path("status/", views.run_status, name="run_status"),
    path("<int:pk>/<slug:action>/", views.resolve, name="resolve"),
]
