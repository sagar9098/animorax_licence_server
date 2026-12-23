import hashlib
from datetime import timedelta

from django import forms
from django.core.cache import cache
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .crypto import purchase_code_hash
from .exceptions import LicenseError
from .models import LicenseAuditEvent, LicenseProduct, LicensePurchase, SellingPlatform
from .owner_demo import is_owner_demo_key, require_demo_product
from .portal import private_response
from .providers import GumroadSaleVerifier, get_sale_verifier
from .purchase_codes import valid_purchase_code


class BuyerVerificationForm(forms.Form):
    platform = forms.ChoiceField(label="Purchase platform", required=False)
    customer_email = forms.EmailField(required=False, label="Buyer email (required for Gumroad and issued licences)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["platform"].choices = [("envato", "CodeCanyon / Envato")] + list(SellingPlatform.objects.filter(is_active=True).exclude(code="envato").values_list("code", "name"))
    product = forms.ModelChoiceField(
        queryset=LicenseProduct.objects.filter(is_active=True),
        empty_label="Choose your product",
    )
    purchase_code = forms.CharField(
        max_length=36,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "spellcheck": "false"}
        ),
        label="Purchase / licence code",
    )

    def clean(self):
        data = super().clean()
        if data.get("purchase_code") and not valid_purchase_code(data["purchase_code"], data.get("platform") or "envato"):
            self.add_error("purchase_code", "Enter a valid licence code for the selected platform.")
        if data.get("platform") == "gumroad" and not data.get("customer_email"):
            self.add_error("customer_email", "Enter the email used for your Gumroad purchase.")
        return data


@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("purchase_code")
def verify_purchase(request):
    form = BuyerVerificationForm(request.POST if request.method == "POST" else None)
    result = None
    limited = False
    if request.method == "POST":
        identity = hashlib.sha256(
            request.META.get("REMOTE_ADDR", "unknown").encode()
        ).hexdigest()
        key = "licensing:buyer-verify:" + identity
        if not cache.add(key, 1, 60):
            try:
                limited = cache.incr(key) > 5
            except ValueError:
                cache.set(key, 1, 60)
        if limited:
            form.add_error(
                None, "Too many requests. Wait one minute before trying again."
            )
        elif form.is_valid():
            code = form.cleaned_data["purchase_code"].lower()
            product = form.cleaned_data["product"]
            try:
                platform = form.cleaned_data.get("platform") or "envato"
                issued = LicensePurchase.objects.select_related("platform").filter(purchase_code_hash=purchase_code_hash(code), verification_source="issued").first()
                if issued:
                    if issued.is_revoked or issued.product_id != product.pk or not issued.platform or not issued.platform.is_active or issued.platform.code != platform or issued.customer_email.casefold() != form.cleaned_data.get("customer_email", "").casefold():
                        raise LicenseError("Purchase details do not match.")
                    result = {"product": product.name, "buyer": "Verified buyer", "license": issued.license_type, "purchased_at": issued.purchased_at, "supported_until": issued.supported_until}
                elif platform == "gumroad":
                    sale = GumroadSaleVerifier().verify(code, product_id=product.gumroad_product_id, customer_email=form.cleaned_data["customer_email"])
                    result = {"product": product.name, "buyer": "Verified Gumroad buyer", "license": "Gumroad licence", "purchased_at": sale.purchased_at, "supported_until": None}
                elif platform != "envato":
                    raise LicenseError("No issued purchase found.")
                elif is_owner_demo_key(code):
                    require_demo_product(product)
                    result = {
                        "product": product.name,
                        "buyer": "Owner demo",
                        "license": "Owner demo grant",
                        "owner_demo": True,
                    }
                else:
                    if not product.envato_item_id:
                        raise LicenseError(
                            "This product is not configured for Envato purchases."
                        )
                    sale = get_sale_verifier().verify(code)
                    if sale.item_id != product.envato_item_id:
                        raise LicenseError("The code is for a different product.")
                    result = {
                        "product": product.name,
                        "buyer": sale.buyer_username,
                        "license": sale.license_type,
                        "purchased_at": sale.purchased_at,
                        "supported_until": sale.supported_until,
                    }
                if result and not result.get("owner_demo"):
                    stored = LicensePurchase.objects.filter(purchase_code_hash=purchase_code_hash(code), product=product).first()
                    expiry = stored.effective_expiry if stored else None
                    if not stored:
                        limits = []
                        if product.licence_validity_days:
                            limits.append(result["purchased_at"] + timedelta(days=product.licence_validity_days))
                        if platform == "gumroad" and sale.expires_at:
                            limits.append(sale.expires_at)
                        expiry = min(limits) if limits else None
                    if expiry and expiry <= timezone.now():
                        raise LicenseError("This licence has expired.")
                    result["expires_at"] = expiry
            except LicenseError:
                form.add_error(
                    None,
                    "The purchase could not be verified. Check the code or contact the author if verification is unavailable.",
                )
                LicenseAuditEvent.objects.create(
                    action="reject",
                    safe_code="…" + code[-4:],
                    metadata={"source": "buyer-website"},
                )
            else:
                form = BuyerVerificationForm()
    response = private_response(
        render(
            request,
            "licensing/buyer.html",
            {
                "form": form,
                "result": result,
                "has_products": LicenseProduct.objects.filter(is_active=True).exists(),
            },
            status=429 if limited else 200,
        )
    )
    if limited:
        response["Retry-After"] = "60"
    return response
