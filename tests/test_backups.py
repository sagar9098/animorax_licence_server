import gzip
import hashlib
import json

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.licensing.backups import (
    _models,
    export_backup,
    inspect_backup,
    restore_backup,
)
from apps.licensing.crypto import decrypt_purchase_code
from apps.licensing.models import (
    LicenceEmailDelivery,
    LicenseActivation,
    LicenseProduct,
    LicensePurchase,
    LicenseRelease,
    SellingPlatform,
)
from apps.licensing.services import activate_license, issue_purchase


class BackupTests(TransactionTestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.config = override_settings(
            LICENCE_EMAIL_ENABLED=False,
            LICENSE_SERVER_ROLE="author",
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
        )
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.owner = get_user_model().objects.create_superuser(
            username="original", email="owner@example.com", password=None
        )
        self.owner.groups.add(Group.objects.create(name="Original owners"))
        product = LicenseProduct.objects.create(
            code="backup", name="Backup product", current_version="1"
        )
        platform = SellingPlatform.objects.create(code="store", name="Store")
        LicenseRelease.objects.create(
            product=product,
            version="1",
            download_url="https://example.com/release.zip",
            sha256="0" * 64,
            requires_active_support=False,
            published_at=timezone.now(),
        )
        self.purchase, self.code = issue_purchase(
            product=product,
            platform=platform,
            customer_email="buyer@example.com",
            order_reference="order",
            domain_limit=3,
            actor=self.owner,
        )
        import uuid

        self.activation, self.token, _ = activate_license(
            product_code="backup",
            purchase_code=self.code,
            customer_email="buyer@example.com",
            domain="example.com",
            installation_id=uuid.uuid4(),
            app_version="1",
            environment="production",
            platform_code="store",
        )

    def clear_destination(self):
        # Test database only. Simulates moving to a separate, freshly migrated DB.
        models = _models()
        tables = {m._meta.db_table for m in models}
        tables.update(
            f.remote_field.through._meta.db_table
            for m in models
            for f in m._meta.local_many_to_many
            if f.remote_field.through._meta.auto_created
        )
        with connection.constraint_checks_disabled(), connection.cursor() as cursor:
            for table in tables:
                cursor.execute(f"DELETE FROM {connection.ops.quote_name(table)}")

    def test_full_round_trip_preserves_users_activations_mail_and_encrypted_codes(self):
        raw = export_backup()
        payload = inspect_backup(raw)
        self.assertNotIn(self.code, gzip.decompress(raw).decode())
        self.assertIn("auth.user", payload["models"])
        self.clear_destination()
        restore_backup(raw)
        self.assertTrue(get_user_model().objects.filter(username="original").exists())
        restored_owner = get_user_model().objects.get(username="original")
        self.assertEqual(restored_owner.password, self.owner.password)
        self.assertTrue(restored_owner.groups.filter(name="Original owners").exists())
        self.assertTrue(LicenseRelease.objects.filter(version="1").exists())
        purchase = LicensePurchase.objects.get(pk=self.purchase.pk)
        self.assertEqual(purchase.domain_limit, 3)
        self.assertEqual(
            decrypt_purchase_code(purchase.encrypted_purchase_code), self.code
        )
        activation = LicenseActivation.objects.get(pk=self.activation.pk)
        self.assertEqual(activation.token_id, self.activation.token_id)
        self.assertTrue(LicenceEmailDelivery.objects.filter(purchase=purchase).exists())
        from apps.licensing.services import validate_license

        renewed, _ = validate_license(
            token=self.token,
            domain="example.com",
            installation_id=activation.installation_id,
            app_version="1",
        )
        self.assertEqual(renewed.pk, activation.pk)

    def test_existing_licence_database_is_not_overwritten(self):
        with self.assertRaisesMessage(ValueError, "clean destination"):
            restore_backup(export_backup())
        self.assertTrue(LicensePurchase.objects.filter(pk=self.purchase.pk).exists())

    def test_changed_keys_are_rejected_before_restore(self):
        raw = export_backup()
        with (
            override_settings(
                LICENSE_PURCHASE_ENCRYPTION_KEY=Fernet.generate_key().decode()
            ),
            self.assertRaisesMessage(ValueError, "Author keys differ"),
        ):
            inspect_backup(raw)

    def test_corrupt_and_wrong_schema_backups_are_rejected(self):
        with self.assertRaises(ValueError):
            inspect_backup(b"not gzip")
        envelope = json.loads(gzip.decompress(export_backup()))
        envelope["payload"]["models"] = []
        envelope["sha256"] = hashlib.sha256(
            json.dumps(
                envelope["payload"], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        with self.assertRaisesMessage(ValueError, "Model/schema mismatch"):
            inspect_backup(gzip.compress(json.dumps(envelope).encode()))

    def test_failed_foreign_key_import_rolls_back_destination(self):
        import uuid

        envelope = json.loads(gzip.decompress(export_backup()))
        row = next(
            r
            for r in envelope["payload"]["records"]
            if r["model"] == "licensing.licensepurchase"
        )
        row["fields"]["product"] = str(uuid.uuid4())
        envelope["sha256"] = hashlib.sha256(
            json.dumps(
                envelope["payload"], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        raw = gzip.compress(json.dumps(envelope).encode())
        self.clear_destination()
        bootstrap = get_user_model().objects.create_superuser(
            username="bootstrap", email="bootstrap@example.com", password=None
        )
        with self.assertRaises(IntegrityError):
            restore_backup(raw)
        self.assertTrue(
            get_user_model()
            .objects.filter(pk=bootstrap.pk, username="bootstrap")
            .exists()
        )
        self.assertFalse(LicensePurchase.objects.exists())
