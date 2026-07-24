from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def active_user_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if getattr(request.user, "status", "") != "active":
            raise PermissionDenied("정지된 사용자는 이 기능을 사용할 수 없습니다.")
        return view_func(request, *args, **kwargs)

    return wrapper
