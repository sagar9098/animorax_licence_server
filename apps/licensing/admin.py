from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import path
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from .admin_site import ConsoleModelAdmin
from .models import (
    LicenceExpiryReminder,
    LicenseActivation,
    LicenseAuditEvent,
    LicenseProduct,
    LicensePurchase,
    LicenseRelease,
    SellingPlatform,
)


@admin.register(SellingPlatform)
class SellingPlatformAdmin(ConsoleModelAdmin):
    list_display = ("name", "code", "is_active")
    search_fields = ("name", "code")


@admin.register(LicenceExpiryReminder)
class LicenceExpiryReminderAdmin(ConsoleModelAdmin):
    list_display = ("purchase", "expiry_on", "scheduled_for", "status", "attempts", "last_attempt_at", "sent_at")
    list_filter = ("status",)
    search_fields = ("purchase__customer_email", "purchase__product__code")
    readonly_fields = ("purchase", "expiry_on", "scheduled_for", "expires_at", "status", "attempts", "last_attempt_at", "sent_at", "created_at", "updated_at")
    actions = None

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class IssueLicenceForm(forms.Form):
    domain_limit = forms.TypedChoiceField(
        choices=LicensePurchase.DOMAIN_PLANS, coerce=int, initial=1,
        label="Domain plan",
        help_text="At capacity, a new installation replaces the oldest active one. This does not limit customer login devices.",
    )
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
    expires_at = forms.DateTimeField(
        required=False,
        label="Licence expiry",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
        help_text="Optional expiry in the server timezone (UTC). Blank uses the product validity, or no expiry if unset. Support expiry is separate.",
    )

    def clean_expires_at(self):
        value = self.cleaned_data.get("expires_at")
        if value and value <= timezone.now():
            raise forms.ValidationError("Choose an expiry in the future.")
        return value


@admin.register(LicenseProduct)
class LicenseProductAdmin(ConsoleModelAdmin):
    list_display = ("code", "name", "current_version", "is_active")

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        if "maximum_production_activations" in form.base_fields:
            form.base_fields["maximum_production_activations"] = forms.TypedChoiceField(
                choices=LicensePurchase.DOMAIN_PLANS, coerce=int, initial=1,
                label="Default domain plan (non-CodeCanyon)",
                help_text="Used for new non-CodeCanyon purchases. CodeCanyon always allows one domain. Issued licences have a separate per-purchase plan.",
            )
        return form


@admin.register(LicensePurchase)
class LicensePurchaseAdmin(ConsoleModelAdmin):
    change_list_template = "admin/licensing/purchase_list.html"
    list_select_related = ("product", "platform")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and obj.verification_source == LicensePurchase.VerificationSource.ENVATO:
            return (*fields, "domain_limit")
        return fields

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
        "domain_plan",
        "verification_source",
        "platform",
        "customer_email",
        "is_revoked",
        "licence_expiry",
    )
    exclude = ("encrypted_purchase_code", "purchase_code_hash")
    readonly_fields = (
        "verification_source",
        "platform",
        "product",
        "customer_email",
        "order_reference",
        "provider_expires_at",
        "active_domain_usage",
    )
    list_filter = ("verification_source", "is_revoked")

    @admin.display(description="Licence expiry")
    def licence_expiry(self, purchase):
        return purchase.effective_expiry

    @admin.display(description="Domain plan")
    def domain_plan(self, purchase):
        return f"{purchase.effective_domain_limit} domain licence"

    @admin.display(description="Active production installations")
    def active_domain_usage(self, purchase):
        used = purchase.activations.filter(status="active", environment="production").count()
        return f"{used} / {purchase.effective_domain_limit} domains"


@admin.register(LicenseActivation)
class LicenseActivationAdmin(ConsoleModelAdmin):
    list_display = (
        "domain",
        "environment",
        "status",
        "app_version",
        "last_validated_at",
    )


@admin.register(LicenseRelease)
class LicenseReleaseAdmin(ConsoleModelAdmin):
    from .portal_forms import ReleaseForm
    form = ReleaseForm
    list_display = ("product", "version", "published_at", "is_active")


@admin.register(LicenseAuditEvent)
class LicenseAuditEventAdmin(ConsoleModelAdmin):
    list_display = ("action", "domain", "safe_code", "created_at")
    readonly_fields = tuple(field.name for field in LicenseAuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
