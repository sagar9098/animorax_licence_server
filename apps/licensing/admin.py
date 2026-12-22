from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from .models import (
    LicenseActivation,
    LicenseAuditEvent,
    LicenseProduct,
    LicensePurchase,
    LicenseRelease,
    SellingPlatform,
)


@admin.register(SellingPlatform)
class SellingPlatformAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active")
    search_fields = ("name", "code")


class IssueLicenceForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=LicenseProduct.objects.filter(is_active=True)
    )
    platform = forms.ModelChoiceField(
        queryset=SellingPlatform.objects.filter(is_active=True).exclude(code="envato")
    )
    customer_email = forms.EmailField(
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "buyer@example.com"}
        )
    )
    order_reference = forms.CharField(
        max_length=160,
        help_text="Confirmed sale/order reference from the selling platform.",
    )
    supported_until = forms.DateTimeField(
        required=False,
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
        ),
        help_text="Optional support expiry in the server timezone.",
    )


@admin.register(LicenseProduct)
class LicenseProductAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "current_version", "is_active")


@admin.register(LicensePurchase)
class LicensePurchaseAdmin(admin.ModelAdmin):
    change_list_template = "admin/licensing/purchase_list.html"

    def get_urls(self):
        return [
            path(
                "issue/",
                self.admin_site.admin_view(
                    never_cache(sensitive_post_parameters()(self.issue))
                ),
                name="licensing_issue_purchase",
            )
        ] + super().get_urls()

    def issue(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        from .services import issue_purchase

        form = IssueLicenceForm(request.POST or None)
        code = None
        purchase = None
        if request.method == "POST" and form.is_valid():
            from .exceptions import LicenseError

            try:
                purchase, code = issue_purchase(**form.cleaned_data, actor=request.user)
            except LicenseError:
                form.add_error(
                    None,
                    "The licence could not be issued. Check the author configuration and selected product/platform.",
                )
        response = render(
            request,
            "admin/licensing/issue_purchase.html",
            {
                **self.admin_site.each_context(request),
                "title": "Issue licence for a confirmed sale",
                "form": form,
                "issued_code": code,
                "issued_purchase": purchase,
            },
        )
        response["Cache-Control"] = "private, no-store"
        response["Referrer-Policy"] = "no-referrer"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    def has_add_permission(self, request):
        return False

    list_display = (
        "buyer_username",
        "product",
        "license_type",
        "verification_source",
        "platform",
        "customer_email",
        "is_revoked",
    )
    exclude = ("encrypted_purchase_code", "purchase_code_hash")
    readonly_fields = (
        "verification_source",
        "platform",
        "product",
        "customer_email",
        "order_reference",
    )
    list_filter = ("verification_source", "is_revoked")


@admin.register(LicenseActivation)
class LicenseActivationAdmin(admin.ModelAdmin):
    list_display = (
        "domain",
        "environment",
        "status",
        "app_version",
        "last_validated_at",
    )


@admin.register(LicenseRelease)
class LicenseReleaseAdmin(admin.ModelAdmin):
    list_display = ("product", "version", "published_at", "is_active")


@admin.register(LicenseAuditEvent)
class LicenseAuditEventAdmin(admin.ModelAdmin):
    list_display = ("action", "domain", "safe_code", "created_at")
    readonly_fields = tuple(field.name for field in LicenseAuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
