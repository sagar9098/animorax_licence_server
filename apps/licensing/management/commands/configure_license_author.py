"""One-time, non-rotating author-key initialization. Never prints private material."""

import hashlib
import secrets

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from dotenv import dotenv_values, set_key

from apps.licensing.models import LicensePurchase
from apps.licensing.portal_forms import ClientConfigForm


class Command(BaseCommand):
    help = "Initialize author keys in the private backend .env and distribute only the public key. Existing keys are never rotated."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--server-url",
            help="Author API URL ending in /api/v1/licences. Local HTTP requires DEBUG.",
        )

    def handle(self, *args, **options):
        path = settings.BASE_DIR / ".env"
        values = dotenv_values(path) if path.exists() else {}
        public_path = settings.BASE_DIR / "apps/licensing/author-public.pem"
        configured = values.get("LICENSE_ED25519_PRIVATE_KEY") or ""
        if configured:
            try:
                private = serialization.load_pem_private_key(
                    configured.replace("\\n", "\n").encode(), password=None
                )
                if not isinstance(private, Ed25519PrivateKey):
                    raise ValueError
            except (ValueError, TypeError) as error:
                raise CommandError(
                    "Existing author private key is invalid; restore it rather than generating a replacement."
                ) from error
        else:
            if values.get("LICENSE_ED25519_PUBLIC_KEY") or public_path.exists():
                raise CommandError(
                    "A public key already exists. Restore its matching author private key; this command will not rotate it."
                )
            private = Ed25519PrivateKey.generate()
        public = (
            private.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )
        if (
            values.get("LICENSE_ED25519_PUBLIC_KEY")
            and values["LICENSE_ED25519_PUBLIC_KEY"].replace("\\n", "\n").strip()
            != public.strip()
        ):
            raise CommandError(
                "Configured public/private keys do not match. No keys were changed."
            )
        form = ClientConfigForm(
            {"server_url": options["server_url"] or values.get("LICENSE_SERVER_URL")}
        )
        if options["server_url"] and not form.is_valid():
            raise CommandError(
                "Provide a valid HTTPS licence API base, or local HTTP in development."
            )
        existing_purchases = LicensePurchase.objects.exists()
        if existing_purchases and not values.get("LICENSE_PURCHASE_ENCRYPTION_KEY"):
            raise CommandError(
                "Existing purchases require their original encryption key; restore that key before setup."
            )
        private_pem = private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        updates = {
            "LICENSE_SERVER_ROLE": "author",
            "LICENSE_PRODUCT_CODE": values.get("LICENSE_PRODUCT_CODE") or "animorax",
            "LICENSE_ISSUER": values.get("LICENSE_ISSUER") or "animorax-author",
            "LICENSE_VERIFIER_MODE": "envato",
            "LICENSE_ED25519_PRIVATE_KEY": private_pem.strip().replace("\n", "\\n"),
            "LICENSE_ED25519_PUBLIC_KEY": public.strip().replace("\n", "\\n"),
            "LICENSE_PURCHASE_ENCRYPTION_KEY": values.get(
                "LICENSE_PURCHASE_ENCRYPTION_KEY"
            )
            or Fernet.generate_key().decode(),
            "LICENSE_PURCHASE_HASH_KEY": values.get("LICENSE_PURCHASE_HASH_KEY")
            or (
                settings.SECRET_KEY if existing_purchases else secrets.token_urlsafe(48)
            ),
        }
        if options["server_url"]:
            updates["LICENSE_SERVER_URL"] = form.cleaned_data["server_url"]
        if not values.get("DJANGO_SECRET_KEY"):
            updates["DJANGO_SECRET_KEY"] = settings.SECRET_KEY
        for key, value in updates.items():
            set_key(str(path), key, value, quote_mode="always")
        public_path.write_text(public, encoding="utf-8")
        for example in (
            settings.BASE_DIR / ".env.example",
            settings.BASE_DIR / "client.env.example",
        ):
            if example.exists():
                set_key(
                    str(example),
                    "LICENSE_ED25519_PUBLIC_KEY",
                    updates["LICENSE_ED25519_PUBLIC_KEY"],
                    quote_mode="always",
                )
                set_key(
                    str(example),
                    "LICENSE_ISSUER",
                    updates["LICENSE_ISSUER"],
                    quote_mode="always",
                )
                set_key(
                    str(example),
                    "LICENSE_PRODUCT_CODE",
                    updates["LICENSE_PRODUCT_CODE"],
                    quote_mode="always",
                )
        fingerprint = hashlib.sha256(
            private.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        ).hexdigest()
        self.stdout.write(
            self.style.SUCCESS(
                "Author keys configured in private backend .env. Public key added to buyer templates."
            )
        )
        self.stdout.write("Public key SHA-256: " + fingerprint)
        self.stdout.write(
            "Restart the author service to load configuration. Set the real Envato author token and item ID when available."
        )
