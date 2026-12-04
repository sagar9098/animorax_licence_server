from django.urls import path

from . import portal

app_name = "licensing-portal"
urlpatterns = [
    path("", portal.home, name="home"),
    path("login/", portal.AuthorLoginView.as_view(), name="login"),
    path("logout/", portal.AuthorLogoutView.as_view(), name="logout"),
    path("public-key/", portal.public_key_download, name="public-key"),
]
