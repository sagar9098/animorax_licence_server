import io
import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs

from django.test import SimpleTestCase
from django.utils import timezone

from apps.licensing.exceptions import LicenseConfigurationError, LicenseError
from apps.licensing.providers import GumroadSaleVerifier, VerifiedGumroadSale
from apps.licensing.serializers import ActivateLicenseSerializer
from apps.licensing.services import activate_license, validate_license

from .test_selling_platforms import IssuedLicenceTests

CODE = "A1B2C3D4-E5F60718-9ABCDEF0-1234ABCD"
PRODUCT_ID = "example-gumroad-product-id=="
EMAIL = "buyer@example.com"


def purchase_response(**changes):
    purchase = {
        "product_id": PRODUCT_ID,
        "email": EMAIL,
        "license_key": CODE,
        "sale_id": "example-sale-id",
        "sale_timestamp": "2026-12-20T10:00:00Z",
        "refunded": False,
        "disputed": False,
        "chargebacked": False,
        "subscription_ended_at": None,
        "subscription_cancelled_at": None,
        "subscription_failed_at": None,
    }
    purchase.update(changes)
    return {"success": True, "purchase": purchase}


class GumroadProviderTests(SimpleTestCase):
    def verify(self, response):
        with patch(
            "apps.licensing.providers.urlopen",
            return_value=io.BytesIO(json.dumps(response).encode()),
        ) as transport:
            result = GumroadSaleVerifier().verify(
                CODE.lower(), product_id=PRODUCT_ID, customer_email=EMAIL.upper()
            )
            return result, transport.call_args

    def test_official_form_request_does_not_increment_uses(self):
        result, args = self.verify(purchase_response())
        request = args.args[0]
        self.assertEqual(request.full_url, "https://api.gumroad.com/v2/licenses/verify")
        self.assertEqual(request.method, "POST")
        self.assertEqual(
            parse_qs(request.data.decode()),
            {
                "product_id": [PRODUCT_ID],
                "license_key": [CODE],
                "increment_uses_count": ["false"],
            },
        )
        self.assertEqual(args.kwargs["timeout"], 10)
        self.assertNotIn("Authorization", request.headers)
        self.assertEqual(result.email, EMAIL)

    def test_mismatches_and_revoked_purchases_are_rejected(self):
        for change in (
            {"email": "other@example.com"},
            {"product_id": "other"},
            {"license_key": "other"},
            {"refunded": True},
            {"disputed": True},
            {"chargebacked": True},
            {"email": None},
            {"sale_id": ""},
            {"sale_timestamp": "bad"},
        ):
            with self.subTest(change=change), self.assertRaises(LicenseError):
                self.verify(purchase_response(**change))

    def test_missing_status_fields_fail_closed(self):
        for field in ("refunded", "disputed", "chargebacked"):
            response = purchase_response()
            del response["purchase"][field]
            with self.subTest(field=field), self.assertRaises(LicenseError):
                self.verify(response)

    def test_subscription_end_and_invalid_dates_rejected(self):
        for field in (
            "subscription_ended_at",
            "subscription_cancelled_at",
            "subscription_failed_at",
        ):
            for date in ("2020-01-01T00:00:00Z", "invalid"):
                with (
                    self.subTest(field=field, date=date),
                    self.assertRaises(LicenseError),
                ):
                    self.verify(purchase_response(**{field: date}))

    def test_future_subscription_end_remains_eligible(self):
        self.verify(
            purchase_response(
                subscription_cancelled_at=(
                    timezone.now() + timedelta(days=30)
                ).isoformat()
            )
        )

    def test_malformed_provider_results_rejected(self):
        for payload in (
            [],
            None,
            {"success": "true"},
            {"success": False},
            {"success": True, "purchase": []},
        ):
            with self.subTest(payload=payload), self.assertRaises(LicenseError):
                self.verify(payload)

    def test_unavailable_provider_never_verifies(self):
        for error in (
            URLError("unreachable"),
            HTTPError("https://api.gumroad.com", 429, "limited", {}, None),
            HTTPError("https://api.gumroad.com", 404, "missing", {}, None),
        ):
            with (
                self.subTest(error=error),
                patch("apps.licensing.providers.urlopen", side_effect=error),
                self.assertRaises(LicenseError),
            ):
                GumroadSaleVerifier().verify(
                    CODE, product_id=PRODUCT_ID, customer_email=EMAIL
                )

    def test_invalid_json_and_oversized_response_rejected(self):
        for raw in (b"not-json", b"x" * 65537):
            with (
                patch("apps.licensing.providers.urlopen", return_value=io.BytesIO(raw)),
                self.assertRaises(LicenseConfigurationError),
            ):
                GumroadSaleVerifier().verify(
                    CODE, product_id=PRODUCT_ID, customer_email=EMAIL
                )

    def test_unconfigured_product_does_not_call_provider(self):
        with (
            patch("apps.licensing.providers.urlopen") as transport,
            self.assertRaises(LicenseConfigurationError),
        ):
            GumroadSaleVerifier().verify(CODE, product_id=None, customer_email=EMAIL)
        transport.assert_not_called()

    def test_platform_specific_input_formats(self):
        data = {
            "platform_code": "gumroad",
            "product_code": "test",
            "purchase_code": CODE,
            "customer_email": EMAIL,
            "domain": "example.com",
            "installation_id": str(uuid.uuid4()),
            "app_version": "1",
            "environment": "production",
        }
        self.assertTrue(ActivateLicenseSerializer(data=data).is_valid())
        self.assertFalse(
            ActivateLicenseSerializer(
                data={**data, "platform_code": "envato"}
            ).is_valid()
        )
        self.assertFalse(
            ActivateLicenseSerializer(
                data={**data, "platform_code": "unknown"}
            ).is_valid()
        )


