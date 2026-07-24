from .services import audit_event


def admin_audit(request, action, target="", metadata=None):
    return audit_event(request, action, target=str(target), metadata=metadata)
