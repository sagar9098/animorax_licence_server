# Independent licence-server Docker deployment

Run commands from this repository root, beside `manage.py` and `Dockerfile`.
This image is the author's independent licence website/API. It uses its own
database, Redis, owner account and signing keys. It does not run the ecommerce
store, Next.js, shipping workers or ClamAV.

The buyer-facing ecommerce Docker guide is published at
`https://licence.indorefreelancer.in/documentation-animorax/docker-guide`.
The complete public manual is `/documentation-animorax`; `/documents` and
`/documents/` redirect there without requiring sign-in.

## Build

```sh
docker build --pull -t licence-server:1.0.0 .
```

The Dockerfile installs Python 3.12 dependencies, MySQL driver libraries,
Psycopg/Gunicorn/WhiteNoise and collects the public CSS/images/manual assets.
Static collection uses a temporary build-only Django secret with debug settings;
the running service still requires its real production secret. No database
migrations, owner creation or key generation happen during image build.
The server runs as the unprivileged `licensing` user.

`.dockerignore` excludes real environment files, private key files, database
dumps, backups and virtual environments. The public verification PEM is safe to
include. Keep private signing/encryption/hash keys in deployment secrets.

## Runtime configuration

Start from `.env.example`, using this service's own credentials:

| Setting | Value/purpose |
| --- | --- |
| DJANGO_DEBUG | false |
| DJANGO_SECRET_KEY | Private stable value, at least 50 characters |
| DJANGO_ALLOWED_HOSTS | licence.indorefreelancer.in and actual provider hostnames |
| DJANGO_CSRF_TRUSTED_ORIGINS | Exact public HTTPS origins |
| DJANGO_TRUST_PROXY_SSL_HEADER | true only behind a trusted ingress replacing X-Forwarded-Proto |
| DATABASE_URL | Complete MySQL/PostgreSQL URL for the separate licensing database |
| REDIS_URL | Actual reachable Redis URL; never localhost unless Redis runs in this container |
| LICENSE_SERVER_URL | https://licence.indorefreelancer.in/api/v1/licences |
| LICENSE_ED25519_PRIVATE_KEY | Original matching private signing key, server-only |
| LICENSE_ED25519_PUBLIC_KEY | Original corresponding public verification PEM |
| LICENSE_PURCHASE_ENCRYPTION_KEY | Original stable Fernet encryption key |
| LICENSE_PURCHASE_HASH_KEY | Original stable lookup key |
| ENVATO_AUTHOR_TOKEN | Author token for real purchase verification |

Alternatively leave DATABASE_URL blank and use DB_ENGINE=mysql/DB_PORT=3306
or DB_ENGINE=postgresql/DB_PORT=5432 with DB_HOST/DB_NAME/DB_USER/DB_PASSWORD.
For hosted PostgreSQL use the provider's required sslmode/certificates.

Preserve existing author keys when redeploying. Do not generate replacements
for an existing service, put author secrets in the buyer package, or share this
database with the marketplace. Real purchase checks also require the actual
Envato item registered in the owner console.

## Docker host

Use a private/managed database and Redis reachable from the container. Save a
small Compose file as `compose.licence.yml` in the repository root:

```yaml
services:
  licensing:
    image: licence-server:1.0.0
    build: .
    env_file:
      - .env
    ports:
      - "127.0.0.1:8001:8001"
    restart: unless-stopped
```

Use Compose env_file parsing for the quoted template. Plain docker run --env-file
instead needs bare KEY=value entries without surrounding quotes/inline comments.
Configure HTTPS at the reverse proxy; keep the direct app port private.

```sh
docker compose -f compose.licence.yml build licensing
docker compose -f compose.licence.yml run --rm licensing python manage.py migrate --noinput
docker compose -f compose.licence.yml run --rm licensing python manage.py bootstrap_owner
docker compose -f compose.licence.yml up -d licensing
docker compose -f compose.licence.yml logs --tail=100 licensing
```

For first-owner bootstrap supply DJANGO_SUPERUSER_USERNAME (an email address),
DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD privately. The command
skips when unconfigured and preserves any existing owner/password. After the
first successful sign-in, remove bootstrap credentials from runtime secrets.
Do not put interactive createsuperuser in a web-service Start Command.

## Render Docker runtime

Select this licence-server repository, Docker runtime, root build context and
`./Dockerfile`. Enter actual values in Render Environment, without the example
file's surrounding quotes/comments. Building installs dependencies and runs
collectstatic automatically. It does not run Compose files or start Redis.
The default container command respects PORT and WEB_CONCURRENCY; TLS must be
configured at the trusted platform ingress.

Run `python manage.py migrate --noinput` and `python manage.py bootstrap_owner`
once in the deployment/release step when your plan supports it. For a single
instance without a release step or shell, use this Docker Command:

```sh
sh -c 'python manage.py migrate --noinput && python manage.py bootstrap_owner && exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8001}" --workers "${WEB_CONCURRENCY:-1}" --timeout 60 --access-logfile - --error-logfile -'
```

For multiple replicas, migrate in one release job. A Python-runtime Render
service continues using the pip/build/start commands in README.md; adding a
Dockerfile does not change an existing service's runtime selection.

## Verify and troubleshoot

| Address/issue | Expected behavior |
| --- | --- |
| /health/ | Liveness JSON only; does not establish database/Redis/Envato health |
| /documentation-animorax | Public setup/user manual, no owner login required |
| /documentation-animorax/docker-guide | Public ecommerce Docker guide |
| /documents | Redirect to the public manual |
| /licensing/login/ | Private author sign-in entry point |
| Missing CSS/images | Check build collectstatic output; WhiteNoise serves the resulting files |
| Login 503 | Check Redis URL/connectivity; protection fails safely instead of allowing unlimited login attempts |
| DisallowedHost | Add the actual hostname to DJANGO_ALLOWED_HOSTS |
| CSRF failure | Check exact HTTPS origins, secure cookies and trusted protocol forwarding |
| New route 404 after push | Confirm Render deployed the expected licence-server commit |

ClamAV settings belong to the ecommerce backend, not this licence service.
The author licence-server never requires a scanner. In the buyer's core backend,
ClamAV remains recommended (`MEDIA_SCANNER_BACKEND=clamav`); native Local/S3/
Cloudinary uploads may explicitly use `MEDIA_SCANNER_BACKEND=none`. In that mode
ordinary file validation remains, but antivirus scanning does not occur and
CLAMAV_HOST/CLAMAV_PORT are ignored. The buyer setup helper starts the optional
`antivirus` Compose profile only when clamav is selected. See the public
[storage guide](https://licence.indorefreelancer.in/documentation-animorax/storage-guide)
and [environment reference](https://licence.indorefreelancer.in/documentation-animorax/environment-reference).
Back up the separate licensing database and original secrets. Container-local
files are ephemeral; purchase/activation records live in the external database.
Private signing keys remain in secret management, not in static assets.

Docker execution requires a Docker-enabled host. These instructions and the
Dockerfile were reviewed against this repository; the actual image/network/host
deployment still needs verification on that host.