class GumroadActivationTests(IssuedLicenceTests):
    # Reuse only the isolated signing/author setup; inherited issued-code tests
    # also exercise backwards compatibility with the new product schema.
    def setUp(self):
        super().setUp()
        from apps.licensing.models import SellingPlatform

        self.product.gumroad_product_id = PRODUCT_ID
        self.product.save(update_fields=["gumroad_product_id"])
        self.gumroad = SellingPlatform.objects.create(code="gumroad", name="Gumroad")
        self.gumroad_data = {
            **self.data,
            "platform_code": "gumroad",
            "purchase_code": CODE,
        }
        self.sale = VerifiedGumroadSale(
            PRODUCT_ID, EMAIL, timezone.now(), "sale-reference"
        )

    def test_gumroad_activation_keeps_platform_and_encrypted_code(self):
        with patch(
            "apps.licensing.services.GumroadSaleVerifier.verify", return_value=self.sale
        ):
            activation, token, created = activate_license(**self.gumroad_data)
            same, _, second_created = activate_license(**self.gumroad_data)
        purchase = activation.purchase
        self.assertTrue(created)
        self.assertFalse(second_created)
        self.assertEqual(same.pk, activation.pk)
        self.assertEqual(purchase.verification_source, "gumroad")
        self.assertEqual(purchase.platform_id, self.gumroad.pk)
        self.assertEqual(purchase.order_reference, "sale-reference")
        self.assertNotIn(CODE.lower(), purchase.encrypted_purchase_code)
        self.assertTrue(token)

    def test_disabled_platform_does_not_contact_gumroad(self):
        self.gumroad.is_active = False
        self.gumroad.save()
        with (
            patch("apps.licensing.services.GumroadSaleVerifier.verify") as verify,
            self.assertRaises(LicenseError),
        ):
            activate_license(**self.gumroad_data)
        verify.assert_not_called()

    def test_periodic_validation_rechecks_entitlement_and_limits_calls(self):
        with patch(
            "apps.licensing.services.GumroadSaleVerifier.verify", return_value=self.sale
        ) as verify:
            activation, token, _ = activate_license(**self.gumroad_data)
            activation, token = validate_license(
                token=token,
                domain=activation.domain,
                installation_id=activation.installation_id,
                app_version="1",
            )
            self.assertEqual(verify.call_count, 1)
        purchase = activation.purchase
        purchase.last_verified_at = timezone.now() - timedelta(minutes=11)
        purchase.save(update_fields=["last_verified_at"])
        with (
            patch(
                "apps.licensing.services.GumroadSaleVerifier.verify",
                side_effect=LicenseError("refunded"),
            ),
            self.assertRaises(LicenseError),
        ):
            validate_license(
                token=token,
                domain=activation.domain,
                installation_id=activation.installation_id,
                app_version="1",
            )
        activation.refresh_from_db()
        self.assertEqual(activation.status, "active")

    def test_existing_issued_gumroad_uuid_still_works(self):
        self.purchase.platform = self.gumroad
        self.purchase.save(update_fields=["platform"])
        with patch("apps.licensing.services.GumroadSaleVerifier.verify") as verify:
            activate_license(**{**self.data, "platform_code": "gumroad"})
        verify.assert_not_called()

    def test_public_buyer_page_uses_gumroad_and_requires_purchase_email(self):
        with patch(
            "apps.licensing.buyer.GumroadSaleVerifier.verify", return_value=self.sale
        ) as verify:
            response = self.client.post(
                "/",
                {
                    "platform": "gumroad",
                    "product": str(self.product.pk),
                    "purchase_code": CODE,
                    "customer_email": EMAIL,
                },
            )
        self.assertEqual(response.status_code, 200)
        verify.assert_called_once_with(
            CODE.lower(), product_id=PRODUCT_ID, customer_email=EMAIL
        )
        self.assertContains(response, "Verified Gumroad buyer")
        with patch("apps.licensing.buyer.GumroadSaleVerifier.verify") as verify:
            response = self.client.post(
                "/",
                {
                    "platform": "gumroad",
                    "product": str(self.product.pk),
                    "purchase_code": CODE,
                },
            )
        verify.assert_not_called()
        self.assertContains(response, "Enter the email used for your Gumroad purchase.")

    def test_activation_api_accepts_native_key_format(self):
        with patch(
            "apps.licensing.services.GumroadSaleVerifier.verify", return_value=self.sale
        ):
            response = self.client.post(
                "/api/v1/licences/activate/",
                {
                    **self.gumroad_data,
                    "installation_id": str(self.gumroad_data["installation_id"]),
                },
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["status"], "success")

    def test_provider_expiry_is_stored_and_renewal_keeps_author_limit(self):
        from dataclasses import replace

        from apps.licensing.crypto import verify_license_token

        self.product.licence_validity_days = 30
        self.product.save()
        expiry = timezone.now() + timedelta(days=5)
        with patch(
            "apps.licensing.services.GumroadSaleVerifier.verify",
            return_value=replace(self.sale, expires_at=expiry),
        ):
            activation, token, _ = activate_license(**self.gumroad_data)
        self.assertEqual(activation.purchase.provider_expires_at, expiry)
        self.assertEqual(
            verify_license_token(token)["expires_at"], int(expiry.timestamp())
        )
        author_expiry = activation.purchase.expires_at
        with patch(
            "apps.licensing.services.GumroadSaleVerifier.verify", return_value=self.sale
        ):
            activation, token, _ = activate_license(**self.gumroad_data)
        self.assertIsNone(activation.purchase.provider_expires_at)
        self.assertEqual(activation.purchase.expires_at, author_expiry)
        self.assertEqual(
            verify_license_token(token)["expires_at"], int(author_expiry.timestamp())
        )
