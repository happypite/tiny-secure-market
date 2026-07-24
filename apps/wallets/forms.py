import uuid

from django import forms
from django.contrib.auth import get_user_model

from .models import MAX_TRANSFER_AMOUNT


class TransferForm(forms.Form):
    receiver = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        to_field_name="public_id",
        label="받는 사용자",
        empty_label="플랫폼 사용자를 선택하세요",
    )
    amount = forms.IntegerField(
        min_value=1,
        max_value=MAX_TRANSFER_AMOUNT,
        label="송금 포인트",
        widget=forms.NumberInput(attrs={"min": 1, "max": MAX_TRANSFER_AMOUNT, "inputmode": "numeric"}),
    )
    current_password = forms.CharField(
        label="비밀번호",
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "계정 비밀번호를 입력하세요",
            }
        ),
    )
    idempotency_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        self.fields["receiver"].queryset = User.objects.filter(
            status=User.Status.ACTIVE,
            is_active=True,
        ).exclude(pk=user.pk).order_by("username")
        if not self.is_bound:
            self.fields["idempotency_key"].initial = uuid.uuid4()
