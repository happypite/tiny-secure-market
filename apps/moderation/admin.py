from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.accounts.services import suspend_platform_user
from apps.products.services import ProductStateError, hide_product_for_admin

from .models import ProductModerationAction, Report, ReportAction, SanctionEvidence, UserSanction
from .services import transition_report_status


class ReportActionInline(admin.TabularInline):
    model = ReportAction
    extra = 0
    readonly_fields = ("actor", "from_status", "to_status", "note", "user_visible_result", "created_at")
    fields = ("actor", "from_status", "to_status", "note", "user_visible_result", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class SanctionEvidenceInline(admin.TabularInline):
    model = SanctionEvidence
    extra = 0
    readonly_fields = ("report", "actor", "note", "created_at")
    fields = ("report", "actor", "note", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("reason", "status", "reporter", "created_at")
    list_filter = ("status", "reason", "created_at")
    search_fields = ("reporter__username", "detail")
    readonly_fields = (
        "reporter",
        "target_user",
        "target_product",
        "target_message",
        "reason",
        "detail",
        "status",
        "resolution_summary",
        "target_snapshot",
        "processed_by",
        "processed_at",
        "created_at",
        "updated_at",
    )
    actions = ["mark_reviewing", "mark_resolved", "mark_rejected", "resolve_and_hide_product", "resolve_and_suspend_user"]
    inlines = [ReportActionInline]

    @admin.action(description="검토중으로 표시")
    def mark_reviewing(self, request, queryset):
        self._mark(
            request,
            queryset,
            Report.Status.REVIEWING,
            "admin.report_reviewing",
            note="관리자가 신고 검토를 시작했습니다.",
        )

    @admin.action(description="처리완료로 표시")
    def mark_resolved(self, request, queryset):
        self._mark(
            request,
            queryset,
            Report.Status.RESOLVED,
            "admin.report_resolved",
            note="관리자가 신고를 처리 완료했습니다.",
        )

    @admin.action(description="반려로 표시")
    def mark_rejected(self, request, queryset):
        self._mark(
            request,
            queryset,
            Report.Status.REJECTED,
            "admin.report_rejected",
            note="관리자가 신고를 반려했습니다.",
        )

    @admin.action(description="처리완료 + 대상 상품 숨김")
    def resolve_and_hide_product(self, request, queryset):
        if not self._is_single_report_action(request, queryset):
            return
        for report_id in queryset.values_list("pk", flat=True):
            try:
                report = self._report_with_targets(report_id)
                if not report.target_product_id:
                    raise ValidationError("상품 신고만 상품 숨김 처리할 수 있습니다. 메시지 신고는 계정 제재로 분리해 검토하세요.")
                product = report.target_product
                if report.status not in {Report.Status.OPEN, Report.Status.REVIEWING}:
                    raise ValidationError("이미 종료된 신고는 제재 action으로 다시 처리할 수 없습니다.")
                note = "신고 처리에 따라 상품을 비공개 처리했습니다."
                with transaction.atomic():
                    if report.status == Report.Status.OPEN:
                        transition_report_status(
                            report_id=report.pk,
                            status=Report.Status.REVIEWING,
                            actor=request.user,
                            request=request,
                            action="admin.report_reviewing_by_product_hide",
                            note="상품 제재 검토를 시작했습니다.",
                        )
                    hide_product_for_admin(
                        product_id=product.pk,
                        request=request,
                        source_report_id=report.pk,
                        reason=note,
                    )
                    transition_report_status(
                        report_id=report.pk,
                        status=Report.Status.RESOLVED,
                        actor=request.user,
                        request=request,
                        action="admin.report_resolved_by_product_hide",
                        note=note,
                        user_visible_result="신고된 상품을 비공개 처리했습니다.",
                    )
            except (PermissionDenied, ProductStateError, ValidationError) as exc:
                messages.warning(request, str(exc), fail_silently=True)

    @admin.action(description="처리완료 + 대상 계정 정지")
    def resolve_and_suspend_user(self, request, queryset):
        if not self._is_single_report_action(request, queryset):
            return
        for report_id in queryset.values_list("pk", flat=True):
            try:
                report = self._report_with_targets(report_id)
                target_user = self._target_user_for_report(report)
                if target_user is None:
                    raise ValidationError("사용자와 연결된 신고만 계정 정지 처리할 수 있습니다.")
                suspend_platform_user(
                    target_user_id=target_user.pk,
                    actor=request.user,
                    reason="신고 처리에 따른 관리자 계정 정지",
                    request=request,
                    source_report_id=report.pk,
                )
            except (PermissionDenied, ValidationError) as exc:
                messages.warning(request, str(exc), fail_silently=True)

    def _mark(self, request, queryset, status, action, note="", user_visible_result=""):
        for report_id in queryset.values_list("pk", flat=True):
            try:
                transition_report_status(
                    report_id=report_id,
                    status=status,
                    actor=request.user,
                    request=request,
                    action=action,
                    note=note,
                    user_visible_result=user_visible_result,
                )
            except (PermissionDenied, ValidationError) as exc:
                messages.warning(request, str(exc), fail_silently=True)

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def _is_single_report_action(self, request, queryset):
        if queryset.count() != 1:
            messages.warning(request, "제재가 포함된 신고 처리는 한 번에 한 건만 실행하세요.", fail_silently=True)
            return False
        return True

    def _report_with_targets(self, report_id):
        return Report.objects.select_related(
            "target_user",
            "target_product",
            "target_product__seller",
            "target_message",
            "target_message__sender",
            "target_message__conversation",
            "target_message__conversation__product",
            "target_message__conversation__product__seller",
        ).get(pk=report_id)

    def _target_product_for_report(self, report):
        if report.target_product_id:
            return report.target_product
        return None

    def _target_user_for_report(self, report):
        if report.target_user_id:
            return report.target_user
        if report.target_product_id:
            return report.target_product.seller
        if report.target_message_id:
            return report.target_message.sender
        return None


@admin.register(UserSanction)
class UserSanctionAdmin(admin.ModelAdmin):
    list_display = ("target_user", "source_report", "actor", "suspended_at", "released_at")
    list_filter = ("suspended_at", "released_at")
    search_fields = ("target_user__username", "actor__username", "reason", "release_reason")
    inlines = [SanctionEvidenceInline]
    readonly_fields = (
        "target_user",
        "source_report",
        "reason",
        "actor",
        "suspended_at",
        "released_at",
        "released_by",
        "release_reason",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SanctionEvidence)
class SanctionEvidenceAdmin(admin.ModelAdmin):
    list_display = ("sanction", "report", "actor", "created_at")
    list_filter = ("created_at",)
    search_fields = ("sanction__target_user__username", "report__detail", "actor__username", "note")
    readonly_fields = ("sanction", "report", "actor", "note", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductModerationAction)
class ProductModerationActionAdmin(admin.ModelAdmin):
    list_display = ("product", "action", "state_changed", "source_report", "actor", "created_at")
    list_filter = ("action", "state_changed", "created_at")
    search_fields = ("product__title", "actor__username", "reason")
    readonly_fields = (
        "product",
        "source_report",
        "action",
        "state_changed",
        "status_before",
        "status_after",
        "moderation_status_before",
        "moderation_status_after",
        "reason",
        "actor",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
