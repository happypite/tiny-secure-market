import hashlib
import hmac
import time

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.template.loader import render_to_string


def _digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def _client_identity(request):
    ip = request.META.get("REMOTE_ADDR", "")
    return f"ip:{_digest(ip)}"


def default_identity(request):
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return f"user:{user.pk}"
    return _client_identity(request)


def _rate_limit_cache_key(*, scope, identity, window_seconds):
    bucket = int(time.time() // window_seconds)
    return "rl:" + _digest(f"{scope}:{identity}:{bucket}")


def _retry_after(window_seconds):
    now = time.time()
    window_end = (int(now // window_seconds) + 1) * window_seconds
    return max(1, int(window_end - now))


def is_rate_limited(request, *, scope, limit, window_seconds, identity=None):
    identity = identity or default_identity(request)
    cache_key = _rate_limit_cache_key(scope=scope, identity=identity, window_seconds=window_seconds)
    return (cache.get(cache_key) or 0) >= limit


def hit_rate_limit(request, *, scope, limit, window_seconds, identity=None):
    identity = identity or default_identity(request)
    cache_key = _rate_limit_cache_key(scope=scope, identity=identity, window_seconds=window_seconds)
    if cache.add(cache_key, 1, timeout=window_seconds + 30):
        return False
    try:
        count = cache.incr(cache_key)
    except ValueError:
        cache.add(cache_key, 1, timeout=window_seconds + 30)
        return False
    return count > limit


def clear_rate_limit(request, *, scope, window_seconds, identity=None):
    identity = identity or default_identity(request)
    cache_key = _rate_limit_cache_key(scope=scope, identity=identity, window_seconds=window_seconds)
    cache.delete(cache_key)


def too_many_requests(*, retry_after=None, window_seconds=60):
    retry_after = retry_after or _retry_after(window_seconds)
    response = HttpResponse(
        render_to_string("429.html", {"retry_after": retry_after}),
        status=429,
        content_type="text/html; charset=utf-8",
    )
    response["Retry-After"] = str(retry_after)
    return response
