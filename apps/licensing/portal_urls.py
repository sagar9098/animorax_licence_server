from django.urls import path

from . import portal
from . import backup_views

app_name = "licensing-portal"
urlpatterns = [
    path("database/", backup_views.database_backup, name="database-backup"),
    path(
        "mail/<uuid:purchase_id>/", backup_views.licence_mail_status, name="mail-status"
    ),
    path(
        "mail/<uuid:purchase_id>/retry/",
        backup_views.retry_licence_email,
        name="mail-retry",
    ),
    path("", portal.home, name="home"),
    path("login/", portal.AuthorLoginView.as_view(), name="login"),
    path("logout/", portal.AuthorLogoutView.as_view(), name="logout"),
    path("public-key/", portal.public_key_download, name="public-key"),
]
