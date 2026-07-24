from django import forms

from .services import active_reports_for_user
from .models import Report


class ReportForm(forms.Form):
    reason = forms.ChoiceField(choices=Report.Reason.choices)
    detail = forms.CharField(
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def clean(self):
        cleaned_data = super().clean()
        reason = cleaned_data.get("reason")
        detail = (cleaned_data.get("detail") or "").strip()
        if reason in {Report.Reason.FRAUD, Report.Reason.ABUSE, Report.Reason.OTHER} and len(detail) < 20:
            self.add_error("detail", "이 신고 사유는 상황을 확인할 수 있도록 상세 내용을 20자 이상 입력하세요.")
        cleaned_data["detail"] = detail
        return cleaned_data


class SourceReportChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        target_type = "사용자 신고"
        target_label = getattr(obj.target_user, "username", "")
        if obj.target_product_id:
            target_type = "상품 신고"
            target_label = obj.target_product.title
        elif obj.target_message_id:
            target_type = "메시지 신고"
            target_label = f"{obj.target_message.sender.username}의 메시지"
        return (
            f"#{obj.id} {obj.get_reason_display()} · {target_type} · "
            f"{target_label} · {obj.get_status_display()} · {obj.created_at:%Y-%m-%d %H:%M}"
        )


class ModeratorBlockUserForm(forms.Form):
    source_report = SourceReportChoiceField(
        label="정지 근거 신고",
        queryset=Report.objects.none(),
        empty_label=None,
    )
    reason = forms.CharField(
        label="정지 사유",
        max_length=255,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "maxlength": 255,
                "placeholder": "신고 검토 결과와 정지 사유를 입력하세요.",
            }
        ),
    )

    def __init__(self, *args, target_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if target_user is not None:
            self.fields["source_report"].queryset = active_reports_for_user(target_user).select_related(
                "reporter",
                "target_user",
                "target_product",
                "target_message",
                "target_message__sender",
            ).order_by("created_at", "id")


class ModeratorActivateUserForm(forms.Form):
    release_reason = forms.CharField(
        label="제재 해제 사유",
        max_length=255,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "maxlength": 255,
                "placeholder": "증거 재검토 결과, 정책 위반 미확인 등 해제 사유를 입력하세요.",
            }
        ),
    )
