import uuid
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.licensing.exceptions import LicenseError
from apps.licensing.licence_mail import deliver_licence
from apps.licensing.models import LicenseProduct, LicensePurchase, SellingPlatform
from apps.licensing.providers import VerifiedSale
from apps.licensing.services import (
    activate_license,
    issue_purchase,
    refresh_support_window,
)


class IssuedLicenceTests(TestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.config = override_settings(
            LICENSE_PURCHASE_ENCRYPTION_KEY=Fernet.generate_key().decode(),
            LICENSE_ED25519_PRIVATE_KEY=key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode(),
            LICENSE_ED25519_PUBLIC_KEY=key.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode(),
            LICENSE_SERVER_ROLE="author",
        )
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.product = LicenseProduct.objects.create(
            code="test", name="Test", current_version="1"
        )
        self.platform = SellingPlatform.objects.create(
            code="direct", name="Direct store"
        )
        self.purchase, self.code = issue_purchase(
            product=self.product,
            platform=self.platform,
            customer_email="buyer@example.com",
            order_reference="sale-1",
            actor=SimpleNamespace(is_superuser=True, pk=1),
        )
        self.data = {
            "product_code": "test",
            "purchase_code": self.code,
            "customer_email": "buyer@example.com",
            "domain": "example.com",
            "installation_id": uuid.uuid4(),
            "app_version": "1",
            "environment": "production",
            "platform_code": "direct",
        }

    def test_issued_code_activates_and_respects_domain_limit(self):
        activation, token, _created = activate_license(**self.data)
        self.assertEqual(activation.purchase_id, self.purchase.pk)
        self.assertTrue(token)
        replacement, _, _ = activate_license(
            **{
                **self.data,
                "installation_id": uuid.uuid4(),
                "domain": "another.example",
            }
        )
        activation.refresh_from_db()
        self.assertEqual(activation.status, "deactivated")
        self.assertEqual(replacement.status, "active")

    def test_mismatched_details_rejected(self):
        for patch in [
            {"platform_code": "envato"},
            {"customer_email": "other@example.com"},
            {"purchase_code": str(uuid.uuid4())},
        ]:
            with self.subTest(patch=patch), self.assertRaises(LicenseError):
                activate_license(**{**self.data, **patch})

    def test_revoked_code_rejected(self):
        self.purchase.is_revoked = True
        self.purchase.save()
        with self.assertRaises(LicenseError):
            activate_license(**self.data)

    def test_disabled_platform_rejected(self):
        self.platform.is_active = False
        self.platform.save()
        with self.assertRaises(LicenseError):
            activate_license(**self.data)

    def test_issued_support_never_calls_envato(self):
        verifier = Mock()
        refresh_support_window(self.purchase, verifier=verifier)
        verifier.verify.assert_not_called()

    def test_non_author_cannot_issue(self):
        with self.assertRaises(LicenseError):
            issue_purchase(
                product=self.product,
                platform=self.platform,
                customer_email="x@example.com",
                order_reference="x",
                actor=SimpleNamespace(is_superuser=False),
            )

    def test_platforms_api(self):
        response = self.client.post(
            "/api/v1/licences/platforms/", {}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            {"code": "direct", "name": "Direct store"},
            response.json()["data"]["platforms"],
        )

    def test_existing_envato_activation_keeps_default_platform(self):
        self.product.envato_item_id = 123
        self.product.save()
        verifier = Mock()
        verifier.verify.return_value = VerifiedSale(
            item_id=123,
            buyer_username="legacy",
            license_type="Regular",
            purchased_at=timezone.now(),
            supported_until=None,
        )
        data = {**self.data, "purchase_code": str(uuid.uuid4()), "verifier": verifier}
        data.pop("platform_code")
        activation, _, _ = activate_license(**data)
        self.assertEqual(activation.purchase.verification_source, "envato")
        verifier.verify.assert_called_once()

    def test_issue_page_is_private(self):
        self.assertEqual(
            self.client.get("/admin/licensing/licensepurchase/issue/").status_code, 302
        )

    def sign_in_owner(self):
        user = get_user_model().objects.create_superuser(
            username="owner", email="owner@example.com", password=None
        )
        self.client.force_login(user)

    def test_issue_form_uses_author_console_design(self):
        self.sign_in_owner()
        response = self.client.get("/admin/licensing/licensepurchase/issue/")
        self.assertContains(response, "Licence Console")
        self.assertContains(response, "issue-layout")
        self.assertContains(response, 'type="datetime-local"')
        self.assertIn("no-store", response["Cache-Control"])

    def test_issue_form_has_inline_validation_without_creating_purchase(self):
        self.sign_in_owner()
        before = LicensePurchase.objects.count()
        response = self.client.post(
            "/admin/licensing/licensepurchase/issue/", {"customer_email": "invalid"}
        )
        self.assertContains(response, 'role="alert"')
        self.assertEqual(LicensePurchase.objects.count(), before)

    def test_issue_success_has_readonly_code_and_purchase_summary(self):
        self.sign_in_owner()
        response = self.client.post(
            "/admin/licensing/licensepurchase/issue/",
            {
                "product": self.product.pk,
                "platform": self.platform.pk,
                "customer_email": "new@example.com",
                "order_reference": "order-2",
                "domain_limit": "1",
            },
        )
        self.assertContains(response, "Successfully issued")
        self.assertContains(response, "readonly")
        self.assertContains(response, "new@example.com")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        LICENCE_EMAIL_ENABLED=True,
    )
    def test_email_contains_saved_code_and_is_not_sent_twice(self):
        from django.core import mail

        delivery = self.purchase.email_delivery
        self.assertTrue(deliver_licence(delivery.pk))
        self.assertTrue(deliver_licence(delivery.pk))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.code, mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["buyer@example.com"])
        self.assertIn("Thank you", mail.outbox[0].alternatives[0].content)

    @override_settings(LICENCE_EMAIL_ENABLED=False)
    def test_email_failure_preserves_purchase_and_code(self):
        self.assertFalse(deliver_licence(self.purchase.email_delivery.pk))
        self.purchase.refresh_from_db()
        self.assertEqual(self.purchase.email_delivery.status, "failed")
        from apps.licensing.crypto import decrypt_purchase_code

        self.assertEqual(
            decrypt_purchase_code(self.purchase.encrypted_purchase_code), self.code
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        LICENCE_EMAIL_ENABLED=True,
    )
    def test_issuance_sends_after_commit(self):
        from django.core import mail

        with self.captureOnCommitCallbacks(execute=True):
            purchase, code = issue_purchase(
                product=self.product,
                platform=self.platform,
                customer_email="mail@example.com",
                order_reference="mail-order",
                actor=SimpleNamespace(is_superuser=True, pk=1),
            )
        self.assertEqual(mail.outbox[-1].to, ["mail@example.com"])
        self.assertIn(code, mail.outbox[-1].body)
        self.assertEqual(purchase.email_delivery.status, "sent")

    def test_database_page_is_owner_only(self):
        self.assertEqual(self.client.get("/licensing/database/").status_code, 302)
        self.sign_in_owner()
        self.assertContains(
            self.client.get("/licensing/database/"), "Import into a clean setup"
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        LICENCE_EMAIL_ENABLED=True,
    )
    def test_failed_smtp_can_be_retried_without_reissuing_code(self):
        from smtplib import SMTPException
        from unittest.mock import patch

        delivery = self.purchase.email_delivery
        with patch(
            "apps.licensing.licence_mail.EmailMultiAlternatives.send",
            side_effect=SMTPException("provider failure"),
        ):
            self.assertFalse(deliver_licence(delivery.pk))
        self.assertTrue(deliver_licence(delivery.pk))
        delivery.refresh_from_db()
        self.assertEqual(delivery.attempts, 2)
        self.assertEqual(LicensePurchase.objects.count(), 1)

    def test_owner_export_is_private_attachment(self):
        self.sign_in_owner()
        response = self.client.post("/licensing/database/", {"action": "export"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Content-Type"], "application/gzip")

    def test_restore_requires_explicit_confirmation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.licensing.backups import export_backup

        self.sign_in_owner()
        response = self.client.post(
            "/licensing/database/",
            {
                "action": "restore",
                "backup": SimpleUploadedFile("backup.json.gz", export_backup()),
            },
        )
        self.assertContains(response, "Type RESTORE")
        self.assertTrue(LicensePurchase.objects.filter(pk=self.purchase.pk).exists())
