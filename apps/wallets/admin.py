import uuid

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.shortcuts import redirect

from apps.core.ratelimit import clear_rate_limit, hit_rate_limit, is_rate_limited

from .models import MAX_WALLET_ADJUSTMENT_AMOUNT, MAX_WALLET_BALANCE, Transfer, Wallet, WalletAdjustment
from .services import TransferError, adjust_wallet


def _validation_message(exc):
    messages = getattr(exc, "messages", None)
    if messages:
        return messages[0]
    return str(exc)


def _wallet_admin_password_limit(request):
    ip = request.META.get("REMOTE_ADDR", "")
    return {
        "scope": "wallet_adjustment_password",
        "limit": 5,
        "window_seconds": 1800,
        "identity": f"{request.user.pk}:{ip}",
    }


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("user", "balance", "updated_at")
    search_fields = ("user__username",)
    readonly_fields = ("user", "balance", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Transfer)
class TransferAdmin(admin.ModelAdmin):
    list_display = ("sender", "receiver", "amount", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("sender__username", "receiver__username")
    readonly_fields = ("public_id", "sender", "receiver", "amount", "idempotency_key", "status", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WalletAdjustmentForm(forms.ModelForm):
    idempotency_key = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    current_password = forms.CharField(
        label="현재 비밀번호",
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    class Meta:
        model = WalletAdjustment
        fields = ("user", "adjustment_type", "amount", "reason", "idempotency_key")

    def clean(self):
        cleaned_data = super().clean()
        if not connection.features.has_select_for_update:
            raise forms.ValidationError("포인트 조정은 PostgreSQL 행 잠금이 있는 환경에서만 가능합니다.")
        user = cleaned_data.get("user")
        amount = cleaned_data.get("amount")
        adjustment_type = cleaned_data.get("adjustment_type")
        if amount and amount > MAX_WALLET_ADJUSTMENT_AMOUNT:
            raise forms.ValidationError("조정 포인트가 관리자 단일 조정 한도를 초과합니다.")
        if user and amount and adjustment_type:
            try:
                balance = user.wallet.balance
            except Wallet.DoesNotExist:
                raise forms.ValidationError("대상 사용자의 지갑 데이터가 없습니다.")
            if adjustment_type == WalletAdjustment.Type.DEBIT and balance < amount:
                raise forms.ValidationError("차감할 포인트보다 잔액이 적습니다.")
            if adjustment_type == WalletAdjustment.Type.CREDIT and balance + amount > MAX_WALLET_BALANCE:
                raise forms.ValidationError("조정 후 지갑 잔액이 허용 상한을 초과합니다.")
        return cleaned_data


@admin.register(WalletAdjustment)
class WalletAdjustmentAdmin(admin.ModelAdmin):
    form = WalletAdjustmentForm
    list_display = ("user", "adjustment_type", "amount", "actor", "balance_after", "created_at")
    list_filter = ("adjustment_type", "created_at")
    search_fields = ("user__username", "actor__username", "reason")
    readonly_fields = ("public_id", "actor", "balance_after", "created_at")
    fields = (
        "public_id",
        "user",
        "adjustment_type",
        "amount",
        "reason",
        "idempotency_key",
        "current_password",
        "actor",
        "balance_after",
        "created_at",
    )

    def get_form(self, request, obj=None, **kwargs):
        base_form = super().get_form(request, obj, **kwargs)

        class RequestWalletAdjustmentForm(base_form):
            def clean(inner_self):
                cleaned_data = super().clean()
                password_limit = _wallet_admin_password_limit(request)
                if is_rate_limited(request, **password_limit):
                    raise forms.ValidationError("현재 비밀번호 확인 시도가 너무 많습니다. 잠시 후 다시 시도하세요.")
                if not request.user.check_password(cleaned_data.get("current_password", "")):
                    hit_rate_limit(request, **password_limit)
                    raise forms.ValidationError("현재 비밀번호가 올바르지 않습니다.")
                clear_rate_limit(
                    request,
                    scope=password_limit["scope"],
                    window_seconds=password_limit["window_seconds"],
                    identity=password_limit["identity"],
                )
                target_user = cleaned_data.get("user")
                if target_user and target_user.pk == request.user.pk:
                    raise forms.ValidationError("자기 자신의 지갑은 조정할 수 없습니다.")
                return cleaned_data

        return RequestWalletAdjustmentForm

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValidationError as exc:
            if request.method == "POST" and object_id is None:
                form_class = self.get_form(request)
                form = form_class(request.POST, request.FILES)
                form.is_valid()
                form.add_error(None, _validation_message(exc))
                return self._render_add_form_with_errors(request, form, form_url=form_url, extra_context=extra_context)
            self.message_user(request, _validation_message(exc), level=messages.ERROR)
            return redirect(request.path)

    def _render_add_form_with_errors(self, request, form, *, form_url="", extra_context=None):
        fieldsets = self.get_fieldsets(request, None)
        admin_form = helpers.AdminForm(
            form,
            list(fieldsets),
            self.get_prepopulated_fields(request, None),
            self.get_readonly_fields(request, None),
            model_admin=self,
        )
        context = {
            **self.admin_site.each_context(request),
            "title": f"{self.opts.verbose_name} 추가",
            "subtitle": None,
            "adminform": admin_form,
            "object_id": None,
            "original": None,
            "is_popup": False,
            "to_field": None,
            "media": self.media + admin_form.media,
            "inline_admin_formsets": [],
            "errors": helpers.AdminErrorList(form, []),
            "preserved_filters": self.get_preserved_filters(request),
        }
        context.update(extra_context or {})
        return self.render_change_form(request, context, add=True, change=False, obj=None, form_url=form_url)

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError("포인트 조정 원장은 수정할 수 없습니다.")
        try:
            adjustment, _created = adjust_wallet(
                user=obj.user,
                adjustment_type=obj.adjustment_type,
                amount=obj.amount,
                reason=obj.reason,
                actor=request.user,
                idempotency_key=obj.idempotency_key,
                request=request,
            )
        except (PermissionDenied, TransferError, ValidationError) as exc:
            raise ValidationError(_validation_message(exc))
        obj.pk = adjustment.pk
        obj.public_id = adjustment.public_id
        obj.actor = adjustment.actor
        obj.balance_after = adjustment.balance_after
        obj.created_at = adjustment.created_at

    def has_change_permission(self, request, obj=None):
        if obj is not None:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False
