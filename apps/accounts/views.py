from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.ratelimit import clear_rate_limit, hit_rate_limit, is_rate_limited, too_many_requests
from apps.core.services import audit_event
from apps.moderation.models import UserSanction
from apps.moderation.services import active_reports_for_user
from apps.products.models import Product

from .services import can_moderate_users
from .forms import LoginForm, SignUpForm
from .models import User, normalize_username_value


LOGIN_PAIR_LIMIT = {"limit": 5, "window_seconds": 600}
LOGIN_IP_LIMIT = {"limit": 30, "window_seconds": 600}
LOGIN_ACCOUNT_LIMIT = {"limit": 10, "window_seconds": 1800}
SIGNUP_LIMIT = {"limit": 5, "window_seconds": 3600}


def _login_username(request):
    return normalize_username_value(request.POST.get("username", "")) or "unknown"


def _login_ip(request):
    return request.META.get("REMOTE_ADDR", "")


def login_rate_limit_identity(request):
    return f"{_login_ip(request)}:{_login_username(request)}"


def login_rate_limits(request, *, scope):
    username = normalize_username_value(request.POST.get("username", "")) or "unknown"
    ip = request.META.get("REMOTE_ADDR", "")
    return [
        {"scope": f"{scope}:pair", **LOGIN_PAIR_LIMIT, "identity": f"{ip}:{username}"},
        {"scope": f"{scope}:ip", **LOGIN_IP_LIMIT, "identity": ip},
        {"scope": f"{scope}:account", **LOGIN_ACCOUNT_LIMIT, "identity": username},
    ]


def first_limited_login_axis(request, *, scope):
    for limit in login_rate_limits(request, scope=scope):
        if is_rate_limited(request, **limit):
            return limit
    return None


def hit_login_failure_limits(request, *, scope):
    limited_axis = None
    for limit in login_rate_limits(request, scope=scope):
        if hit_rate_limit(request, **limit):
            limited_axis = limited_axis or limit
    return limited_axis


def clear_successful_login_pair(request, *, scope):
    limit = {"scope": f"{scope}:pair", **LOGIN_PAIR_LIMIT, "identity": login_rate_limit_identity(request)}
    clear_rate_limit(
        request,
        scope=limit["scope"],
        window_seconds=limit["window_seconds"],
        identity=limit["identity"],
    )


class LimitedLoginView(LoginView):
    authentication_form = LoginForm
    template_name = "registration/login.html"

    def post(self, request, *args, **kwargs):
        limited_axis = first_limited_login_axis(request, scope="login")
        if limited_axis:
            return too_many_requests(window_seconds=limited_axis["window_seconds"])
        form = self.get_form()
        if form.is_valid():
            clear_successful_login_pair(request, scope="login")
            return self.form_valid(form)
        limited_axis = hit_login_failure_limits(request, scope="login")
        if limited_axis:
            return too_many_requests(window_seconds=limited_axis["window_seconds"])
        return self.form_invalid(form)


def admin_login(request, *args, **kwargs):
    from django.contrib import admin

    if request.method == "POST":
        post_data = request.POST.copy()
        post_data["username"] = normalize_username_value(post_data.get("username", ""))
        request.POST = post_data

    limited_axis = first_limited_login_axis(request, scope="admin_login") if request.method == "POST" else None
    if limited_axis:
        return too_many_requests(window_seconds=limited_axis["window_seconds"])

    response = admin.site.login(request, *args, **kwargs)
    if request.method != "POST":
        return response

    if 300 <= response.status_code < 400:
        clear_successful_login_pair(request, scope="admin_login")
    else:
        limited_axis = hit_login_failure_limits(request, scope="admin_login")
        if limited_axis:
            return too_many_requests(window_seconds=limited_axis["window_seconds"])
    return response


def signup(request):
    if request.user.is_authenticated:
        return redirect("product_list")
    if request.method == "POST":
        if hit_rate_limit(request, scope="signup", **SIGNUP_LIMIT):
            return too_many_requests(window_seconds=SIGNUP_LIMIT["window_seconds"])
        form = SignUpForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                audit_event(request, "account.signup", target=str(user.public_id))
            login(request, user)
            messages.success(request, "회원가입이 완료되었습니다.")
            return redirect("product_list")
    else:
        form = SignUpForm()
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def profile(request):
    return render(request, "accounts/profile.html")


def _can_view_restricted_profile(viewer):
    return (
        viewer.is_authenticated
        and viewer.is_staff
        and (
            viewer.has_perm("accounts.view_user")
            or viewer.has_perm("accounts.suspend_user")
            or viewer.has_perm("accounts.activate_user")
        )
    )


def public_profile(request, public_id):
    user_profile = get_object_or_404(
        User.objects.only("public_id", "username", "status", "is_active", "is_staff", "is_superuser", "date_joined"),
        public_id=public_id,
    )
    can_view_restricted = _can_view_restricted_profile(request.user)
    if (user_profile.status != User.Status.ACTIVE or not user_profile.is_active) and not can_view_restricted:
        raise Http404
    if can_view_restricted and (user_profile.status != User.Status.ACTIVE or not user_profile.is_active):
        audit_event(request, "admin.restricted_user_profile_view", target=str(user_profile.public_id))
    has_active_report_for_profile = active_reports_for_user(user_profile).exists() if can_view_restricted else False
    has_active_sanction_for_profile = (
        UserSanction.objects.filter(target_user=user_profile, released_at__isnull=True).exists()
        if can_view_restricted
        else False
    )
    can_act_on_profile = (
        request.user.is_authenticated
        and request.user.is_staff
        and request.user != user_profile
        and not user_profile.is_superuser
        and (request.user.is_superuser or not user_profile.is_staff)
    )
    can_activate_profile = (
        can_act_on_profile
        and user_profile.status == User.Status.SUSPENDED
        and request.user.has_perm("accounts.activate_user")
        and has_active_sanction_for_profile
    )
    can_suspend_profile = (
        can_act_on_profile
        and user_profile.status != User.Status.SUSPENDED
        and can_moderate_users(request.user)
        and has_active_report_for_profile
    )
    products = Product.objects.prefetch_related("images").filter(
        seller=user_profile,
        status=Product.Status.ACTIVE,
        moderation_status=Product.ModerationStatus.VISIBLE,
    )
    page_obj = Paginator(products, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "accounts/public_profile.html",
        {
            "profile_user": user_profile,
            "page_obj": page_obj,
            "has_active_report_for_profile": has_active_report_for_profile,
            "can_activate_profile": can_activate_profile,
            "can_suspend_profile": can_suspend_profile,
        },
    )
