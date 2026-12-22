# Database migration backups and buyer email - 22 December 2026

## Full database export/import

Author console > Database export / import (`/licensing/database/`). Export downloads a private `.json.gz` logical snapshot of **all installed Django model tables**, including owner accounts/password hashes, groups/permissions, sessions, platforms, products, purchases, encrypted purchase codes, activations/token IDs, releases, email statuses and audit events. The migrations table is represented by a compatibility manifest. The snapshot is compressed, not encrypted: store it encrypted/offline and never publish it.

Restore is supported into a **new, migrated, clean licence database**, not over the running source database. A bootstrap owner is permitted so you can sign in to import. No licence model records may exist in the destination. Import replaces the bootstrap database contents inside a transaction; validation failure rolls it back. MySQL destinations must use InnoDB. Restrict the destination to its owner while importing and do not activate/issue licences concurrently. Keep the original database until the new service is verified.

1. Download a backup from the old setup.
2. Securely preserve the original signing key pair, purchase encryption key, purchase hash key, licence issuer settings and runtime configuration. If LICENSE_PURCHASE_HASH_KEY was blank, retain the old DJANGO_SECRET_KEY used for purchase hashing. Do not regenerate author keys.
3. Deploy the same licence-server version on the new host; run migrations (including licensing.0005). Configure the original keys. Files/media, environment secrets, SMTP credentials and Redis are not database records and must be transferred/configured separately.
4. Sign in as bootstrap owner. Upload the backup and validate its checksum, schema/migrations and key fingerprints. Validation is read-only; select the same file again to import.
5. Type RESTORE and import. Sign in with the original account restored from backup. Verify existing licences on the new endpoint before changing DNS/client configuration. Existing activation IDs/token IDs and encrypted codes are retained.

The console limit is 50 MB expanded/compressed input. For larger databases use a DB-native snapshot and a planned maintenance migration. Upload only trusted backups; checksums detect corruption and do not authenticate an arbitrary file's author. Backup files expose sensitive database data to their recipient. No database passwords or private author keys are exported.

## Formatted buyer email

Issuing a licence commits its encrypted purchase record and delivery status before sending a text + HTML greeting email. It includes the actual saved code, product/platform, order reference, activation email and instructions. Failure leaves the purchase intact and marks mail Failed. The success page links to owner-only delivery status/retry. Sent means SMTP accepted the email; it does not guarantee inbox placement. There are no real sends in the test suite.

Configure LICENCE_EMAIL_ENABLED=true and EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL. Use EMAIL_USE_TLS=true with port 587, or EMAIL_USE_SSL=true and EMAIL_USE_TLS=false for port 465. Never enable both. Configure your provider's sender verification/DKIM/SPF. SMTP is disabled by default; issued licences still save and can be retried after configuration. Completed emails are not resent by retry. Importing a backup never automatically sends buyer emails.

## Deployment / validation

Migration licensing.0005_licenceemaildelivery and collectstatic are required. Preserve signing/hash/encryption settings. Tests ran against a fresh isolated MySQL test database: 24 passed, including full database round-trip, old-token validation after restore, refused overwrite, mismatched-key/schema rejection, foreign-key failure rollback, persisted encrypted code, email content/idempotent retry and post-commit delivery. Test DB destroyed; no production import/export or real buyer email performed. Earlier issue-page UI tests cover validation/result and six responsive fixtures. SMTP live delivery requires configured credentials.

New files:
- license-server/apps/licensing/backups.py
- license-server/apps/licensing/backup_views.py
- license-server/apps/licensing/licence_mail.py
- license-server/apps/licensing/migrations/0005_licenceemaildelivery.py
- license-server/apps/licensing/templates/licensing/database_backup.html
- license-server/apps/licensing/templates/licensing/mail_status.html
- license-server/apps/licensing/templates/licensing/emails/licence.txt
- license-server/apps/licensing/templates/licensing/emails/licence.html
- license-server/tests/test_backups.py
- license-server/docs/created-files-2026-12-22-backup-mail.md

Browser validation: backup and issue-page fixtures passed light/dark at 390/768/1440 (12 cases), with no horizontal page overflow. Screenshots reviewed; production SMTP and production restore were not exercised. Static collection dry-run and Django checks passed.
