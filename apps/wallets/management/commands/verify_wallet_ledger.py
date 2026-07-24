from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.wallets.models import MAX_TRANSFER_AMOUNT, MAX_WALLET_BALANCE, Transfer, Wallet, WalletAdjustment


@dataclass(frozen=True)
class LedgerEvent:
    created_at: object
    pk: int
    kind: str
    obj: object


class Command(BaseCommand):
    help = "Verify wallet balances against Transfer and WalletAdjustment ledgers."

    def handle(self, *args, **options):
        errors = []
        User = get_user_model()
        wallet_by_user = {wallet.user_id: wallet for wallet in Wallet.objects.select_related("user")}
        balances = {user_id: 0 for user_id in User.objects.values_list("id", flat=True)}

        for user_id in balances:
            if user_id not in wallet_by_user:
                errors.append(f"user {user_id} has no wallet")

        events = [
            LedgerEvent(transfer.created_at, transfer.pk, "transfer", transfer)
            for transfer in Transfer.objects.select_related("sender", "receiver").order_by("created_at", "id")
        ]
        events.extend(
            LedgerEvent(adjustment.created_at, adjustment.pk, "adjustment", adjustment)
            for adjustment in WalletAdjustment.objects.select_related("user", "actor").order_by("created_at", "id")
        )

        for event in sorted(events, key=lambda item: (item.created_at, item.pk, item.kind)):
            if event.kind == "transfer":
                self._apply_transfer(event.obj, balances, wallet_by_user, errors)
            else:
                self._apply_adjustment(event.obj, balances, wallet_by_user, errors)

        for user_id, wallet in wallet_by_user.items():
            expected = balances.get(user_id, 0)
            if wallet.balance != expected:
                errors.append(f"wallet {wallet.pk} user {user_id} balance {wallet.balance} != ledger {expected}")
            if wallet.balance > MAX_WALLET_BALANCE:
                errors.append(f"wallet {wallet.pk} exceeds max balance")

        if errors:
            for error in errors:
                self.stderr.write(error)
            raise CommandError(f"wallet ledger verification failed with {len(errors)} issue(s)")

        self.stdout.write(self.style.SUCCESS("Wallet ledger verification passed."))

    def _apply_transfer(self, transfer, balances, wallet_by_user, errors):
        if transfer.sender_id not in wallet_by_user:
            errors.append(f"transfer {transfer.pk} sender wallet is missing")
            return
        if transfer.receiver_id not in wallet_by_user:
            errors.append(f"transfer {transfer.pk} receiver wallet is missing")
            return
        if transfer.amount <= 0 or transfer.amount > MAX_TRANSFER_AMOUNT:
            errors.append(f"transfer {transfer.pk} has invalid amount {transfer.amount}")
            return

        sender_balance = balances.get(transfer.sender_id, 0)
        receiver_balance = balances.get(transfer.receiver_id, 0)
        if sender_balance < transfer.amount:
            errors.append(f"transfer {transfer.pk} overspends sender ledger balance")
        sender_balance -= transfer.amount
        receiver_balance += transfer.amount
        balances[transfer.sender_id] = sender_balance
        balances[transfer.receiver_id] = receiver_balance

        if transfer.sender_balance_after is None or transfer.receiver_balance_after is None:
            errors.append(f"transfer {transfer.pk} has legacy unknown balance snapshot")
            return
        if transfer.sender_balance_after != sender_balance:
            errors.append(f"transfer {transfer.pk} sender snapshot mismatch")
        if transfer.receiver_balance_after != receiver_balance:
            errors.append(f"transfer {transfer.pk} receiver snapshot mismatch")
        if sender_balance > MAX_WALLET_BALANCE or receiver_balance > MAX_WALLET_BALANCE:
            errors.append(f"transfer {transfer.pk} creates balance above max")

    def _apply_adjustment(self, adjustment, balances, wallet_by_user, errors):
        if adjustment.user_id not in wallet_by_user:
            errors.append(f"adjustment {adjustment.pk} target wallet is missing")
            return
        if adjustment.actor_id == adjustment.user_id:
            errors.append(f"adjustment {adjustment.pk} is a self adjustment")

        balance = balances.get(adjustment.user_id, 0)
        if adjustment.adjustment_type == WalletAdjustment.Type.DEBIT:
            if balance < adjustment.amount:
                errors.append(f"adjustment {adjustment.pk} overdraws target ledger balance")
            balance -= adjustment.amount
        elif adjustment.adjustment_type == WalletAdjustment.Type.CREDIT:
            balance += adjustment.amount
        else:
            errors.append(f"adjustment {adjustment.pk} has invalid type {adjustment.adjustment_type}")
            return

        balances[adjustment.user_id] = balance
        if adjustment.balance_after != balance:
            errors.append(f"adjustment {adjustment.pk} balance snapshot mismatch")
        if balance > MAX_WALLET_BALANCE:
            errors.append(f"adjustment {adjustment.pk} creates balance above max")
