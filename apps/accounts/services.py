from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit_event
from apps.moderation.models import Report, ReportAction, SanctionEvidence, UserSanction
from apps.moderation.services import active_reports_for_user
from apps.products.models import Product
from apps.products.services import hide_product_for_admin

from .models import User


def can_moderate_users(actor):
    return (
        actor is not None
        and getattr(actor, "is_authenticated", False)
        and actor.is_active
        and actor.is_staff
        and actor.has_perm("accounts.suspend_user")
        and actor.has_perm("products.moderate_product")
        and actor.has_perm("moderation.view_report")
        and actor.has_perm("moderation.change_report")
    )


def can_sanction_target(actor, target):
    if actor is None or target is None:
        return False
    if target.pk == actor.pk:
        return False
    if target.is_superuser:
        return False
    if target.is_staff and not actor.is_superuser:
        return False
    return True


def can_activate_users(actor):
    return (
        actor is not None
        and getattr(actor, "is_authenticated", False)
        and actor.is_active
        and actor.is_staff
        and actor.has_perm("accounts.activate_user")
    )


USER_SUSPENSION_VISIBLE_RESULT = "신고 대상 계정에 플랫폼 이용 제한 조치를 적용했습니다."


@transaction.atomic
def suspend_platform_user(*, target_user_id, actor, reason, request, source_report_id=None):
    if not can_moderate_users(actor):
        raise PermissionDenied("사용자를 정지할 관리자 권한이 없습니다.")

    locked_users = User.objects.select_for_update().filter(pk__in=[actor.pk, target_user_id]).order_by("pk")
    locked_by_id = {user.pk: user for user in locked_users}
    actor = locked_by_id.get(actor.pk)
    target = locked_by_id.get(target_user_id)
    if not actor or not target:
        raise ValidationError("사용자 데이터를 확인할 수 없습니다.")
    reason = (reason or "").strip()

    if not can_sanction_target(actor, target):
        raise PermissionDenied("이 계정은 현재 관리자로 제재할 수 없습니다.")
    source_report = _lock_source_report_for_user_suspension(
        target=target,
        source_report_id=source_report_id,
    )
    if not reason:
        raise ValidationError("정지 사유를 입력하세요.")

    sanctioned_at = timezone.now()
    before = {
        "status": target.status,
        "is_active": target.is_active,
        "session_version": target.session_version,
    }
    active_sanction = (
        UserSanction.objects.select_for_update()
        .filter(target_user=target, released_at__isnull=True)
        .order_by("id")
        .first()
    )
    changed = target.status != User.Status.SUSPENDED
    if changed or not target.suspension_reason:
        target.status = User.Status.SUSPENDED
        target.suspension_reason = active_sanction.reason if active_sanction else reason
        target.save(
            update_fields=[
                "status",
                "is_active",
                "suspension_reason",
                "session_version",
                "updated_at",
            ]
        )

    if active_sanction is None:
        active_sanction = UserSanction.objects.create(
            target_user=target,
            source_report=source_report,
            reason=reason,
            actor=actor,
            suspended_at=sanctioned_at,
        )
        evidence, evidence_created = SanctionEvidence.objects.get_or_create(
            sanction=active_sanction,
            report=source_report,
            defaults={"actor": actor, "note": reason},
        )
        action_name = "admin.user_suspend"
    else:
        evidence, evidence_created = SanctionEvidence.objects.get_or_create(
            sanction=active_sanction,
            report=source_report,
            defaults={"actor": actor, "note": reason},
        )
        action_name = "admin.user_sanction_evidence_add" if evidence_created else "admin.user_sanction_evidence_reuse"
    audit_event(
        request,
        action_name,
        target=str(target.public_id),
        metadata={
            "before": before,
            "after": {
                "status": target.status,
                "is_active": target.is_active,
                "session_version": target.session_version,
            },
            "reason": reason,
            "sanction_id": active_sanction.id,
            "evidence_id": evidence.id,
            "evidence_created": evidence_created,
            "source_report_id": source_report.id,
            "source_report_ids": list(active_sanction.evidences.order_by("id").values_list("report_id", flat=True)),
        },
    )
    _resolve_report_for_user_suspension(
        source_report=source_report,
        actor=actor,
        request=request,
        target=target,
        reason=reason,
    )

    product_ids = Product.objects.filter(
        seller=target,
        status=Product.Status.ACTIVE,
        moderation_status=Product.ModerationStatus.VISIBLE,
    ).values_list("pk", flat=True)
    for product_id in product_ids:
        hide_product_for_admin(
            product_id=product_id,
            request=request,
            source_report_id=source_report.id,
            reason=reason,
        )

    return target, changed


