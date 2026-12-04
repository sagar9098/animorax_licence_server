"""Explicit first-party demo grants configured only on the author's server."""
import hmac

from django.conf import settings

from .crypto import normalize_purchase_code, purchase_code_hash
from .exceptions import LicenseEntitlementError


def is_owner_demo_key(purchase_code):
    configured = getattr(settings, "LICENSE_OWNER_DEMO_KEY", "")
    return bool(configured) and hmac.compare_digest(
        configured.encode(), normalize_purchase_code(purchase_code).encode()
    )


def require_demo_product(product):
    if product.code != settings.LICENSE_PRODUCT_CODE or not product.is_active:
        raise LicenseEntitlementError("This product is not eligible for an owner demo.")


def require_active_demo(purchase):
    if purchase.verification_source != "owner_demo":
        return
    configured = getattr(settings, "LICENSE_OWNER_DEMO_KEY", "")
    if not configured or not hmac.compare_digest(
        purchase.purchase_code_hash, purchase_code_hash(configured)
    ):
        raise LicenseEntitlementError("This owner demo grant is no longer enabled.")
    require_demo_product(purchase.product)
