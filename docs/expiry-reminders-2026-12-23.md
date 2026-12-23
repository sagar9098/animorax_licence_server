# Automatic licence expiry reminders — 23 December 2026

## Schedule

Emails are due **30, 25, 20, 15, 10, 5, 1 and 0 calendar days before expiry**,
using the licence service timezone (currently UTC).

For a licence expiring on **31 January**, the dates are **1, 6, 11, 16, 21,
26, 30 and 31 January**. This is a rolling 30-day window, not the first day
of every calendar month. Support expiry does not trigger these messages.

The purchase's effective expiry is the earlier author/provider date. Lifetime,
revoked, inactive-product and disabled-platform purchases are skipped. After
the expiry calendar date no more automatic notices are sent. On the expiry day,
the message distinguishes a future cutoff from an already expired licence.

## Configure and deploy

1. Apply licence-service migration:
   `python manage.py migrate licensing 0008 --noinput`.
2. Configure your existing SMTP sender and set `LICENCE_EMAIL_ENABLED=true`.
3. Keep `LICENCE_EXPIRY_REMINDERS_ENABLED=true` to enable reminders. Set it false
   to turn them off without disabling the initial code email.
4. Optionally set `LICENCE_RENEWAL_URL=https://your-store.example/renew`.
   Only HTTPS URLs are accepted. When blank, mail asks the buyer to contact
   the seller; it does not invent a payment/renewal endpoint.
5. Configure an **hourly** cron/hosting scheduled job with the licence service's
   current source, database and environment:

```sh
python manage.py send_licence_expiry_reminders --limit 200
```

Use `ops/expiry-reminders.cron.example` as the Linux example. On hosting with
scheduled jobs, use the same command and `0 * * * *` schedule with the author
service's environment. Configure one scheduler; Gunicorn does not run jobs by
itself. This is the independent licence-server, not the marketplace's notification
worker. This change does not provision a production scheduler or SMTP account.

Preview safely without sending or creating delivery rows:

```sh
python manage.py send_licence_expiry_reminders --dry-run --limit 200
```

## Delivery behavior

- A database constraint and committed delivery claim protect against repeated
  hourly jobs and concurrent sends. Sent reminders are not sent again for the
  same purchase, expiry day and scheduled day.
- If a job was missed, only its most recent overdue notice is sent. It never
  sends a burst of all old stages. Repeated runs can process additional batches
  beyond `--limit`; already-sent rows do not consume the sending budget.
- A changed expiry date gets a new reminder cycle. A changed time on the same
  expiry day does not resend a completed stage. Old pending rows are cancelled
  when delivery detects that their expiry is no longer current.
- Explicit SMTP rejection gets at most three attempts, at least one hour apart.
  A timeout/disconnect or interrupted worker may have an unknown acceptance
  outcome. Such `uncertain`/`sending` records are not resent automatically:
  inspect the SMTP provider's logs before deciding any manual recovery. SMTP
  cannot guarantee exactly-once inbox delivery or that accepted mail reaches
  the inbox.
- Owner console → **Expiry reminders** shows the private, read-only delivery
  ledger. Job output includes counts, never licence keys or customer emails.
- Messages contain the product, expiry and renewal guidance; no licence key is
  included. Provider subscription dates reflect the latest stored verification;
  external Gumroad renewals become known through its existing online checks.

Existing records, reminders and delivery outcomes are part of the full database
backup. Keep the reminder migration/schema matched when exporting/importing.

## New files

- `apps/licensing/expiry_reminders.py`
- `apps/licensing/management/commands/send_licence_expiry_reminders.py`
- `apps/licensing/migrations/0008_licence_expiry_reminders.py`
- `apps/licensing/templates/licensing/emails/expiry_reminder.txt`
- `apps/licensing/templates/licensing/emails/expiry_reminder.html`
- `tests/test_expiry_reminders.py`
- `ops/expiry-reminders.cron.example`
- `docs/expiry-reminders-2026-12-23.md`
