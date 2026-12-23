from datetime import UTC, datetime, timedelta
from smtplib import SMTPAuthenticationError
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings

from apps.licensing.expiry_reminders import (
    deliver_reminder,
    process_expiry_reminders,
    reminder_schedule,
)
from apps.licensing.models import LicenceExpiryReminder

from .test_selling_platforms import IssuedLicenceTests

NOW = datetime(2027, 1, 1, 8, tzinfo=UTC)
EXPIRY = datetime(2027, 1, 31, 18, tzinfo=UTC)


@override_settings(
    LICENCE_EMAIL_ENABLED=True,
    LICENCE_EXPIRY_REMINDERS_ENABLED=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    TIME_ZONE="UTC",
)
class ExpiryReminderTests(TestCase):
    def setUp(self):
        IssuedLicenceTests.setUp(self)
        self.purchase.expires_at = EXPIRY
        self.purchase.save()

    def row(self):
        return LicenceExpiryReminder.objects.create(
            purchase=self.purchase,
            expires_at=EXPIRY,
            expiry_on=EXPIRY.date(),
            scheduled_for=NOW.date(),
        )

    def test_requested_dates(self):
        self.assertEqual(
            [date.day for date in reminder_schedule(EXPIRY)],
            [1, 6, 11, 16, 21, 26, 30, 31],
        )

    def test_repeated_jobs_send_once_then_next_stage(self):
        self.assertEqual(process_expiry_reminders(now=NOW)["sent"], 1)
        self.assertEqual(
            process_expiry_reminders(now=NOW + timedelta(hours=2))["sent"], 0
        )
        self.assertEqual(
            process_expiry_reminders(now=NOW + timedelta(days=1))["sent"], 0
        )
        self.assertEqual(
            process_expiry_reminders(now=NOW + timedelta(days=5))["sent"], 1
        )
        self.assertEqual(len(mail.outbox), 2)
        self.assertNotIn(self.code, mail.outbox[0].body)
        self.assertTrue(mail.outbox[0].alternatives)

    def test_all_eight_notices_and_no_after_expiry_spam(self):
        for date in reminder_schedule(EXPIRY):
            result = process_expiry_reminders(
                now=datetime.combine(date, NOW.time(), tzinfo=UTC)
            )
            self.assertEqual(result["sent"], 1, date)
        self.assertEqual(len(mail.outbox), 8)
        self.assertEqual(
            process_expiry_reminders(now=EXPIRY + timedelta(days=1))["sent"], 0
        )

    def test_expiry_day_after_cutoff_says_expired(self):
        process_expiry_reminders(now=EXPIRY + timedelta(hours=1))
        self.assertIn("licence expired", mail.outbox[0].subject)

    def test_first_late_run_does_not_send_a_backlog_burst(self):
        process_expiry_reminders(now=NOW + timedelta(days=20))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(LicenceExpiryReminder.objects.get().scheduled_for.day, 21)

    def test_disabled_and_dry_run_never_send_or_create_delivery_rows(self):
        with override_settings(LICENCE_EXPIRY_REMINDERS_ENABLED=False):
            self.assertTrue(process_expiry_reminders(now=NOW)["disabled"])
        self.assertEqual(process_expiry_reminders(now=NOW, dry_run=True)["due"], 1)
        self.assertEqual(LicenceExpiryReminder.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_renewed_date_cancels_old_pending_notice(self):
        row = self.row()
        self.purchase.expires_at = EXPIRY + timedelta(days=60)
        self.purchase.save()
        self.assertEqual(deliver_reminder(row.pk, now=NOW), "cancelled")
        self.assertEqual(len(mail.outbox), 0)

    def test_confirmed_rejection_retries_at_most_three_times_and_not_immediately(self):
        row = self.row()
        with patch(
            "apps.licensing.expiry_reminders.EmailMultiAlternatives.send",
            side_effect=SMTPAuthenticationError(535, b"rejected"),
        ) as send:
            for hour in (0, 1, 2, 3):
                deliver_reminder(row.pk, now=NOW + timedelta(hours=hour))
            self.assertEqual(send.call_count, 3)
        row.refresh_from_db()
        self.assertEqual(row.status, "failed")
        self.assertEqual(row.attempts, 3)

    def test_uncertain_delivery_is_not_retried_automatically(self):
        row = self.row()
        with patch(
            "apps.licensing.expiry_reminders.EmailMultiAlternatives.send",
            side_effect=TimeoutError,
        ) as send:
            self.assertEqual(deliver_reminder(row.pk, now=NOW), "uncertain")
            self.assertEqual(
                deliver_reminder(row.pk, now=NOW + timedelta(hours=2)), "skipped"
            )
            self.assertEqual(send.call_count, 1)

    def test_interrupted_inflight_delivery_is_not_sent_again(self):
        row = self.row()
        row.status = "sending"
        row.save()
        with patch(
            "apps.licensing.expiry_reminders.EmailMultiAlternatives.send"
        ) as send:
            self.assertEqual(deliver_reminder(row.pk, now=NOW), "skipped")
        send.assert_not_called()

    def test_no_notices_for_revoked_or_lifetime_or_support_only_records(self):
        self.purchase.is_revoked = True
        self.purchase.save()
        self.assertEqual(process_expiry_reminders(now=NOW)["sent"], 0)
        self.purchase.is_revoked = False
        self.purchase.expires_at = None
        self.purchase.supported_until = EXPIRY
        self.purchase.save()
        self.assertEqual(process_expiry_reminders(now=NOW)["sent"], 0)

    def test_provider_date_is_used_when_earlier_than_author_date(self):
        self.purchase.expires_at = EXPIRY + timedelta(days=15)
        self.purchase.provider_expires_at = EXPIRY
        self.purchase.save()
        self.assertEqual(process_expiry_reminders(now=NOW)["sent"], 1)
        self.assertEqual(LicenceExpiryReminder.objects.get().expiry_on, EXPIRY.date())

    def test_same_expiry_day_time_edit_does_not_resend(self):
        process_expiry_reminders(now=NOW)
        self.purchase.expires_at = EXPIRY + timedelta(hours=1)
        self.purchase.save()
        self.assertEqual(
            process_expiry_reminders(now=NOW + timedelta(hours=2))["sent"], 0
        )
        self.assertEqual(len(mail.outbox), 1)
