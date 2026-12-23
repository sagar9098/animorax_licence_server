import re
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm

from .models import LicenseProduct, LicensePurchase, LicenseRelease, SellingPlatform


class AuthorAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        max_length=1024,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def confirm_login_allowed(self, user):
        if not user.is_active or not user.is_superuser:
            raise self.get_invalid_login_error()


class ProductForm(forms.ModelForm):
    maximum_production_activations = forms.TypedChoiceField(
        choices=LicensePurchase.DOMAIN_PLANS, coerce=int, initial=1,
        label="Default domain plan (non-CodeCanyon)",
        help_text="Used for new non-CodeCanyon purchases. Issued licences have their own plan. CodeCanyon always allows one domain.",
    )

    class Meta:
        model = LicenseProduct
        fields = (
            "code",
            "name",
            "envato_item_id",
            "gumroad_product_id",
            "licence_validity_days",
            "current_version",
            "maximum_production_activations",
            "is_active",
        )
        labels = {
            "envato_item_id": "Envato item ID",
            "maximum_production_activations": "Production activation limit",
        }
        help_texts = {
            "gumroad_product_id": "Optional. Copy the exact product_id from the Gumroad product's License key block, not its permalink.",
            "envato_item_id": (
                "Optional for owner demos. A real item ID is required "
                "for Envato purchases."
            ),
        }

    def clean_gumroad_product_id(self):
        return (self.cleaned_data.get("gumroad_product_id") or "").strip() or None

    def clean_current_version(self):
        value = self.cleaned_data["current_version"].strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?", value):
            raise forms.ValidationError("Use a version such as 1.1.0.")
        return value


class ReleaseForm(forms.ModelForm):
    target_platforms = forms.MultipleChoiceField(
        required=False, widget=forms.CheckboxSelectMultiple,
        label="Show update to buyers from",
        help_text="Select only marketplaces that have approved this version. No selection means no buyers receive the update.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["target_platforms"].choices = [("envato", "CodeCanyon / Envato")] + list(SellingPlatform.objects.exclude(code="envato").values_list("code", "name"))


    class Meta:
        model = LicenseRelease
        fields = (
            "product",
            "version",
            "download_url",
            "sha256",
            "release_notes",
            "target_platforms",
            "requires_active_support",
            "published_at",
            "is_active",
        )
        labels = {"sha256": "Package SHA-256 (optional)", "download_url": "HTTPS download URL (optional)"}
        widgets = {
            "release_notes": forms.Textarea(attrs={"rows": 3}),
            "published_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
        }

    def clean_sha256(self):
        value = self.cleaned_data["sha256"].strip().lower()
        if value and not re.fullmatch(r"[0-9a-f]{64}", value):
            raise forms.ValidationError(
                "Enter the package's 64-character SHA-256 hash."
            )
        return value


class ClientConfigForm(forms.Form):
    server_url = forms.URLField(label="Licence API base URL", max_length=500)

    def clean_server_url(self):
        value = self.cleaned_data["server_url"].rstrip("/")
        parsed = urlsplit(value)
        local = settings.DEBUG and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            (parsed.scheme != "https" and not local)
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise forms.ValidationError(
                "Use a public HTTPS API URL. Local HTTP is allowed only in development."
            )
        if not parsed.path.endswith("/api/v1/licences"):
            raise forms.ValidationError("The API base must end in /api/v1/licences.")
        return value


class TokenForm(forms.Form):
    token = forms.CharField(
        label="Signed activation token",
        max_length=16384,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "spellcheck": "false"}
        ),
    )
