"""Durable expiry reminders; no licence keys or customer addresses in job output."""

from datetime import datetime, time, timedelta
from smtplib import (
    SMTPAuthenticationError,
    SMTPDataError,
    SMTPException,
    SMTPRecipientsRefused,
    SMTPSenderRefused,
)

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from .models import LicenceExpiryReminder, LicensePurchase

OFFSETS = (30, 25, 20, 15, 10, 5, 1, 0)
MAX_ATTEMPTS = 3


def reminder_schedule(expiry):
    day = timezone.localdate(expiry)
    return tuple(day - timedelta(days=offset) for offset in OFFSETS)


def latest_due_date(expiry, now):
    today = timezone.localdate(now)
    if timezone.localdate(expiry) < today:
        return None
    # Catch up only the most recent missed notice, not a burst of old emails.
    return max((day for day in reminder_schedule(expiry) if day <= today), default=None)


def deliver_reminder(reminder_id, *, now=None):
    now = now or timezone.now()
    if (
        not settings.LICENCE_EMAIL_ENABLED
        or not settings.LICENCE_EXPIRY_REMINDERS_ENABLED
    ):
        return "disabled"
    with transaction.atomic(durable=True):
        row = LicenceExpiryReminder.objects.select_for_update().get(pk=reminder_id)
        if row.status not in {"pending", "failed"}:
            return "skipped"
        if row.attempts >= MAX_ATTEMPTS or (
            row.last_attempt_at and now - row.last_attempt_at < timedelta(hours=1)
        ):
            return "skipped"
        purchase = LicensePurchase.objects.select_for_update().get(pk=row.purchase_id)
        expiry = purchase.effective_expiry
        if (
            purchase.is_revoked
            or not purchase.product.is_active
            or (purchase.platform_id and not purchase.platform.is_active)
            or not expiry
            or timezone.localdate(expiry) != row.expiry_on
            or latest_due_date(expiry, now) != row.scheduled_for
        ):
            row.status = "cancelled"
            row.save(update_fields=("status", "updated_at"))
            return "cancelled"
        row.expires_at = expiry
        row.attempts += 1
        row.last_attempt_at = now
        # Commit the claim before SMTP. An interrupted worker cannot automatically
        # resend an email whose acceptance is unknown.
        row.status = "sending"
        row.save(
            update_fields=(
                "expires_at",
                "attempts",
                "last_attempt_at",
                "status",
                "updated_at",
            )
        )

    days_left = (timezone.localdate(expiry) - timezone.localdate(now)).days
    state = (
        "expired"
        if expiry <= now
        else "expires today"
        if days_left == 0
        else f"expires in {days_left} days"
    )
    context = {
        "purchase": purchase,
        "expiry": expiry,
        "days_left": days_left,
        "expired": expiry <= now,
        "expiry_state": state,
        "renewal_url": getattr(settings, "LICENCE_RENEWAL_URL", ""),
    }
    try:
        message = EmailMultiAlternatives(
            f"Your {purchase.product.name} licence {state}",
            render_to_string("licensing/emails/expiry_reminder.txt", context),
            settings.DEFAULT_FROM_EMAIL,
            [purchase.customer_email],
        )
        message.attach_alternative(
            render_to_string("licensing/emails/expiry_reminder.html", context),
            "text/html",
        )
        status = "sent" if message.send(fail_silently=False) == 1 else "failed"
    except (
        SMTPAuthenticationError,
        SMTPRecipientsRefused,
        SMTPSenderRefused,
        SMTPDataError,
    ):
        # Explicit SMTP rejection: retrying cannot duplicate an accepted message.
        status = "failed"
    except (SMTPException, OSError):
        # Includes timeout/disconnect after DATA: acceptance may have happened.
        # Do not retry automatically or print recipient/provider/private details.
        status = "uncertain"
    LicenceExpiryReminder.objects.filter(pk=row.pk, status="sending").update(
        status=status,
        sent_at=now if status == "sent" else None,
        updated_at=timezone.now(),
    )
    return status


def process_expiry_reminders(*, now=None, limit=200, dry_run=False):
    now = now or timezone.now()
    result = {
        key: 0 for key in ("due", "sent", "failed", "uncertain", "cancelled", "skipped")
    }
    if not dry_run and (
        not settings.LICENCE_EMAIL_ENABLED
        or not settings.LICENCE_EXPIRY_REMINDERS_ENABLED
    ):
        return {**result, "disabled": True}
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(timezone.localdate(now), time.min), tz)
    end = start + timedelta(days=31)
    purchases = (
        LicensePurchase.objects.select_related("product", "platform")
        .filter(
            Q(expires_at__gte=start, expires_at__lt=end)
            | Q(provider_expires_at__gte=start, provider_expires_at__lt=end),
            is_revoked=False,
            product__is_active=True,
        )
        .filter(Q(platform__isnull=True) | Q(platform__is_active=True))
        .order_by("pk")
    )
    attempted = 0
    for purchase in purchases.iterator(chunk_size=200):
        expiry = purchase.effective_expiry
        scheduled = latest_due_date(expiry, now) if expiry else None
        if scheduled is None:
            continue
        values = {
            "purchase": purchase,
            "expiry_on": timezone.localdate(expiry),
            "scheduled_for": scheduled,
        }
        if dry_run:
            existing = LicenceExpiryReminder.objects.filter(**values).first()
            retryable = existing is None or (
                existing.status in {"pending", "failed"}
                and existing.attempts < MAX_ATTEMPTS
                and (
                    not existing.last_attempt_at
                    or now - existing.last_attempt_at >= timedelta(hours=1)
                )
            )
            result["due"] += int(retryable)
            if result["due"] >= limit:
                break
            continue
        row, _ = LicenceExpiryReminder.objects.get_or_create(
            **values, defaults={"expires_at": expiry}
        )
        status = deliver_reminder(row.pk, now=now)
        result[status] = result.get(status, 0) + 1
        if status in {"sent", "failed", "uncertain"}:
            attempted += 1
            result["due"] += 1
        if attempted >= limit:
            break
    return result
