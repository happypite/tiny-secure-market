import hashlib
import hmac

from django.conf import settings

from .models import AuditLog


def _client_ip(request):
    return request.META.get("REMOTE_ADDR", "")


def audit_event(request, action, target="", metadata=None):
    user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    ip = _client_ip(request)
    ip_hash = ""
    if ip:
        ip_hash = hmac.new(settings.SECRET_KEY.encode(), ip.encode(), hashlib.sha256).hexdigest()
    return AuditLog.objects.create(
        actor=user,
        action=action,
        target=target,
        metadata=metadata or {},
        ip_hash=ip_hash,
    )
