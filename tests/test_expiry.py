from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

from django.test import TestCase
from django.utils import timezone

from apps.licensing.admin import IssueLicenceForm
from apps.licensing.crypto import verify_license_token
from apps.licensing.exceptions import LicenseError
from apps.licensing.services import activate_license, issue_purchase, validate_license

from .test_selling_platforms import IssuedLicenceTests


class LicenceExpiryTests(TestCase):
    setUp = IssuedLicenceTests.setUp

    def test_issued_expiry_is_saved(self):
        expiry = timezone.now() + timedelta(days=30)
        purchase, _ = issue_purchase(
            product=self.product,
            platform=self.platform,
            customer_email="buyer@example.com",
            order_reference="expiring",
            actor=SimpleNamespace(is_superuser=True, pk=1),
            expires_at=expiry,
        )
        self.assertEqual(purchase.effective_expiry, expiry)

    def test_product_default_does_not_change_existing_purchase(self):
        self.product.licence_validity_days = 30
        self.product.save()
        before = timezone.now()
        purchase, _ = issue_purchase(
            product=self.product,
            platform=self.platform,
            customer_email="buyer@example.com",
            order_reference="default",
            actor=SimpleNamespace(is_superuser=True, pk=1),
        )
        self.assertGreaterEqual(purchase.expires_at, before + timedelta(days=30))
        self.purchase.refresh_from_db()
        self.assertIsNone(self.purchase.expires_at)

    def test_expired_purchase_cannot_activate(self):
        self.purchase.expires_at = timezone.now() - timedelta(seconds=1)
        self.purchase.save()
        with self.assertRaises(LicenseError):
            activate_license(**self.data)

    def test_new_token_caps_online_and_grace_windows(self):
        expiry = timezone.now() + timedelta(minutes=2)
        self.purchase.expires_at = expiry
        self.purchase.save()
        _, token, _ = activate_license(**self.data)
        claims = verify_license_token(token)
        self.assertEqual(claims["expires_at"], int(expiry.timestamp()))
        self.assertLessEqual(claims["online_valid_until"], claims["expires_at"])
        self.assertLessEqual(claims["grace_until"], claims["expires_at"])
        with self.assertRaises(LicenseError):
            verify_license_token(token, now=expiry)
        # Verify interoperability with the marketplace's actual token verifier.
        source = (
            Path(__file__).resolve().parents[2] / "backend/apps/licensing/crypto.py"
        )
        spec = spec_from_file_location("apps.licensing.buyer_expiry_verifier", source)
        buyer = module_from_spec(spec)
        spec.loader.exec_module(buyer)
        self.assertEqual(
            buyer.verify_license_token(token)["expires_at"], claims["expires_at"]
        )
        with self.assertRaises(LicenseError):
            buyer.verify_license_token(token, now=expiry)

    def test_author_expiry_edit_blocks_next_online_validation(self):
        activation, token, _ = activate_license(**self.data)
        self.purchase.expires_at = timezone.now() - timedelta(seconds=1)
        self.purchase.save()
        with self.assertRaises(LicenseError):
            validate_license(
                token=token,
                domain=activation.domain,
                installation_id=activation.installation_id,
                app_version="1",
            )

    def test_earlier_provider_or_author_date_wins(self):
        self.purchase.expires_at = timezone.now() + timedelta(days=30)
        self.purchase.provider_expires_at = timezone.now() + timedelta(days=5)
        self.assertEqual(
            self.purchase.effective_expiry, self.purchase.provider_expires_at
        )

    def test_support_expiry_does_not_expire_a_lifetime_licence(self):
        self.purchase.supported_until = timezone.now() - timedelta(days=1)
        self.purchase.save()
        _, token, _ = activate_license(**self.data)
        self.assertIsNone(verify_license_token(token)["expires_at"])

    def test_expired_issue_date_is_rejected_by_form(self):
        form = IssueLicenceForm(
            data={
                "product": str(self.product.pk),
                "platform": self.platform.pk,
                "customer_email": "buyer@example.com",
                "order_reference": "bad",
                "expires_at": "2020-01-01T00:00",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("expires_at", form.errors)
