from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction

from apps.core.services import audit_event

from .models import (
    MAX_TRANSFER_AMOUNT,
    MAX_WALLET_ADJUSTMENT_AMOUNT,
    MAX_WALLET_BALANCE,
    Transfer,
    Wallet,
    WalletAdjustment,
)


class TransferError(Exception):
    pass


@transaction.atomic
def transfer_points(*, sender, receiver_id, amount, idempotency_key):
    User = get_user_model()
    if not connection.features.has_select_for_update:
        raise TransferError("이 데이터베이스에서는 행 잠금 기반 포인트 송금을 지원하지 않습니다. PostgreSQL로 실행하세요.")
    if amount <= 0 or amount > MAX_TRANSFER_AMOUNT:
        raise ValidationError("허용되지 않은 송금액입니다.")
    if receiver_id is None:
        raise ValidationError("받는 사용자를 확인할 수 없습니다.")
    if receiver_id == sender.pk:
        raise ValidationError("자기 자신에게는 송금할 수 없습니다.")

    existing = Transfer.objects.filter(sender=sender, idempotency_key=idempotency_key).first()
    if existing:
        if existing.receiver_id != receiver_id or existing.amount != amount:
            raise ValidationError("이미 다른 송금에 사용된 요청 식별자입니다.")
        return existing, False

    users = list(User.objects.select_for_update().filter(pk__in=[sender.pk, receiver_id]).order_by("pk"))
    user_by_id = {user.pk: user for user in users}
    locked_sender = user_by_id.get(sender.pk)
    locked_receiver = user_by_id.get(receiver_id)
    if not locked_sender or not locked_receiver:
        raise TransferError("사용자 데이터에 문제가 있습니다. 관리자에게 문의하세요.")
    if locked_sender.status != "active" or not locked_sender.is_active:
        raise PermissionDenied("정지된 사용자는 송금할 수 없습니다.")
    if locked_receiver.status != "active" or not locked_receiver.is_active:
        raise ValidationError("받는 사용자를 찾을 수 없습니다.")
    wallets = list(Wallet.objects.select_for_update().filter(user__in=[locked_sender, locked_receiver]).order_by("user_id"))
    if len(wallets) != 2:
        raise TransferError("지갑 데이터에 문제가 있습니다. 관리자에게 문의하세요.")
    wallet_by_user_id = {wallet.user_id: wallet for wallet in wallets}
    sender_wallet = wallet_by_user_id[locked_sender.id]
    receiver_wallet = wallet_by_user_id[locked_receiver.id]

    existing = Transfer.objects.filter(sender=locked_sender, idempotency_key=idempotency_key).first()
    if existing:
        if existing.receiver_id != locked_receiver.id or existing.amount != amount:
            raise ValidationError("이미 다른 송금에 사용된 요청 식별자입니다.")
        return existing, False

    if sender_wallet.balance < amount:
        raise TransferError("잔액이 부족합니다.")

    if receiver_wallet.balance + amount > MAX_WALLET_BALANCE:
        raise TransferError("받는 사용자의 지갑 잔액 상한을 초과합니다.")

    sender_wallet.balance -= amount
    receiver_wallet.balance += amount
    sender_wallet.save(update_fields=["balance", "updated_at"])
    receiver_wallet.save(update_fields=["balance", "updated_at"])

    transfer = Transfer.objects.create(
        sender=locked_sender,
        receiver=locked_receiver,
        amount=amount,
        idempotency_key=idempotency_key,
        sender_balance_after=sender_wallet.balance,
        receiver_balance_after=receiver_wallet.balance,
    )
    return transfer, True


def _can_adjust_wallet(actor):
    if actor is None:
        return False
    if not getattr(actor, "is_authenticated", False):
        return False
    if not actor.is_active:
        return False
    if not actor.is_staff:
        return False
    return actor.has_perm("wallets.add_walletadjustment")


@transaction.atomic
def adjust_wallet(*, user, adjustment_type, amount, reason, actor, idempotency_key, request=None):
    if not connection.features.has_select_for_update:
        raise TransferError("이 데이터베이스에서는 안전한 지갑 조정을 지원하지 않습니다. PostgreSQL로 실행하세요.")
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("지갑 조정 권한이 필요합니다.")
    actor = type(actor).objects.select_for_update().get(pk=actor.pk)
    if not _can_adjust_wallet(actor):
        raise PermissionDenied("지갑 조정 권한이 필요합니다.")
    if actor.pk == user.pk:
        raise PermissionDenied("자기 자신의 지갑은 조정할 수 없습니다.")
    if amount <= 0 or amount > MAX_WALLET_ADJUSTMENT_AMOUNT:
        raise ValidationError("허용되지 않은 조정 포인트입니다.")
    if adjustment_type not in WalletAdjustment.Type.values:
        raise ValidationError("허용되지 않은 조정 유형입니다.")
    reason = reason.strip()
    if not reason:
        raise ValidationError("조정 사유를 입력해야 합니다.")

    existing = WalletAdjustment.objects.filter(actor=actor, idempotency_key=idempotency_key).first()
    if existing:
        if (
            existing.user_id != user.id
            or existing.adjustment_type != adjustment_type
            or existing.amount != amount
            or existing.reason != reason
        ):
            raise ValidationError("이미 다른 지갑 조정 요청에 사용된 요청 키입니다.")
        return existing, False

    wallet = Wallet.objects.select_for_update().select_related("user").get(user=user)
    if adjustment_type == WalletAdjustment.Type.DEBIT:
        if wallet.balance < amount:
            raise TransferError("차감할 포인트보다 잔액이 적습니다.")
        wallet.balance -= amount
    else:
        if wallet.balance + amount > MAX_WALLET_BALANCE:
            raise TransferError("지갑 잔액 상한을 초과합니다.")
        wallet.balance += amount
    wallet.save(update_fields=["balance", "updated_at"])

    try:
        adjustment = WalletAdjustment.objects.create(
            user=wallet.user,
            adjustment_type=adjustment_type,
            amount=amount,
            reason=reason,
            idempotency_key=idempotency_key,
            actor=actor,
            balance_after=wallet.balance,
        )
    except IntegrityError as exc:
        raise ValidationError("중복된 지갑 조정 요청입니다.") from exc
    if request is not None:
        audit_event(
            request,
            "wallet.adjustment",
            target=str(adjustment.public_id),
            metadata={
                "user": str(wallet.user.public_id),
                "type": adjustment.adjustment_type,
                "amount": adjustment.amount,
                "balance_after": adjustment.balance_after,
            },
        )
    return adjustment, True
