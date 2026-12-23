# Licence expiry — 23 December 2026

Licence expiry is separate from support expiry. Existing records stay unchanged
and have no author-set expiry until explicitly configured.

- **Products → Licence validity days:** optional default for new purchases,
  measured from the original purchase date. Blank means no author-set expiry.
  Changing this default does not retroactively change existing licences.
- **Issue licence → Licence expiry:** optional exact UTC date/time. Overrides
  the product default for that issued code. Past dates are rejected.
- **Purchase records → expires at:** edit the date on an existing purchase.
  `provider_expires_at` is read-only and comes from Gumroad subscription state.
- If both author and provider dates exist, the earlier date applies. Renewing
  a Gumroad membership can update its provider end date, but cannot remove the
  author's independent limit.

The effective date is shown in purchase records, issued-code summary, buyer
verification result, buyer mail and the marketplace Licence panel. Blank is
shown as **No expiry**. Support expiry only governs support-gated releases; it
does not itself disable a lifetime licence.

Activation and online validation reject expired licences. Issued signed tokens
carry the expiry and cap both online validity and offline grace to that date.
The marketplace verifier rejects the token at that instant; its licence-state
cache cannot extend past expiry.

Changing the date of an already-issued offline token cannot recall that token.
An edited date takes effect at the next online check/new token. Refresh the
installation after changing an existing expiry. After an already-expired token
is renewed by the author, activate again with the original valid key. There is
no replacement of signing keys or signature bypass.

## Deployment

Apply `python manage.py migrate licensing 0007 --noinput` on the licence service
and deploy the matching marketplace backend/frontend updates. No marketplace DB
migration is needed for the additional status field. Existing purchases,
activation records and encryption/signing keys are preserved.

New files:

- `apps/licensing/migrations/0007_licence_expiry.py`
- `tests/test_expiry.py`
- `docs/licence-expiry-2026-12-23.md`
