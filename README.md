# AnimoraX Licence Website & API

Independent author/buyer website with its own Django REST backend, MySQL or PostgreSQL
database, owner accounts and Ed25519 keys. It does not import or run the
marketplace backend or frontend.

Working directory: `AnimoraX/license-server/`.

## Local URLs

- Buyer purchase verification: http://127.0.0.1:8001/
- Public setup/user documentation: http://127.0.0.1:8001/documentation-animorax
- Public Docker guide: http://127.0.0.1:8001/documentation-animorax/docker-guide
- Documentation shortcut: http://127.0.0.1:8001/documents
- Owner console: http://127.0.0.1:8001/licensing/
- API base: http://127.0.0.1:8001/api/v1/licences/
- Liveness: http://127.0.0.1:8001/health/

Local development has a separate `animorax_licensing` MySQL database. It uses
its own Django session/cookie names and an isolated Redis cache-key prefix.
No marketplace customers, carts or orders are used by this service.

## Source layout

```text
manage.py                          Independent server entry point
config/                            Settings, WSGI and routes
apps/licensing/templates/licensing/ Buyer website and owner pages
apps/licensing/static/licensing/    Responsive light/dark CSS
apps/licensing/portal.py            Owner dashboard/forms/downloads
apps/licensing/buyer.py             Public purchase verification
apps/licensing/services.py          Activation/validation/transfer rules
apps/licensing/crypto.py            Ed25519 signing and verification
apps/licensing/migrations/          Independent licensing schema
apps/common/                       Standalone validation/HTTPS helpers
.env                               Private runtime keys and database credentials
client.env.example                 Public buyer configuration only
```

## Install and run independently

Python 3.12+, either MySQL 8.0.16+ (InnoDB/utf8mb4) or PostgreSQL 14+, and Redis
are required for production. No Next.js/Node build is needed; Django renders the website.

```sh
python -m venv .venv
# Activate .venv using the normal command for your OS.
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` for a fresh deployment. Configure a unique Django
secret of at least 50 characters, a separate database/user, Redis and hosts.
This author project already has a generated public key: securely provision its
matching private signing key and original purchase encryption/hash keys from
the author's private environment before running the setup command. Never
generate replacement keys merely because the deployment is on another host.
Use `DJANGO_DEBUG=true` only for local loopback development.

### Database choice

The independent licence server supports both databases. The marketplace product
continues to use its existing database configuration.

For a hosted PostgreSQL database, set the provider's complete connection URL:

```dotenv
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
```

