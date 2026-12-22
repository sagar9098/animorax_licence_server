# Multiple selling platforms and issued licences — 22 December 2026

## Author workflow
1. Deploy license-server code and run `python manage.py migrate` (licensing migration 0004).
2. In Author console, open **Selling platforms**. Create a platform code and display name (for example direct-store / Direct store). CodeCanyon/Envato remains the built-in external verification option.
3. Open **Issue licence code**. Select product, platform, buyer email, confirmed sale reference and optional support expiry. Only an active superuser on an author server may issue a code.
4. Securely copy the generated code to the buyer. Codes use the existing protected storage and existing signed activation flow; never place signing keys in buyer packages.
5. Buyer selects the same platform in website Admin > Licence, enters the code and matching email, then activates their domain.

Other-platform codes are issued after the author confirms the sale. Creating a platform does NOT integrate its checkout or payment-verification API. There is no arbitrary outbound URL configuration. Existing domain limits, staging rules, revocation, token signing/validation, transfer and licence enforcement remain in place. Envato purchase codes still use the existing verifier; omitted platform defaults to envato. Non-Envato support windows are managed on the purchase, not sent to Envato.

Endpoints: author POST /api/v1/licences/platforms/ returns active platform names/codes only. Buyer backend GET /api/v1/admin/licence/platforms/ securely forwards that request. Activation accepts optional platform_code. Unknown platform/code combinations fail closed.

New files:
- license-server/apps/licensing/migrations/0004_sellingplatform_licensepurchase_order_reference_and_more.py
- license-server/apps/licensing/templates/admin/licensing/purchase_list.html
- license-server/apps/licensing/templates/admin/licensing/issue_purchase.html
- license-server/tests/__init__.py
- license-server/tests/test_selling_platforms.py
- license-server/docs/multiple-selling-platforms-2026-12-22.md
- docs/created-files-2026-12-22-selling-platforms.md

Validation: 9 tests on a temporary in-memory SQLite database, including legacy Envato activation, valid issued activation, domain limit, wrong platform/email/code, revoked purchase, inactive platform, private issuance route and non-author issuance. Test database destroyed. Django system and migration consistency checks passed; frontend TypeScript and scoped ESLint passed. Production database not migrated, real codes not issued, live provider and full browser flows not exercised. Deploy license-server migration first, then buyer backend and frontend together.
