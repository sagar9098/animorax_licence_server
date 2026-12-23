import json
import re
from dataclasses import dataclass
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.common.outbound import urlopen

from .exceptions import LicenseConfigurationError, LicenseVerificationError
from .purchase_codes import GUMROAD_CODE_PATTERN


@dataclass(frozen=True)
class VerifiedSale:
    item_id: int
    buyer_username: str
    license_type: str
    purchased_at: datetime
    supported_until: datetime | None


def _aware(value):
    parsed = parse_datetime(value or "")
    if not parsed:
        raise LicenseVerificationError("Envato returned an invalid sale date.")
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


class EnvatoSaleVerifier:
    def verify(self, purchase_code):
        if not settings.ENVATO_AUTHOR_TOKEN:
            raise LicenseConfigurationError("ENVATO_AUTHOR_TOKEN is not configured.")
        url = f"{settings.ENVATO_API_URL}?{urlencode({'code': purchase_code})}"
        request = Request(
            url,
            headers={
                "Authorization": f"Bearer {settings.ENVATO_AUTHOR_TOKEN}",
                "User-Agent": "AnimoraX-License-Server/1.0",
            },
        )
        try:
            with urlopen(request, timeout=10) as response:
                data = json.load(response)
        except HTTPError as error:
            if error.code == 429:
                raise LicenseVerificationError(
                    "Purchase verification is rate limited; retry later."
                ) from error
            if error.code in {401, 403, 404}:
                raise LicenseVerificationError(
                    "The purchase code could not be verified."
                ) from error
            raise LicenseVerificationError(
                "The Envato verification service is unavailable."
            ) from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            raise LicenseVerificationError(
                "The Envato verification service is unavailable."
            ) from error
        item = data.get("item") or {}
        return VerifiedSale(
            item_id=int(item.get("id") or 0),
            buyer_username=data.get("buyer") or "",
            license_type=data.get("license") or "",
            purchased_at=_aware(data.get("sold_at")),
            supported_until=(
                _aware(data["supported_until"]) if data.get("supported_until") else None
            ),
        )


def get_sale_verifier():
    if settings.LICENSE_VERIFIER_MODE != "envato":
        raise LicenseConfigurationError(
            "Only the Envato verifier is permitted outside injected tests."
        )
    return EnvatoSaleVerifier()


@dataclass(frozen=True)
class VerifiedGumroadSale:
    product_id: str
    email: str
    purchased_at: datetime
    order_reference: str
    expires_at: datetime | None = None


class GumroadSaleVerifier:
    """Official license verification only; Gumroad usage counters are not mutated."""

    endpoint = "https://api.gumroad.com/v2/licenses/verify"

    def verify(self, purchase_code, *, product_id, customer_email):
        if not product_id:
            raise LicenseConfigurationError(
                "Configure this product's Gumroad product ID first."
            )
        if not re.fullmatch(GUMROAD_CODE_PATTERN, purchase_code):
            raise LicenseVerificationError(
                "Enter the Gumroad licence key from your receipt."
            )
        request = Request(
            self.endpoint,
            data=urlencode(
                {
                    "product_id": product_id,
                    "license_key": purchase_code.upper(),
                    "increment_uses_count": "false",
                }
            ).encode(),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": "AnimoraX-License-Server/1.1.1",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=10) as response:
                raw = response.read(65537)
                if len(raw) > 65536:
                    raise ValueError
                data = json.loads(raw)
        except HTTPError as error:
            if error.code == 404:
                raise LicenseVerificationError(
                    "The Gumroad licence could not be verified."
                ) from None
            raise LicenseConfigurationError(
                "Gumroad verification is unavailable; retry later."
            ) from None
        except (URLError, TimeoutError, OSError, ValueError) as error:
            raise LicenseConfigurationError(
                "Gumroad verification is unavailable; retry later."
            ) from error
        if not isinstance(data, dict) or data.get("success") is not True:
            raise LicenseVerificationError("The Gumroad licence could not be verified.")
        purchase = data.get("purchase")
        if not isinstance(purchase, dict):
            raise LicenseVerificationError("Gumroad returned an invalid purchase.")
        if (
            purchase.get("product_id") != product_id
            or not isinstance(purchase.get("email"), str)
            or purchase["email"].strip().casefold() != customer_email.strip().casefold()
            or not isinstance(purchase.get("license_key"), str)
            or purchase["license_key"].casefold() != purchase_code.casefold()
        ):
            raise LicenseVerificationError(
                "The Gumroad product, licence or purchase email does not match."
            )
        if any(
            purchase.get(key) is not False
            for key in ("refunded", "disputed", "chargebacked")
        ):
            raise LicenseVerificationError(
                "This Gumroad purchase is not eligible for activation."
            )
        subscription_ends = []
        for key in (
            "subscription_ended_at",
            "subscription_cancelled_at",
            "subscription_failed_at",
        ):
            value = purchase.get(key)
            if value is not None:
                try:
                    ended = _aware(value)
                except (TypeError, ValueError, LicenseVerificationError) as error:
                    raise LicenseVerificationError(
                        "Gumroad returned invalid subscription information."
                    ) from error
                if ended <= timezone.now():
                    raise LicenseVerificationError(
                        "This Gumroad subscription has ended."
                    )
                subscription_ends.append(ended)
        try:
            purchased_at = _aware(
                purchase.get("sale_timestamp") or purchase.get("created_at")
            )
        except (TypeError, ValueError, LicenseVerificationError) as error:
            raise LicenseVerificationError(
                "Gumroad returned an invalid purchase date."
            ) from error
        reference = purchase.get("sale_id") or purchase.get("id")
        if not isinstance(reference, str) or not reference or len(reference) > 160:
            raise LicenseVerificationError(
                "Gumroad returned an invalid sale reference."
            )
        return VerifiedGumroadSale(
            product_id, purchase["email"].strip(), purchased_at, reference,
            min(subscription_ends) if subscription_ends else None,
        )
