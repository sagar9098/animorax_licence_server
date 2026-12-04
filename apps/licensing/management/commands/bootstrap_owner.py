"""Create the first owner from private deployment variables without a shell."""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction


class Command(BaseCommand):
    help = "Create the first owner from DJANGO_SUPERUSER_*; existing accounts stay unchanged."
    requires_migrations_checks = True

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        username = username or email
        if not username and not password:
            self.stdout.write("Owner bootstrap not configured; skipped.")
            return
        if not username:
            raise CommandError("Set DJANGO_SUPERUSER_USERNAME to your owner email.")
        User = get_user_model()
        if User.objects.filter(is_superuser=True).exists():
            self.stdout.write("An owner already exists; no account or password changed.")
            return
        if User.objects.filter(username__iexact=username).exists():
            raise CommandError(
                "The requested username belongs to an existing account. "
                "Bootstrap does not elevate or reset existing accounts."
            )
        if not password:
            raise CommandError("Set DJANGO_SUPERUSER_PASSWORD to create the first owner.")
        email = email or username
        user = User(username=username, email=email, is_active=True, is_staff=True, is_superuser=True)
        try:
            validate_email(username)
            user.full_clean(exclude=("password",), validate_unique=False)
        except ValidationError:
            raise CommandError("Use a valid email as the owner username and email.") from None
        try:
            validate_password(password, user=user)
        except ValidationError:
            raise CommandError(
                "Choose a stronger owner password that passes Django's password validators."
            ) from None
        try:
            with transaction.atomic():
                # Another deployment might have completed bootstrap in the meantime.
                if User.objects.filter(is_superuser=True).exists():
                    self.stdout.write("An owner already exists; no account or password changed.")
                    return
                User.objects.create_superuser(username=username, email=email, password=password)
        except IntegrityError:
            if User.objects.filter(is_superuser=True).exists():
                self.stdout.write("An owner already exists; no account or password changed.")
                return
            raise CommandError(
                "Owner creation conflicted with an existing account; nothing was overwritten."
            ) from None
        self.stdout.write(self.style.SUCCESS("Owner created. Credentials were not logged."))
