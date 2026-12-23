"""Buyer mail uses the existing encrypted purchase record; no code in logs."""

from smtplib import SMTPException

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .crypto import decrypt_purchase_code
from .exceptions import LicenseError
from .models import LicenceEmailDelivery


def deliver_licence(delivery_id):
    # Locking prevents duplicate concurrent sends. Provider timeouts stay bounded.
    with transaction.atomic():
        delivery = (
            LicenceEmailDelivery.objects.select_for_update()
            .select_related("purchase__product", "purchase__platform")
            .get(pk=delivery_id)
        )
        if delivery.status == "sent":
            return True
        purchase = delivery.purchase
        delivery.attempts += 1
        try:
            if not settings.LICENCE_EMAIL_ENABLED or purchase.is_revoked or (
                purchase.effective_expiry and purchase.effective_expiry <= timezone.now()
            ):
                raise ValueError("Delivery is not enabled or the purchase is revoked.")
            context = {
                "purchase": purchase,
                "code": decrypt_purchase_code(purchase.encrypted_purchase_code),
            }
            message = EmailMultiAlternatives(
                f"Your {purchase.product.name} licence is ready",
                render_to_string("licensing/emails/licence.txt", context),
                settings.DEFAULT_FROM_EMAIL,
                [purchase.customer_email],
            )
            message.attach_alternative(
                render_to_string("licensing/emails/licence.html", context), "text/html"
            )
            if message.send(fail_silently=False) != 1:
                raise ValueError("No email accepted.")
        except (SMTPException, OSError, ValueError, LicenseError):
            # Sending failure must never discard an issued licence or expose SMTP secrets.
            delivery.status = "failed"
            delivery.save(update_fields=["status", "attempts", "updated_at"])
            return False
        delivery.status = "sent"
        delivery.sent_at = timezone.now()
        delivery.save(update_fields=["status", "attempts", "sent_at", "updated_at"])
        return True
