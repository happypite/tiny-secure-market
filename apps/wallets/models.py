import uuid

from django.conf import settings
from django.db import models


MAX_TRANSFER_AMOUNT = 1_000_000
MAX_WALLET_ADJUSTMENT_AMOUNT = 10_000_000
MAX_WALLET_BALANCE = 1_000_000_000


class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    balance = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                check=models.Q(balance__lte=MAX_WALLET_BALANCE),
                name="valid_wallet_balance",
            ),
        ]

    def __str__(self):
        return f"{self.user} wallet"


class Transfer(models.Model):
    class Status(models.TextChoices):
        SUCCEEDED = "succeeded", "성공"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_transfers")
    receiver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_transfers")
    amount = models.PositiveBigIntegerField()
    idempotency_key = models.UUIDField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUCCEEDED)
    sender_balance_after = models.PositiveBigIntegerField(null=True, blank=True)
    receiver_balance_after = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["sender", "idempotency_key"], name="unique_sender_transfer_request"),
            models.CheckConstraint(
                check=models.Q(amount__gt=0) & models.Q(amount__lte=MAX_TRANSFER_AMOUNT),
                name="valid_transfer_amount",
            ),
            models.CheckConstraint(check=~models.Q(sender=models.F("receiver")), name="prevent_self_transfer"),
            models.CheckConstraint(
                check=(
                    models.Q(sender_balance_after__isnull=True, receiver_balance_after__isnull=True)
                    | models.Q(sender_balance_after__isnull=False, receiver_balance_after__isnull=False)
                ),
                name="transfer_balance_snapshots_consistent",
            ),
            models.CheckConstraint(
                check=models.Q(sender_balance_after__isnull=True)
                | models.Q(sender_balance_after__lte=MAX_WALLET_BALANCE),
                name="valid_sender_balance_snapshot",
            ),
            models.CheckConstraint(
                check=models.Q(receiver_balance_after__isnull=True)
                | models.Q(receiver_balance_after__lte=MAX_WALLET_BALANCE),
                name="valid_receiver_balance_snapshot",
            ),
        ]
        indexes = [
            models.Index(fields=["sender", "created_at"]),
            models.Index(fields=["receiver", "created_at"]),
        ]

    def __str__(self):
        return f"{self.sender} -> {self.receiver}: {self.amount}"


class WalletAdjustment(models.Model):
    class Type(models.TextChoices):
        CREDIT = "credit", "지급"
        DEBIT = "debit", "차감"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="wallet_adjustments")
    adjustment_type = models.CharField(max_length=20, choices=Type.choices)
    amount = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=255)
    idempotency_key = models.UUIDField(default=uuid.uuid4)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wallet_adjustments_created",
    )
    balance_after = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                check=models.Q(amount__gt=0) & models.Q(amount__lte=MAX_WALLET_ADJUSTMENT_AMOUNT),
                name="valid_wallet_adjustment_amount",
            ),
            models.UniqueConstraint(
                fields=["actor", "idempotency_key"],
                name="unique_actor_wallet_adjustment_request",
            ),
            models.CheckConstraint(check=~models.Q(actor=models.F("user")), name="prevent_self_wallet_adjustment"),
            models.CheckConstraint(
                check=models.Q(balance_after__lte=MAX_WALLET_BALANCE),
                name="valid_wallet_adjustment_balance_snapshot",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
        ]

    def __str__(self):
        return f"{self.user} {self.adjustment_type} {self.amount}"