`DATABASE_URL` overrides `DB_ENGINE`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`
and `DB_PASSWORD`. Percent-encode special characters in URL credentials. Use
your provider's TLS requirements; `verify-full` also requires the appropriate
trusted certificate and matching hostname.

Alternatively, configure PostgreSQL using separate variables:

```dotenv
DATABASE_URL=
DB_ENGINE=postgresql
DB_HOST=your-postgres-host
DB_PORT=5432
DB_NAME=your-licence-database
DB_USER=your-database-user
DB_PASSWORD=your-database-password
DB_SSLMODE=require
```

For the existing MySQL configuration leave `DATABASE_URL` blank and keep
`DB_ENGINE=mysql`, `DB_PORT=3306`. MySQL-specific SQL modes/options are applied
only to MySQL. PostgreSQL uses Django's native backend, Psycopg 3 and native
conditional unique constraints. The existing migrations are used for both.

Run `python manage.py migrate --noinput` on a fresh database. Changing the
connection does not copy existing owner accounts, activations or audit records;
migrating existing data between engines is a separate operation. Preserve the
original signing/encryption/hash keys when moving an existing installation.

```sh
python manage.py migrate
python manage.py configure_license_author --server-url http://127.0.0.1:8001/api/v1/licences
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8001 --noreload
```

Use an email address as the owner's **username** so it matches the website's
email login field. Only active Super Admin accounts can use the owner console.

### First owner without shell access

For Render Free or another non-interactive deployment, set these private service
environment variables:

```dotenv
DJANGO_SUPERUSER_USERNAME=owner@example.com
DJANGO_SUPERUSER_EMAIL=owner@example.com
DJANGO_SUPERUSER_PASSWORD=YOUR_OWN_STRONG_PASSWORD
```

Run `python manage.py bootstrap_owner` after migrations in the build command below.
It creates only the first owner, validates the username/password and never prints
credentials. If any owner already exists it leaves all accounts and passwords
unchanged, so repeated deploys do not fail because of a duplicate owner. It refuses
to promote an existing normal account or reset its password. Blank variables skip
bootstrap. After the first successful login, remove all three bootstrap variables
from Render; keep the command in the build so future deploys can still run safely.

Do not put interactive `createsuperuser` in the web-service Start Command. That
command waits for input and prevents Gunicorn from starting. Bootstrap is a CLI
deployment command; it does not add a public account-creation endpoint.

The current workspace already contains generated keys in its private `.env`.
Do not copy, print or commit that file. The key setup command preserves existing
keys and refuses to replace a public key whose matching private key is missing.

## Website functionality

- Public buyer form checks an actual Envato purchase against the selected item.
  Purchase codes are masked and are not echoed in results.
- Owner overview shows products, installations, releases and setup readiness.
- Product registry stores real Envato item IDs, versions and activation limits.
- Activations can be searched/filtered and explicitly revoked; changes are logged.
- Release metadata includes HTTPS download URL, SHA-256, notes and publication.
- Token checker verifies signature/expiry and the matching author record.
- Client setup exports the public PEM and buyer environment fragment.
- Owner login is rate limited. Forms use CSRF; responses are private/no-store
  with a restrictive CSP. The interface adapts to mobile and light/dark modes.
- Public documentation at `/documentation-animorax` includes 28 guides and 20
  screenshots with arrows, boxes and click-to-enlarge explanations. Covers
  first-run setup, configuration, admin/seller/customer flows, themes, payment,
  shipping, storage, database, API, integrations, activation and deployment.
  No sign-in, purchase code, database or Redis lookup is required to read it.
  Only explicitly listed guide pages are served; there is no arbitrary file browser.

Direct setup manuals under `/documentation-animorax/`:

- `environment-reference`: all 185 backend and 13 frontend example keys, required/
  conditional/optional status, value sources and hosting placement.
- `ai-setup`, `payment-setup`, `shipping-setup`, `smtp-setup`, `firebase-setup`.
- `otp-setup`, `social-login`, `recaptcha-setup` and the `integrations` hub.

These manuals use sanitized source examples, provider documentation links and
existing annotated screenshots. The installer guide describes the current
private setup-key gate followed by the current four-step, database-guarded flow. The key expires 24 hours from generation and immediately stops authorizing setup after completion. See `/documentation-animorax/setup-key` for exact manual, Docker and Render copy/regeneration steps. The public guides
remain independent of owner login, the licence database and Redis availability.

### Author sign-in security

Both `/licensing/login/` and `/admin/login/` share atomic Redis attempt counters:
five POST attempts per source IP per minute by default, and ten per account per
five minutes. `AUTHOR_LOGIN_IP_ATTEMPTS` may set the IP limit between 1 and 20.
Usernames and IPs are hashed in bucket keys. Untrusted forwarded-IP headers do
not reset the limit. Ensure your secured reverse proxy supplies the correct
remote client address; otherwise clients behind one proxy share the IP bucket.

CSRF is checked before counters are consumed. Oversized or duplicate credential
fields are rejected before password hashing. Redis failure gives a generic 503
with Retry-After, without bypassing protection or exposing credentials/tracebacks;
restore Redis connectivity to sign in. Documentation remains available.
The portal uses Django's parameterized authentication and autoescaped templates,
allows only active superusers, and redirects success to the fixed owner console.
Author sessions expire after eight hours and use browser-session cookies; HTTPS
secure, HttpOnly and SameSite cookie controls apply in production. Django rotates
the session and CSRF token at login; logout requires POST with CSRF.

### Optional antivirus in buyer installations

The author licence-server itself does not use ClamAV and has no scanner env keys.
On the separate ecommerce backend, `MEDIA_SCANNER_BACKEND=clamav` is recommended
and the production default. A buyer using Local/S3/Cloudinary may explicitly set
`MEDIA_SCANNER_BACKEND=none`; file type/size/signature/ownership validation stays,
but antivirus is disabled. ClamAV host/port are ignored in this mode. The buyer
Compose helper chooses the optional `antivirus` profile from that setting.
The legacy custom_http storage bridge still requires remote verification.
See the public storage, Docker and environment guides for exact steps.

### Public documentation deployment

Production URL: `https://licence.indorefreelancer.in/documentation-animorax`.
The HTML lives under `apps/licensing/templates/licensing/documentation/`; the
public screenshots/CSS/JS and sanitized configuration examples live under
`apps/licensing/static/licensing/documentation/assets/`. They are committed with
this independent service, not loaded from a developer filesystem at runtime.
Run `python manage.py collectstatic --noinput` during deployment, then restart
Gunicorn. WhiteNoise serves hashed static assets in production. Never copy real
`.env` files, signing secrets, SQL exports or buyer uploads into this public tree.

