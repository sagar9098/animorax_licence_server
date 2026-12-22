# Licence issuance UI — 22 December 2026

New file: license-server/apps/licensing/static/licensing/issue.css
New file: license-server/docs/created-files-2026-12-22-issue-ui.md

Replaced the issue-page Django admin chrome with the existing Licence Console shell, preserving its URL and admin owner access checks. Added responsive purchase form, setup guide, inline validation, support-expiry datetime picker and readonly generated-code summary. Generation still calls the existing issue_purchase service; no real codes were issued during QA. Generic configuration errors now remain inside the form. Private/no-store and noindex headers retained.

Verified 12 isolated tests (including author form, validation and generated-code result), Django checks and six browser layout cases at 390/768/1440 in light/dark. Reviewed desktop/mobile screenshots; APIs and records in QA were isolated fixtures. Production page not changed yet. Deployment requires collectstatic for the new stylesheet; no database migration needed.
