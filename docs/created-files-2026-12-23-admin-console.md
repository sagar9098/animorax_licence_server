# Licence Console UI - 23 December 2026

New files:

- `apps/licensing/admin_site.py`
- `apps/licensing/static/licensing/admin-console.css`
- `apps/licensing/static/licensing/admin-console.js`
- `apps/licensing/templates/admin/base_site.html`
- `apps/licensing/templates/admin/licensing/dashboard.html`
- `apps/licensing/templates/admin/licensing/icon.html`
- `apps/licensing/templates/admin/licensing/login.html`
- `apps/licensing/templates/admin/licensing/sidebar.html`
- `apps/licensing/templates/admin/submit_line.html`
- `apps/licensing/templates/licensing/_owner_navigation.html`
- `apps/licensing/templates/licensing/workspace_base.html`
- `tests/test_admin_console.py`
- `tools/check_admin_console.mjs`
- `docs/created-files-2026-12-23-admin-console.md`

The admin entry point remains `/admin/`. Custom branding, navigation, responsive forms and light/dark presentation retain native admin field names, permissions, validation and confirmation flows. Backup and mail-status pages share the console navigation. No schema migration is introduced by this UI change.

Validation: 88 isolated Django tests passed, including backup/restore, Gumroad, expiry, reminders and admin access checks. Rendered synthetic fixtures passed 102 browser checks: 17 pages at 390/768/1440 pixels in light/dark modes, without page overflow or JavaScript exceptions. Ruff and Django system checks passed. Fixtures contain synthetic records only. These checks do not establish production deployment or real email/provider delivery.

Deployment requires the updated service and `python manage.py collectstatic --noinput` for the new assets. Existing pending migrations and scheduler configuration remain separate deployment requirements.

Follow-up action-bar audit: expanded synthetic coverage to 27 screens, including product/platform add and edit, purchases, releases, activations, user/group forms, password change, history and delete confirmation. All 162 viewport/theme combinations passed. Save/More options use consistent heights and right alignment; Delete stays separate on the left. Mobile flex-direction and overflow clipping from native responsive admin CSS were overridden. Open dropdowns are checked for viewport bounds and visible hit targets. The accompanying isolated Django suite passed 99 tests. No production changes or destructive browser actions were performed.