Public purchase verification does not issue an installation token. Installation
activation is performed by the buyer's backend using the API and its domain/
installation ID. Owner demo grants are explicitly distinguished from Envato purchases.

## Owner demo websites (optional, no Envato request)

Set this **only in the independent licence server's private `.env`**:

```dotenv
LICENSE_OWNER_DEMO_KEY=
```

Blank disables owner demo activation. Generate a private random UUID v4 with
`python -c "import uuid; print(uuid.uuid4())"` and put that value after `=`.
Restart the licence server after changing it. Do not commit, distribute, place in
`NEXT_PUBLIC_*`, or include this owner key in the buyer package/client export.

1. In the owner console register an active product whose code matches
   `LICENSE_PRODUCT_CODE` (normally `animorax`). The real Envato item ID can remain
   blank for an owner-demo-only product; do not enter a fake ID.
2. On your own demo store, use this key as the purchase code in the existing
   activation screen, or send it server-to-server as `purchase_code` to
   `POST /api/v1/licences/activate/`. The remaining product code, customer email,
   domain, installation UUID, app version and environment fields are unchanged.
3. An exact key match grants an **Owner demo** entitlement and returns a normal
   Ed25519-signed activation token without calling Envato. The author database
   records `verification_source=owner_demo`; it does not claim an Envato sale.
4. Domain/installation binding, activation limits, staging rules, throttling,
   expiry and revocation still apply. For several owned demo sites set the
   product's production activation limit accordingly in the owner console.
5. Removing or rotating the key blocks old demo activations from renewing tokens,
   transferring or accessing update downloads. Existing signed offline tokens
   remain valid until their signed grace expires; deactivation remains available.

Demo grants do not include paid Envato support. Support-window refresh never
contacts Envato for demo records. Regular purchases still require the real item
ID and `ENVATO_AUTHOR_TOKEN`; unmatched codes follow the existing verification.
The public buyer form also recognizes the owner key without sending it to Envato,
but tokens are still issued only by installation activation.

Apply the included licence-server migration before using this option:

```sh
python manage.py migrate
```

## API

All paths below are under `/api/v1/licences/`:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | activate/ | Verify purchase and register domain/installation |
| POST | validate/ | Validate active record and refresh signed token |
| POST | deactivate/ | Release an activation |
| POST | transfer/ | Transfer an eligible production activation |
| POST | releases/check/ | Check eligible release metadata |
| GET | releases/download/<signed>/ | Resolve short-lived download link |

Owner-only management APIs live under `/api/v1/admin/licensing/`. The same
database powers the owner website and APIs. Purchase verification contacts
Envato server-side using the author's token. Keys and credentials never go to
buyer browser JavaScript.

## Pending production setup

The primary licence website is https://licence.indorefreelancer.in/.
Register the actual CodeCanyon item ID when the marketplace listing is available.
Real purchase verification requires `ENVATO_AUTHOR_TOKEN` in this project's
private `.env` and the actual item registered in the owner console. Missing
setup is displayed; no fake item ID or successful purchase is seeded. Owner
demo-only activation can instead use the explicitly configured key above.

For the hosted deployment or a future custom domain:

1. Deploy behind HTTPS with `DJANGO_DEBUG=false`, configured hosts/trusted
   origins, secure cookies and a restricted database user/Redis service.
2. Set `LICENSE_SERVER_URL=https://YOUR-DOMAIN/api/v1/licences` and the author
   token; restart this service. Keep private signing/encryption/hash keys stable.
3. Download the public client configuration from the owner console and include
   it in the buyer release. Buyer servers use `LICENSE_SERVER_ROLE=customer`.
4. Run real Envato-backed activation/validation acceptance with a valid purchase.

