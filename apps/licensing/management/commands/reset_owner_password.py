"""Explicit owner recovery through private deployment environment variables."""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Reset an existing owner using DJANGO_SUPERUSER_USERNAME and DJANGO_SUPERUSER_PASSWORD."

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        if not username or not password:
            raise CommandError("Set the owner username and new password in private DJANGO_SUPERUSER_* deployment variables.")
        User = get_user_model()
        with transaction.atomic():
            owners = list(User.objects.select_for_update().filter(
                username__iexact=username, is_superuser=True, is_staff=True, is_active=True,
            )[:2])
            if len(owners) != 1:
                raise CommandError("No unique active owner matches that username. No account was changed.")
            owner = owners[0]
            try:
                validate_password(password, user=owner)
            except ValidationError:
                raise CommandError("Choose a stronger password that passes Django password validation.") from None
            owner.set_password(password)
            owner.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS("Owner password reset. Credentials were not logged."))
