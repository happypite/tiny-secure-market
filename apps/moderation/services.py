from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.services import audit_event
from apps.messaging.models import Conversation

from .models import Report, ReportAction


ALLOWED_REPORT_TRANSITIONS = {
    Report.Status.OPEN: {Report.Status.REVIEWING, Report.Status.REJECTED},
    Report.Status.REVIEWING: {Report.Status.RESOLVED, Report.Status.REJECTED},
    Report.Status.RESOLVED: set(),
    Report.Status.REJECTED: set(),
}


def can_report_product(user, product):
    if not user or not user.is_authenticated:
        return False
    if product.seller_id == user.id:
        return False
    has_relationship = Conversation.objects.filter(product=product).filter(Q(buyer=user) | Q(seller=user)).exists()
    if has_relationship:
        # 악성 판매자가 상품을 숨기거나 계정이 정지된 뒤에도
        # 과거 거래 관계가 있으면 증거 보존 목적의 신고를 허용한다.
        return True
    return product.is_visible_to(user)


def can_report_user(user, target_user):
    if not user or not user.is_authenticated:
        return False
    if target_user == user:
        return False
    if target_user.status == "active" and target_user.is_active:
        return True
    if Conversation.objects.filter(
        Q(buyer=user, seller=target_user) | Q(buyer=target_user, seller=user)
    ).exists():
        return True
    try:
        from apps.wallets.models import Transfer
    except ImportError:
        return False
    return Transfer.objects.filter(
        Q(sender=user, receiver=target_user) | Q(sender=target_user, receiver=user)
    ).exists()


def can_report_message(user, message):
    if not user or not user.is_authenticated:
        return False
    if message.sender_id == user.id:
        return False
    return user.id in {message.conversation.buyer_id, message.conversation.seller_id}


def active_reports_for_user(user):
    return Report.objects.filter(status__in=[Report.Status.OPEN, Report.Status.REVIEWING]).filter(
        Q(target_user=user)
        | Q(target_product__seller=user)
        | Q(target_message__sender=user)
    )


def _can_transition_report(actor):
    return (
        actor is not None
        and getattr(actor, "is_authenticated", False)
        and actor.is_active
        and actor.is_staff
        and actor.has_perm("moderation.change_report")
    )


def default_report_user_visible_result(report, status):
    if status == Report.Status.RESOLVED:
        if report.target_user_id:
            return "신고 대상 사용자에 대한 검토를 완료했습니다. 별도 플랫폼 이용 제한 조치는 적용하지 않았습니다."
        if report.target_product_id:
            return "신고 대상 상품에 대한 검토를 완료했습니다. 별도 상품 제한 조치는 적용하지 않았습니다."
        if report.target_message_id:
            return "신고 대상 메시지에 대한 검토를 완료했습니다. 별도 메시지 제한 조치는 적용하지 않았습니다."
        return "신고 대상에 대한 검토를 완료했습니다. 별도 제한 조치는 적용하지 않았습니다."
    if status == Report.Status.REJECTED:
        return "제공된 내용만으로는 정책 위반을 확인하기 어려워 추가 조치 없이 신고를 종료했습니다."
    return ""


def transition_report_status(*, report_id, status, actor, request, action, note="", user_visible_result=""):
    if not _can_transition_report(actor):
        raise PermissionDenied("신고를 처리할 권한이 없습니다.")
    with transaction.atomic():
        report = Report.objects.select_for_update().get(pk=report_id)
        if status not in ALLOWED_REPORT_TRANSITIONS[report.status]:
            raise ValidationError("허용되지 않은 신고 상태 전이입니다.")
        before = report.status
        report.status = status
        report.processed_by = actor
        note_text = note.strip()
        provided_visible_result = user_visible_result.strip()
        update_fields = ["status", "processed_by", "updated_at"]
        if status in {Report.Status.RESOLVED, Report.Status.REJECTED}:
            if not (note_text or provided_visible_result):
                raise ValidationError("신고를 종료하려면 처리 메모 또는 사용자 표시 결과가 필요합니다.")
            visible_result = provided_visible_result or default_report_user_visible_result(report, status)
            report.processed_at = timezone.now()
            update_fields.append("processed_at")
            report.resolution_summary = visible_result
            update_fields.append("resolution_summary")
        else:
            visible_result = provided_visible_result
            report.processed_at = None
        report.save(update_fields=update_fields)
        ReportAction.objects.create(
            report=report,
            actor=actor,
            from_status=before,
            to_status=status,
            note=note_text,
            user_visible_result=visible_result,
        )
        audit_event(
            request,
            action,
            target=str(report.id),
            metadata={
                "before": before,
                "after": status,
                "reason": report.reason,
                "note": note_text,
                "user_visible_result": visible_result,
            },
        )
        return report
