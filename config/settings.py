import os
import uuid
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=""):
    return os.environ.get(name, "").strip() or default


DEBUG = env("DJANGO_DEBUG", "false").lower() in {"true", "1", "yes"}
SECRET_KEY = env("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        "Set a unique DJANGO_SECRET_KEY of at least 50 characters in license-server/.env."
    )
ALLOWED_HOSTS = env(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else ""
).split(",")
if not DEBUG and ALLOWED_HOSTS == [""]:
    raise ImproperlyConfigured("Set the licence server's allowed hosts.")
INSTALLED_APPS = [
    "apps.licensing.admin_site.LicenceAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.licensing.apps.LicensingConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "apps.common.login_security.AuthorLoginSecurityMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "apps" / "licensing" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
DATABASE_ENGINES = {
    "mysql": "config.db.backends.mysql",
    "django.db.backends.mysql": "config.db.backends.mysql",
    "config.db.backends.mysql": "config.db.backends.mysql",
    "postgres": "django.db.backends.postgresql",
    "postgresql": "django.db.backends.postgresql",
    "django.db.backends.postgresql": "django.db.backends.postgresql",
}
database_url = env("DATABASE_URL")
if database_url:
    try:
        database = dj_database_url.parse(
            database_url, conn_max_age=60, conn_health_checks=True
        )
    except (ValueError, TypeError):
        # Do not include a URL containing database credentials in error messages.
        raise ImproperlyConfigured(
            "DATABASE_URL must be a valid MySQL or PostgreSQL connection URL."
        ) from None
    engine = DATABASE_ENGINES.get(database["ENGINE"])
else:
    engine = DATABASE_ENGINES.get(env("DB_ENGINE", "mysql").lower())
    database = {
        "NAME": env("DB_NAME", "animorax_licensing"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", "127.0.0.1"),
        "PORT": env(
            "DB_PORT", "5432" if engine == "django.db.backends.postgresql" else "3306"
        ),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
if not engine:
    raise ImproperlyConfigured("Select MySQL or PostgreSQL using DB_ENGINE or DATABASE_URL.")
database["ENGINE"] = engine
options = database.setdefault("OPTIONS", {})
if engine == "config.db.backends.mysql":
    options.update(
        charset="utf8mb4",
        isolation_level="read committed",
        init_command=(
            "SET sql_mode='STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,"
            "NO_ENGINE_SUBSTITUTION,ONLY_FULL_GROUP_BY', default_storage_engine=INNODB"
        ),
    )
else:
    sslmode = options.get("sslmode") or env("DB_SSLMODE")
    if sslmode:
        if sslmode not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
            raise ImproperlyConfigured("DB_SSLMODE or URL sslmode is invalid.")
        options["sslmode"] = sslmode
DATABASES = {"default": database}
REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "animorax-licensing",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "SOCKET_CONNECT_TIMEOUT": 1,
            "SOCKET_TIMEOUT": 2,
        },
    }
    if REDIS_URL
    else {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "licensing-dev",
    }
}
if not DEBUG and not REDIS_URL:
    raise ImproperlyConfigured(
        "Configure Redis for shared production login/API throttling."
    )
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication"
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAdminUser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.CataloguePageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "licence_activate": "10/hour",
        "licence_validate": "60/hour",
    },
}
SPECTACULAR_SETTINGS = {"TITLE": "AnimoraX Licence Server", "VERSION": "1.0.0"}
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"
FORMS_URLFIELD_ASSUME_HTTPS = True
LOGIN_URL = "/licensing/login/"
AUTHOR_LOGIN_IP_ATTEMPTS = max(1, min(int(env("AUTHOR_LOGIN_IP_ATTEMPTS", "5")), 20))
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_NAME = "animorax_author_session"
CSRF_COOKIE_NAME = "animorax_author_csrf"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = [
    v.strip() for v in env("DJANGO_CSRF_TRUSTED_ORIGINS").split(",") if v.strip()
]
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 31536000 if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if env("DJANGO_TRUST_PROXY_SSL_HEADER", "false").lower() == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
LICENSE_SERVER_ROLE = "author"
LICENSE_SERVER_URL = env("LICENSE_SERVER_URL")
LICENSE_PRODUCT_CODE = env("LICENSE_PRODUCT_CODE", "animorax")
LICENSE_ISSUER = env("LICENSE_ISSUER", "animorax-author")
LICENSE_VERIFIER_MODE = "envato"
ENVATO_API_URL = "https://api.envato.com/v3/market/author/sale"
ENVATO_AUTHOR_TOKEN = env("ENVATO_AUTHOR_TOKEN")
LICENSE_OWNER_DEMO_KEY = env("LICENSE_OWNER_DEMO_KEY").lower()
if LICENSE_OWNER_DEMO_KEY:
    try:
        demo_key = uuid.UUID(LICENSE_OWNER_DEMO_KEY)
        if demo_key.version != 4 or str(demo_key) != LICENSE_OWNER_DEMO_KEY:
            raise ValueError
    except ValueError as error:
        raise ImproperlyConfigured(
            "LICENSE_OWNER_DEMO_KEY must be a random UUID v4, "
            "or blank to disable owner demos."
        ) from error
LICENSE_ED25519_PRIVATE_KEY = env("LICENSE_ED25519_PRIVATE_KEY")
LICENSE_ED25519_PUBLIC_KEY = env("LICENSE_ED25519_PUBLIC_KEY")
LICENSE_PURCHASE_ENCRYPTION_KEY = env("LICENSE_PURCHASE_ENCRYPTION_KEY")
LICENSE_PURCHASE_HASH_KEY = env("LICENSE_PURCHASE_HASH_KEY")
LICENCE_EMAIL_ENABLED = env("LICENCE_EMAIL_ENABLED", "false").lower() in {"true", "1", "yes"}
LICENCE_EXPIRY_REMINDERS_ENABLED = env("LICENCE_EXPIRY_REMINDERS_ENABLED", "true").lower() in {"true", "1", "yes"}
LICENCE_RENEWAL_URL = env("LICENCE_RENEWAL_URL")
if LICENCE_RENEWAL_URL:
    from django.core.exceptions import ValidationError
    from django.core.validators import URLValidator

    try:
        URLValidator(schemes=["https"])(LICENCE_RENEWAL_URL)
    except ValidationError as error:
        raise ImproperlyConfigured("LICENCE_RENEWAL_URL must be a valid HTTPS URL.") from error
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env("EMAIL_USE_TLS", "true").lower() in {"true", "1", "yes"}
EMAIL_USE_SSL = env("EMAIL_USE_SSL", "false").lower() in {"true", "1", "yes"}
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "AnimoraX <noreply@example.com>")
LICENSE_VALIDATION_INTERVAL_SECONDS = int(
    env("LICENSE_VALIDATION_INTERVAL_SECONDS", "86400")
)
LICENSE_GRACE_PERIOD_SECONDS = int(env("LICENSE_GRACE_PERIOD_SECONDS", "604800"))
LICENSE_SUPPORT_REFRESH_SECONDS = int(env("LICENSE_SUPPORT_REFRESH_SECONDS", "3600"))
LICENSE_UPDATE_URL_TTL_SECONDS = 300
APP_VERSION = "1.1.0"
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