def _lock_source_report_for_user_suspension(*, target, source_report_id):
    if source_report_id:
        candidate_ids = [source_report_id]
    else:
        candidate_ids = list(active_reports_for_user(target).order_by("id").values_list("id", flat=True)[:1])
    for candidate_id in candidate_ids:
        source_report = (
            Report.objects.select_for_update()
            .filter(pk=candidate_id, status__in=[Report.Status.OPEN, Report.Status.REVIEWING])
            .first()
        )
        if source_report and _report_involves_user(source_report, target):
            return (
                Report.objects.select_related(
                    "target_user",
                    "target_product",
                    "target_product__seller",
                    "target_message",
                    "target_message__sender",
                )
                .get(pk=source_report.pk)
            )
    raise PermissionDenied("선택한 신고가 진행 중이 아니거나 대상 사용자와 연결되어 있지 않습니다.")


def _report_involves_user(report, target):
    if report.target_user_id == target.pk:
        return True
    if report.target_product_id and report.target_product.seller_id == target.pk:
        return True
    if report.target_message_id and report.target_message.sender_id == target.pk:
        return True
    return False


def _resolve_report_for_user_suspension(*, source_report, actor, request, target, reason):
    processed_at = timezone.now()
    report = source_report
    before = report.status
    if before == Report.Status.OPEN:
        report.status = Report.Status.REVIEWING
        report.processed_by = actor
        report.save(update_fields=["status", "processed_by", "updated_at"])
        ReportAction.objects.create(
            report=report,
            actor=actor,
            from_status=Report.Status.OPEN,
            to_status=Report.Status.REVIEWING,
            note="사용자 제재 검토를 시작했습니다.",
        )
        audit_event(
            request,
            "admin.report_reviewing_by_user_suspend",
            target=str(report.id),
            metadata={
                "before": Report.Status.OPEN,
                "after": Report.Status.REVIEWING,
                "target_user": str(target.public_id),
                "reason": reason,
            },
        )
        before = Report.Status.REVIEWING
    if before == Report.Status.REVIEWING:
        report.status = Report.Status.RESOLVED
        report.processed_by = actor
        report.processed_at = processed_at
        report.resolution_summary = USER_SUSPENSION_VISIBLE_RESULT
        report.save(update_fields=["status", "processed_by", "processed_at", "resolution_summary", "updated_at"])
        ReportAction.objects.create(
            report=report,
            actor=actor,
            from_status=before,
            to_status=Report.Status.RESOLVED,
            note=f"사용자 제재 사유: {reason}",
            user_visible_result=USER_SUSPENSION_VISIBLE_RESULT,
        )
        audit_event(
            request,
            "admin.report_resolved_by_user_suspend",
            target=str(report.id),
            metadata={
                "before": before,
                "after": Report.Status.RESOLVED,
                "target_user": str(target.public_id),
                "reason": reason,
            },
        )


@transaction.atomic
def activate_platform_user(*, target_user_id, actor, request, release_reason):
    if not can_activate_users(actor):
        raise PermissionDenied("사용자를 활성화할 관리자 권한이 없습니다.")

    locked_users = User.objects.select_for_update().filter(pk__in=[actor.pk, target_user_id]).order_by("pk")
    locked_by_id = {user.pk: user for user in locked_users}
    actor = locked_by_id.get(actor.pk)
    target = locked_by_id.get(target_user_id)
    if not actor or not target:
        raise ValidationError("사용자 데이터를 확인할 수 없습니다.")
    if not can_sanction_target(actor, target):
        raise PermissionDenied("이 계정은 현재 관리자로 활성화할 수 없습니다.")
    release_reason = (release_reason or "").strip()
    if not release_reason:
        raise ValidationError("제재 해제 사유를 입력하세요.")

    before = {
        "status": target.status,
        "is_active": target.is_active,
        "suspension_reason": target.suspension_reason,
    }
    changed = target.status != User.Status.ACTIVE
    if changed and active_reports_for_user(target).exists():
        raise ValidationError("진행 중인 신고가 남아 있어 계정을 활성화할 수 없습니다.")
    active_sanctions = list(
        UserSanction.objects.select_for_update()
        .filter(target_user=target, released_at__isnull=True)
        .order_by("id")
    )
    if changed and len(active_sanctions) != 1:
        raise ValidationError("활성 제재 원장이 정확히 1건인 계정만 활성화할 수 있습니다.")

    target.status = User.Status.ACTIVE
    target.suspension_reason = ""
    target.save(update_fields=["status", "is_active", "suspension_reason", "updated_at"])

    if changed:
        sanction = active_sanctions[0]
        sanction.released_at = timezone.now()
        sanction.released_by = actor
        sanction.release_reason = release_reason
        sanction.save(update_fields=["released_at", "released_by", "release_reason"])
        audit_event(
            request,
            "admin.user_activate",
            target=str(target.public_id),
            metadata={
                "before": before,
                "after": {
                    "status": target.status,
                    "is_active": target.is_active,
                    "suspension_reason": target.suspension_reason,
                },
                "sanction_id": sanction.id,
                "release_reason": release_reason,
            },
        )
    return target, changed
