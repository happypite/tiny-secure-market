from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Report(models.Model):
    class Reason(models.TextChoices):
        FRAUD = "fraud", "사기 의심"
        ABUSE = "abuse", "욕설/괴롭힘"
        PROHIBITED = "prohibited", "금지 상품"
        SPAM = "spam", "스팸"
        OTHER = "other", "기타"

    class Status(models.TextChoices):
        OPEN = "open", "접수"
        REVIEWING = "reviewing", "검토중"
        RESOLVED = "resolved", "처리완료"
        REJECTED = "rejected", "반려"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reports")
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reports_against_user",
    )
    target_product = models.ForeignKey(
        "products.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reports",
    )
    target_message = models.ForeignKey(
        "messaging.Message",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reports",
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    detail = models.TextField(max_length=1000, blank=True)
    target_snapshot = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    resolution_summary = models.TextField(max_length=1000, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="processed_reports",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["reporter", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(target_user__isnull=False, target_product__isnull=True, target_message__isnull=True)
                    | models.Q(target_user__isnull=True, target_product__isnull=False, target_message__isnull=True)
                    | models.Q(target_user__isnull=True, target_product__isnull=True, target_message__isnull=False)
                ),
                name="exactly_one_report_target",
            ),
            models.UniqueConstraint(
                fields=["reporter", "target_user"],
                condition=models.Q(target_user__isnull=False, status__in=["open", "reviewing"]),
                name="unique_open_reporter_target_user",
            ),
            models.UniqueConstraint(
                fields=["reporter", "target_product"],
                condition=models.Q(target_product__isnull=False, status__in=["open", "reviewing"]),
                name="unique_open_reporter_target_product",
            ),
            models.UniqueConstraint(
                fields=["reporter", "target_message"],
                condition=models.Q(target_message__isnull=False),
                name="unique_reporter_target_message",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="open",
                        processed_by__isnull=True,
                        processed_at__isnull=True,
                        resolution_summary="",
                    )
                    | models.Q(
                        status="reviewing",
                        processed_by__isnull=False,
                        processed_at__isnull=True,
                        resolution_summary="",
                    )
                    | models.Q(
                        status__in=["resolved", "rejected"],
                        processed_at__isnull=False,
                        processed_by__isnull=False,
                    )
                    & ~models.Q(
                        resolution_summary="",
                    )
                ),
                name="report_processing_fields_consistent",
            ),
        ]

    def clean(self):
        targets = [self.target_user_id, self.target_product_id, self.target_message_id]
        if sum(1 for target in targets if target) != 1:
            raise ValidationError("신고 대상은 사용자, 상품, 메시지 중 하나만 선택해야 합니다.")

    def __str__(self):
        return f"{self.reporter} report {self.reason}"


class ReportAction(models.Model):
    report = models.ForeignKey(Report, on_delete=models.PROTECT, related_name="actions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="report_actions")
    from_status = models.CharField(max_length=20, choices=Report.Status.choices)
    to_status = models.CharField(max_length=20, choices=Report.Status.choices)
    note = models.TextField(max_length=1000, blank=True)
    user_visible_result = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["report", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(from_status=models.F("to_status")),
                name="report_action_status_changed",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(from_status=Report.Status.OPEN, to_status=Report.Status.REVIEWING)
                    | models.Q(from_status=Report.Status.OPEN, to_status=Report.Status.REJECTED)
                    | models.Q(from_status=Report.Status.REVIEWING, to_status=Report.Status.RESOLVED)
                    | models.Q(from_status=Report.Status.REVIEWING, to_status=Report.Status.REJECTED)
                ),
                name="report_action_allowed_transition",
            ),
        ]

    def __str__(self):
        return f"{self.report_id}: {self.from_status} -> {self.to_status}"


class UserSanction(models.Model):
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sanctions",
    )
    source_report = models.ForeignKey(Report, on_delete=models.PROTECT, related_name="user_sanctions")
    reason = models.CharField(max_length=255)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_user_sanctions",
    )
    suspended_at = models.DateTimeField()
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="released_user_sanctions",
    )
    release_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-suspended_at", "-id"]
        indexes = [
            models.Index(fields=["target_user", "suspended_at"]),
            models.Index(fields=["source_report", "suspended_at"]),
            models.Index(fields=["actor", "suspended_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["target_user"],
                condition=models.Q(released_at__isnull=True),
                name="one_active_sanction_per_user",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(released_at__isnull=True, released_by__isnull=True, release_reason="")
                    | (
                        models.Q(released_at__isnull=False, released_by__isnull=False)
                        & ~models.Q(release_reason="")
                    )
                ),
                name="user_sanction_release_fields_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(released_at__isnull=True)
                    | models.Q(released_at__gte=models.F("suspended_at"))
                ),
                name="user_sanction_release_after_suspend",
            ),
        ]

    def __str__(self):
        return f"{self.target_user} suspended by report {self.source_report_id}"


class SanctionEvidence(models.Model):
    sanction = models.ForeignKey(
        UserSanction,
        on_delete=models.PROTECT,
        related_name="evidences",
    )
    report = models.ForeignKey(
        Report,
        on_delete=models.PROTECT,
        related_name="sanction_evidences",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_sanction_evidences",
    )
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["sanction", "created_at"]),
            models.Index(fields=["report", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["sanction", "report"], name="unique_sanction_report_evidence"),
            models.UniqueConstraint(fields=["report"], name="unique_report_sanction_evidence"),
        ]

    def __str__(self):
        return f"sanction {self.sanction_id} evidence report {self.report_id}"


class ProductModerationAction(models.Model):
    class Action(models.TextChoices):
        HIDE = "hide", "숨김"
        SHOW = "show", "공개"

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="moderation_actions",
    )
    source_report = models.ForeignKey(
        Report,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="product_moderation_actions",
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    state_changed = models.BooleanField(default=True)
    status_before = models.CharField(max_length=20, blank=True)
    status_after = models.CharField(max_length=20, blank=True)
    moderation_status_before = models.CharField(max_length=20, blank=True)
    moderation_status_after = models.CharField(max_length=20, blank=True)
    reason = models.CharField(max_length=255, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="product_moderation_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["product", "created_at"]),
            models.Index(fields=["source_report", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
        ]

    def __str__(self):
        return f"{self.product_id} {self.action}"
