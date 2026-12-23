# Domain plans - AnimoraX 1.1.1

Purchases have a server-controlled 1, 3 or 10 domain plan. CodeCanyon/Envato purchases always have an effective limit of one, irrespective of product defaults or stored purchase settings. No public activation input can select a larger plan.

Use **Licence Console > Issue a licence > Domain plan** for an author-issued purchase. Existing non-Envato purchases can be edited under **Purchases & licences**; the form also shows active production usage. Deactivate surplus installations before reducing a plan. Product defaults apply only when a new provider-verified non-Envato purchase is created; changing the default does not upgrade existing purchases.

## Replacement policy

- A retry from the same domain and installation reuses its record.
- A different installation on the same domain replaces the old installation, even below capacity.
- Moving an installation to another domain replaces its previous production record.
- At capacity, activation replaces the oldest activated production installation, ordered by creation time, then record ID. Validation traffic does not change this order.
- Old records remain in the database as deactivated; replacements are audited. Associated staging activations are deactivated when production is replaced.
- Concurrent activations use a database transaction and product lock. Explicit domain transfers use the same lock order.
- Tokens remain bound to their domain and installation ID. A token from an inactive installation is rejected by the author server.

Domains are exact normalized hostnames, not registrable-domain wildcards. Subdomains are separate production domains. Existing staging policy remains separate and requires a stage/dev/test subdomain of an active production domain. An installation must be deactivated before changing its environment.

These limits apply to software installations, not shoppers' or sellers' phones, browsers or login sessions. A new activation does not delete accounts or business records. Anyone possessing the purchase credentials can displace an existing installation under this replacement policy; keep the code private.

## Buyer-side enforcement

The buyer backend revalidates on active traffic at an interval capped at five minutes, with a 60-second state cache and refresh lock. Allow roughly six minutes under normal online traffic; this is not an instant remote logout. A definitive server rejection clears the local token and locks business endpoints. Network/server outages retain the existing signed offline grace. An idle/offline server observes replacement on its next successful online validation. Revocation cannot instantly invalidate a token on a disconnected server.

## Deployment and backup

Deploy both licence-server and backend, then run `python manage.py migrate licensing` in licence-server (migration 0009), and `python manage.py collectstatic --noinput` for the pending console assets. No backend schema migration is required for this change. Migration 0009 preserves existing non-Envato product defaults of 3 or 10 as per-purchase plans; other existing purchases default to one. It does not delete purchases or activation history.

Full database exports include the per-purchase plan automatically. Restore requires a compatible migrated destination, matching the existing backup policy. The backup round-trip test explicitly checks preservation of a three-domain plan.

## Local verification

99 isolated licence-server tests passed, including concurrent activation for all three plans, old-token rejection, domain/installation mismatch, same-domain reinstall, transfer, buyer plan-input rejection and backup round-trip. The buyer backend lifecycle suite passed 18 tests; the final rejection/cache/client suite passed 5 tests. Synthetic admin fixtures passed 102 browser checks across three viewport sizes and light/dark modes. Licence-server migration 0009 was applied only to the guarded local `animorax_licensing` database. No production deployment, real buyer activation or external email delivery was performed.

### Follow-up logical audit

The expanded isolated suite passed 103 tests. Fixed renewal of disabled products; staging renewal without a matching active production domain; staging remaining active after explicit production deactivation; and production transfer to an already-active staging installation ID producing a database conflict. Transfers now return a safe entitlement error without changing the source activation. These fixes introduce no schema migration. Backup/restore, expiry, reminders and existing domain replacement regression tests remained green. Real provider credentials, production traffic and SMTP delivery were not exercised.
