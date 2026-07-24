from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.decorators import active_user_required
from apps.core.ratelimit import hit_rate_limit, too_many_requests
from apps.core.services import audit_event
from apps.messaging.models import Message
from apps.products.models import Product

from apps.accounts.services import (
    activate_platform_user,
    can_activate_users,
    can_moderate_users,
    can_sanction_target,
    suspend_platform_user,
)

from .forms import ModeratorActivateUserForm, ModeratorBlockUserForm, ReportForm
from .models import Report, UserSanction
from .services import active_reports_for_user, can_report_message, can_report_product, can_report_user


User = get_user_model()


@active_user_required
def block_list(request):
    raise Http404


@require_POST
@active_user_required
def block_user(request, public_id):
    raise Http404


@require_POST
@active_user_required
def unblock_user(request, public_id):
    raise Http404


@active_user_required
def moderator_block_user(request, public_id):
    if not can_moderate_users(request.user):
        raise PermissionDenied("사용자를 정지할 관리자 권한이 없습니다.")
    target_user = get_object_or_404(User, public_id=public_id)
    if not can_sanction_target(request.user, target_user):
        raise Http404
    if not active_reports_for_user(target_user).exists():
        raise PermissionDenied("진행 중인 신고가 있는 사용자만 관리자 제재 화면에서 정지할 수 있습니다.")
    if request.method == "POST":
        if hit_rate_limit(request, scope="admin_block_user", limit=30, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        form = ModeratorBlockUserForm(request.POST, target_user=target_user)
        if form.is_valid():
            try:
                target_user, changed = suspend_platform_user(
                    target_user_id=target_user.pk,
                    actor=request.user,
                    reason=form.cleaned_data["reason"],
                    request=request,
                    source_report_id=form.cleaned_data["source_report"].pk,
                )
            except (PermissionDenied, ValidationError) as exc:
                form.add_error(None, exc)
            else:
                if changed:
                    messages.success(request, f"{target_user.username} 사용자를 정지했습니다.")
                else:
                    messages.info(request, "이미 정지된 사용자입니다.")
                return redirect("public_profile", public_id=target_user.public_id)
    else:
        form = ModeratorBlockUserForm(
            target_user=target_user,
            initial={"reason": target_user.suspension_reason or "신고 검토 후 관리자 정지"}
        )
    return render(
        request,
        "moderation/moderator_block_user.html",
        {
            "form": form,
            "target_user": target_user,
            "source_reports": form.fields["source_report"].queryset,
            "selected_source_report": str(form["source_report"].value() or ""),
        },
    )


@active_user_required
def moderator_activate_user(request, public_id):
    if not can_activate_users(request.user):
        raise PermissionDenied("사용자를 활성화할 관리자 권한이 없습니다.")
    target_user = get_object_or_404(User, public_id=public_id)
    if not can_sanction_target(request.user, target_user):
        raise Http404
    active_sanctions = UserSanction.objects.filter(
        target_user=target_user,
        released_at__isnull=True,
    ).prefetch_related("evidences__report").select_related("actor", "source_report")
    active_reports = active_reports_for_user(target_user).select_related(
        "reporter",
        "target_user",
        "target_product",
        "target_message",
        "target_message__sender",
    ).order_by("created_at", "id")
    if request.method == "POST":
        if hit_rate_limit(request, scope="admin_activate_user", limit=30, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        form = ModeratorActivateUserForm(request.POST)
        if form.is_valid():
            try:
                target_user, changed = activate_platform_user(
                    target_user_id=target_user.pk,
                    actor=request.user,
                    request=request,
                    release_reason=form.cleaned_data["release_reason"],
                )
            except (PermissionDenied, ValidationError) as exc:
                form.add_error(None, exc)
            else:
                if changed:
                    messages.success(request, f"{target_user.username} 사용자를 활성화했습니다.")
                else:
                    messages.info(request, "이미 활성 상태인 사용자입니다.")
                return redirect("public_profile", public_id=target_user.public_id)
    else:
        form = ModeratorActivateUserForm()
    return render(
        request,
        "moderation/moderator_activate_user.html",
        {
            "form": form,
            "target_user": target_user,
            "active_sanctions": active_sanctions,
            "active_reports": active_reports,
        },
    )


@active_user_required
def report_list(request):
    reports = Report.objects.filter(reporter=request.user).select_related(
        "target_user",
        "target_product",
        "target_message",
        "target_message__sender",
    ).prefetch_related(
        "actions",
        "sanction_evidences__sanction",
        "product_moderation_actions",
    )
    page_obj = Paginator(reports, 20).get_page(request.GET.get("page"))
    return render(request, "moderation/report_list.html", {"page_obj": page_obj})


def _report_view(request, *, target_user=None, target_product=None, target_message=None):
    if request.method == "POST":
        if hit_rate_limit(request, scope="report", limit=10, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        form = ReportForm(request.POST)
        if form.is_valid():
            report = Report(
                reporter=request.user,
                target_user=target_user,
                target_product=target_product,
                target_message=target_message,
                reason=form.cleaned_data["reason"],
                detail=form.cleaned_data["detail"],
                target_snapshot=_report_snapshot(
                    target_user=target_user,
                    target_product=target_product,
                    target_message=target_message,
                ),
            )
            try:
                with transaction.atomic():
                    report.full_clean()
                    report.save()
                    audit_event(request, "moderation.report", target=str(report.id), metadata={"reason": report.reason})
            except ValidationError:
                form.add_error(None, "이미 진행 중인 같은 대상 신고가 있거나 신고 내용이 올바르지 않습니다.")
            except IntegrityError:
                form.add_error(None, "이미 진행 중인 같은 대상 신고가 있습니다.")
            if form.errors:
                return render(
                    request,
                    "moderation/report_form.html",
                    {
                        "form": form,
                        "target_user": target_user,
                        "target_product": target_product,
                        "target_message": target_message,
                    },
                )
            messages.success(request, "신고가 접수되었습니다. 신고 내역에서 처리 상태를 확인할 수 있습니다.")
            return redirect("report_list")
    else:
        form = ReportForm()
    return render(
        request,
        "moderation/report_form.html",
        {"form": form, "target_user": target_user, "target_product": target_product, "target_message": target_message},
    )


def _report_snapshot(*, target_user=None, target_product=None, target_message=None):
    if target_user:
        return {"type": "user", "public_id": str(target_user.public_id), "username": target_user.username}
    if target_product:
        return {
            "type": "product",
            "public_id": str(target_product.public_id),
            "title": target_product.title,
            "description": target_product.description,
            "category": target_product.category,
            "price": target_product.price,
            "status": target_product.status,
            "moderation_status": target_product.moderation_status,
            "created_at": target_product.created_at.isoformat(),
            "updated_at": target_product.updated_at.isoformat(),
            "seller_public_id": str(target_product.seller.public_id),
            "seller_status": target_product.seller.status,
            "seller_is_active": target_product.seller.is_active,
            "image_hashes": list(target_product.images.values_list("content_sha256", flat=True)),
        }
    if target_message:
        return {
            "type": "message",
            "public_id": str(target_message.public_id),
            "sender_public_id": str(target_message.sender.public_id),
            "body": target_message.body,
            "conversation_public_id": str(target_message.conversation.public_id),
        }
    return {}


@active_user_required
def report_user(request, public_id):
    target_user = get_object_or_404(User, public_id=public_id)
    if target_user == request.user:
        raise PermissionDenied("자기 자신은 신고할 수 없습니다.")
    if not can_report_user(request.user, target_user):
        raise Http404
    return _report_view(request, target_user=target_user)


@active_user_required
def report_product(request, public_id):
    product = get_object_or_404(Product.objects.select_related("seller"), public_id=public_id)
    if product.seller == request.user:
        raise PermissionDenied("자기 자신의 상품은 신고할 수 없습니다.")
    if not can_report_product(request.user, product):
        raise Http404
    return _report_view(request, target_product=product)


@active_user_required
def report_message(request, public_id):
    message = get_object_or_404(
        Message.objects.select_related("conversation", "conversation__buyer", "conversation__seller", "sender"),
        public_id=public_id,
    )
    if message.sender == request.user:
        raise PermissionDenied("자기 자신의 메시지는 신고할 수 없습니다.")
    if not can_report_message(request.user, message):
        raise Http404
    return _report_view(request, target_message=message)
