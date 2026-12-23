# Release platform targeting - 23 December 2026

New files:
- `apps/licensing/migrations/0011_release_platform_audience.py`
- `docs/created-files-2026-12-23-release-audience.md`

Publish/Edit release now offers native checkboxes under **Show update to buyers from**. CodeCanyon/Envato is always listed; other platforms come from Selling platforms. The same release version can be approved for Codester first, then enabled for CodeCanyon later by editing its audience. An empty audience notifies no buyers. Future publication dates remain hidden until due. Version comparisons, active status and support eligibility still apply.

Audience checks use the saved purchase platform, never a buyer-supplied platform in the update-check request. Legacy Envato/owner demo purchases map to envato. The download redirect repeats audience checks, so deselecting a platform also invalidates outstanding download links for that platform.

Existing releases retain their previously universal audience via a migration backfill to existing platform codes plus Envato/Gumroad. Review old releases and deselect platforms awaiting approval. New platforms added later are not automatically opted into old releases. Buyers may keep a cached update notice until their next successful update refresh.

Apply migration 0011 and collect static files on deployment. Local migration was applied only to the guarded local licensing database. Full database backups include target_platforms automatically. No push or production deployment was performed; previously built ZIPs remain unchanged.
