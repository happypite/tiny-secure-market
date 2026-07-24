from .base import *  # noqa: F403


DEBUG = env_bool("DJANGO_DEBUG", True)  # noqa: F405

REDIS_URL = os.environ.get("REDIS_URL", "")  # noqa: F405
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        },
    }

if "testserver" not in ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS.append("testserver")  # noqa: F405
