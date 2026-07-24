import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403


DEBUG = False

SECRET_KEY_VALUE = os.environ.get("DJANGO_SECRET_KEY", "")
PLACEHOLDER_SECRET_KEYS = {
    "change-this-local-development-key",
    "replace-with-a-long-random-secret-key-at-least-50-characters-20260723",
}

if (
    not SECRET_KEY_VALUE
    or len(SECRET_KEY_VALUE) < 50
    or len(set(SECRET_KEY_VALUE)) < 8
    or SECRET_KEY_VALUE in PLACEHOLDER_SECRET_KEYS
    or SECRET_KEY_VALUE.startswith("change-this")
):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be a strong non-placeholder value for production.")

if os.environ.get("DB_ENGINE", "").strip().lower() != "postgres":
    raise ImproperlyConfigured("Production requires PostgreSQL. Set DB_ENGINE=postgres.")

POSTGRES_PASSWORD_VALUE = os.environ.get("POSTGRES_PASSWORD", "")
if (
    not POSTGRES_PASSWORD_VALUE
    or len(POSTGRES_PASSWORD_VALUE) < 16
    or POSTGRES_PASSWORD_VALUE.startswith("change-this")
    or POSTGRES_PASSWORD_VALUE in {"password", "test-password"}
):
    raise ImproperlyConfigured("POSTGRES_PASSWORD must be a strong non-placeholder value for production.")

REDIS_URL = os.environ.get("REDIS_URL", "")
if not REDIS_URL:
    raise ImproperlyConfigured("Production requires REDIS_URL so rate limits are shared across workers.")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    },
}

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "300"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", False)  # noqa: F405
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", False)  # noqa: F405
# Subdomain HSTS and preload are intentionally disabled until the real domain has been validated.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
