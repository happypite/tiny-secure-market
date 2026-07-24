from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils.cache import patch_cache_control


FRONTEND_CSP = (
    "default-src 'self'; "
    "script-src 'none'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/admin/"):
            response.setdefault("Content-Security-Policy", FRONTEND_CSP)
        return response


class SensitiveCacheControlMiddleware:
    SENSITIVE_PATHS = {
        "/accounts/login/",
        "/accounts/signup/",
        "/admin/login/",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if self._is_static_or_media_path(request.path):
            return response
        resolver_match = getattr(request, "resolver_match", None)
        if resolver_match and resolver_match.url_name == "product_image":
            return response
        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False) or request.path in self.SENSITIVE_PATHS:
            patch_cache_control(
                response,
                private=True,
                no_cache=True,
                no_store=True,
                must_revalidate=True,
            )
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"
        return response

    def _is_static_or_media_path(self, path):
        prefixes = (settings.STATIC_URL, settings.MEDIA_URL)
        return any(path.startswith("/" + prefix.lstrip("/")) for prefix in prefixes if prefix)


class SessionVersionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False):
            stored_version = request.session.get("session_version")
            if stored_version is None:
                logout(request)
                return redirect(settings.LOGIN_URL)
            elif stored_version != user.session_version:
                logout(request)
                return redirect(settings.LOGIN_URL)
        return self.get_response(request)
