"""Branded administration shell; existing model permissions and actions stay intact."""

from datetime import timedelta

from django.contrib.admin import AdminSite, ModelAdmin
from django.contrib.admin.apps import AdminConfig
from django.db.models import Case, DateTimeField, F, When
from django.db.models.functions import Least
from django.utils import timezone

MODEL_LABELS = {
    "LicenseProduct": (
        "Products",
        "Products, platform IDs and licence validity",
        "box",
    ),
    "LicensePurchase": (
        "Purchases & licences",
        "Buyer records, expiry and revocation",
        "key",
    ),
    "LicenseActivation": (
        "Activations",
        "Registered domains and installation status",
        "globe",
    ),
    "SellingPlatform": (
        "Selling platforms",
        "Enable the stores where you sell",
        "store",
    ),
    "LicenceExpiryReminder": (
        "Expiry reminders",
        "Delivery history and failed reminders",
        "mail",
    ),
    "LicenseRelease": (
        "Software releases",
        "Publish versions and download metadata",
        "upload",
    ),
    "LicenseAuditEvent": (
        "Audit log",
        "Read-only licence activity and security history",
        "history",
    ),
    "User": ("Owner accounts", "Manage sign-in and account access", "users"),
    "Group": ("Access groups", "Review grouped model permissions", "shield"),
}


class LicenceAdminSite(AdminSite):
    site_header = "AnimoraX Licence Console"
    site_title = "AnimoraX Licence Console"
    index_title = "Overview"
    index_template = "admin/licensing/dashboard.html"
    app_index_template = "admin/licensing/dashboard.html"
    login_template = "admin/licensing/login.html"
    site_url = "/licensing/"

    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label)
        for app in app_list:
            for model in app["models"]:
                label = MODEL_LABELS.get(model["object_name"])
                if label:
                    (
                        model["name"],
                        model["console_description"],
                        model["console_icon"],
                    ) = label
        return app_list

    def index(self, request, extra_context=None):
        from .models import (
            LicenceExpiryReminder,
            LicenseActivation,
            LicenseProduct,
            LicensePurchase,
        )

        now = timezone.now()
        stats = {
            key: None for key in ("products", "activations", "expiring", "attention")
        }

        def can_view(model):
            model_admin = self._registry.get(model)
            return bool(model_admin and model_admin.has_view_permission(request))

        if can_view(LicenseProduct):
            stats["products"] = LicenseProduct.objects.filter(is_active=True).count()
        if can_view(LicenseActivation):
            stats["activations"] = LicenseActivation.objects.filter(
                status="active"
            ).count()
        if can_view(LicensePurchase):
            upcoming = LicensePurchase.objects.filter(is_revoked=False).annotate(
                effective=Case(
                    When(expires_at__isnull=True, then=F("provider_expires_at")),
                    When(provider_expires_at__isnull=True, then=F("expires_at")),
                    default=Least("expires_at", "provider_expires_at"),
                    output_field=DateTimeField(),
                )
            )
            stats["expiring"] = upcoming.filter(
                effective__gte=now, effective__lte=now + timedelta(days=30)
            ).count()
        if can_view(LicenceExpiryReminder):
            stats["attention"] = LicenceExpiryReminder.objects.filter(
                status__in=("failed", "uncertain", "sending")
            ).count()
        return super().index(request, {**(extra_context or {}), "console_stats": stats})


class LicenceAdminConfig(AdminConfig):
    default_site = "apps.licensing.admin_site.LicenceAdminSite"


class ConsoleModelAdmin(ModelAdmin):
    def changelist_view(self, request, extra_context=None):
        label = MODEL_LABELS.get(self.model.__name__)
        context = {"title": label[0], "subtitle": label[1]} if label else {}
        return super().changelist_view(request, {**context, **(extra_context or {})})

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        singular = {
            "LicenseProduct": "product", "LicensePurchase": "licence",
            "LicenseActivation": "activation", "SellingPlatform": "selling platform",
            "LicenceExpiryReminder": "expiry reminder", "LicenseRelease": "software release",
            "LicenseAuditEvent": "audit event",
        }.get(self.model.__name__, str(self.opts.verbose_name))
        context = {"title": f"{'Edit' if object_id else 'Add'} {singular}", "subtitle": None}
        return super().changeform_view(request, object_id, form_url, {**context, **(extra_context or {})})

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        labels = {"envato_item_id": "Envato item ID", "gumroad_product_id": "Gumroad product ID", "licence_validity_days": "Default validity (days)", "expires_at": "Licence expiry", "supported_until": "Support expiry", "is_revoked": "Revoke this licence", "buyer_username": "Buyer display name"}
        for name, label in labels.items():
            if name in form.base_fields:
                form.base_fields[name].label = label
        return form
