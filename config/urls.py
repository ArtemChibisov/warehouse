from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("guests/", include("accounts.urls")),
    # Placeholder until the search page (stage 1, task 5).
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
]