Production serves collected CSS and other public static assets through WhiteNoise,
including compressed files and hashed filenames. A separate static-file server is
not required. Run `collectstatic` during every deployment build; private `.env`,
signing keys and database files are not static assets.

For this licence server's **Docker** build/deployment, use [docs/DOCKER.md](docs/DOCKER.md).
It covers the included Dockerfile, database/Redis settings, existing author keys,
owner bootstrap, WhiteNoise assets and Render Docker commands. No ClamAV service
is required by this independent licence website. Buyer ecommerce Docker steps
are public at `/documentation-animorax/docker-guide`.

For Render's **Python runtime**, use these commands from the repository root:

Build:

```sh
pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py bootstrap_owner
```

Start:

```sh
gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8001} --workers 2
```

Configure the web service's Render environment separately from your local `.env`:

```dotenv
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=licence.indorefreelancer.in,animorax-licence-server.onrender.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://licence.indorefreelancer.in,https://animorax-licence-server.onrender.com
DJANGO_TRUST_PROXY_SSL_HEADER=true
LICENSE_SERVER_URL=https://licence.indorefreelancer.in/api/v1/licences
```

Supply the real database/Redis URLs and stable private keys through Render's
environment settings. If `/static/licensing/portal.css` returns 404, verify that
the deployed commit includes WhiteNoise and the build ran `collectstatic`.

For a server managed directly behind your HTTPS reverse proxy:

```sh
python manage.py collectstatic --noinput
python manage.py check --deploy
gunicorn config.wsgi:application --bind 127.0.0.1:8001 --workers 2
```

Protect owner access, back up this separate database and the private keys, and
monitor the API. Default signed grace is seven days from successful validation;
offline revocation is not instantaneous. Existing domain-registration/grace
rules are preserved; this project does not claim domain-ownership proof or
automatic recovery of an expired buyer token.

Automatic OTA installation and native mobile applications are not included.

## Buyer manual maintenance (22 December 2026)

The canonical public manual is `apps/licensing/templates/licensing/documentation/`, with its route whitelist in `apps/licensing/documentation.py` and assets in `apps/licensing/static/licensing/documentation/assets/`. It now covers web deployment and separate Flutter customer/seller branding, signing, store publishing and Firebase/APNs. Keep author-only operations out of these public pages.

Export the offline copy from the parent workspace using `backend/.venv/Scripts/python.exe packaging/sync_buyer_docs.py`; validate rendering with `packaging/check_buyer_doc_routes.py` and responsive content with `node packaging/verify_buyer_docs.mjs`. Run these scripts with their required Python/Node dependencies. Deploy the licence service and run `collectstatic --noinput` so new screenshots/config examples are served. No database migration is needed for this documentation change.

## Official Gumroad verification

See [Gumroad configuration and deployment](docs/gumroad-2026-12-23.md). Apply licensing migration 0006, configure the product?s exact Gumroad product_id and enable the `gumroad` selling platform. The official verification endpoint needs no Gumroad access token. Deploy the companion backend input update for native Gumroad keys and frontend receipt instructions. Existing author-issued and Envato purchases remain supported.

## Expiry reminder emails

See [automatic expiry reminders](docs/expiry-reminders-2026-12-23.md). Apply migration 0008, configure SMTP and run `python manage.py send_licence_expiry_reminders --limit 200` from an hourly scheduler. Days remaining: 30, 25, 20, 15, 10, 5, 1 and 0. `--dry-run` sends nothing. Production scheduling is separate from deploying the web process.

## Licence Console UI (1.1.1)

Release notices can target individual purchase platforms using checkboxes. Enable a marketplace only after its version is approved. See [release audience configuration and migration notes](docs/created-files-2026-12-23-release-audience.md). Deployment requires migration 0011 and updated static assets; existing release audiences are preserved until edited.

Domain plans: [1/3/10 domain limits and replacement policy](docs/domain-plans-2026-12-23.md). CodeCanyon remains single-domain. Deploy both services and apply licence-server migration 0009 before using per-purchase plans.

The `/admin/` workspace now provides branded navigation, an overview dashboard, responsive forms and light/dark styling. Purchases, platforms, reminders, access management, database backups and mail status use consistent navigation. Native permissions and form actions remain in place. Run `collectstatic --noinput` when deploying these assets. See the [change and verification record](docs/created-files-2026-12-23-admin-console.md).
