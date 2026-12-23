# Optional release downloads - 23 December 2026

New files:
- `apps/licensing/migrations/0010_optional_release_download.py`
- Companion backend: `apps/installation/migrations/0003_update_download_availability.py`
- `docs/created-files-2026-12-23-optional-download.md`

Download URL and SHA-256 may be blank when publishing a notification-only release. Supplied URLs still require HTTPS and supplied hashes retain format validation. The check API returns version/notes with a null download URL; it does not create a signed download link. Existing links cannot resolve to an empty download target. Buyer status persists download availability; the frontend hides direct download for notification-only releases and instructs the buyer to use their purchase marketplace. Existing support requirements are unchanged.

105 licence-server tests and six focused buyer tests passed. Licence-server migration 0010 applied only to the guarded local database. Deploy licence-server migration 0010, backend migration 0003 and the companion frontend together. No production migrations or push performed. Existing distribution ZIPs are not rebuilt by this change.
