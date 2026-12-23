# New Gumroad files — 23 December 2026

Paths relative to `license-server/`:

- `apps/licensing/purchase_codes.py`: platform-specific code formats.
- `apps/licensing/migrations/0006_gumroad_verification.py`: optional unique
  Gumroad product mapping and native purchase source; additive schema only.
- `tests/test_gumroad.py`: provider, activation and buyer verification tests.
- `docs/gumroad-2026-12-23.md`: configuration, behavior and deployment guide.
- `docs/created-files-2026-12-23-gumroad.md`: this file.

Workspace backend file:

- `backend/apps/installation/tests/test_activation_input.py`: platform-aware
  activation-input regression tests.

No Flutter files, existing signing/encryption keys or production records changed.

Expiry follow-up files: `apps/licensing/migrations/0007_licence_expiry.py`, `tests/test_expiry.py`, `docs/licence-expiry-2026-12-23.md`.

Expiry-reminder files are listed in `docs/expiry-reminders-2026-12-23.md`.
