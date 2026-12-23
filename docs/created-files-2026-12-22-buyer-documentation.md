# Buyer documentation refresh — 22 December 2026

New files, relative to `license-server/`:

- `apps/licensing/templates/licensing/documentation/mobile-setup.html`
- `apps/licensing/templates/licensing/documentation/android-publishing.html`
- `apps/licensing/templates/licensing/documentation/ios-publishing.html`
- `apps/licensing/templates/licensing/documentation/firebase-mobile.html`
- `apps/licensing/templates/licensing/documentation/release-checklist.html`
- `apps/licensing/static/licensing/documentation/assets/firebase.customer.android.example.json`
- `apps/licensing/static/licensing/documentation/assets/firebase.customer.ios.example.json`
- `apps/licensing/static/licensing/documentation/assets/firebase.seller.android.example.json`
- `apps/licensing/static/licensing/documentation/assets/firebase.seller.ios.example.json`
- `apps/licensing/static/licensing/documentation/assets/documentation-verification.json`
- `apps/licensing/static/licensing/documentation/assets/screenshots/mobile-setup-guide.png`
- `apps/licensing/static/licensing/documentation/assets/screenshots/firebase-mobile-guide.png`
- `apps/licensing/static/licensing/documentation/assets/screenshots/seller-overview-demo-current.png`
- `apps/licensing/static/licensing/documentation/assets/screenshots/seller-campaigns-demo-current.png`

New workspace tools, relative to the AnimoraX workspace:

- `packaging/sync_buyer_docs.py`: exports canonical guides/assets to `Premium-Ecommerce/documentation/`; does not build a distribution ZIP.
- `packaging/check_buyer_doc_routes.py`: renders whitelisted guides without a database or private environment.
- `packaging/verify_buyer_docs.mjs`: local link, image and responsive browser checks; optional anonymous public screenshot.

The five new guides also have exported `.html` copies under `Premium-Ecommerce/documentation/`; example configs and screenshots are mirrored in its `assets/` folder. Existing buyer pages, source READMEs and mobile setup documentation were updated. Historical QA records and existing sale archives were not rewritten.

No application behavior, API contract, credentials, signing keys, production database or store listing was changed. Screenshot captions distinguish archived examples, local synthetic component captures and manual-reference captures. Authenticated production admin data was not published.
