import uuid
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.crypto import get_random_string

from apps.core.services import audit_event
from apps.wallets.models import MAX_WALLET_ADJUSTMENT_AMOUNT, Wallet, WalletAdjustment


DEMO_BALANCE = 50_000


class Command(BaseCommand):
    help = "Create demo users and seed demo-only point balances."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Reset existing demo users' passwords and balances. Development only.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo는 개발 환경에서만 사용할 수 있습니다.")

        User = get_user_model()
        reset = options["reset"]
        operator = self._get_or_create_operator(User, reset)
        users = [
            ("demo_seller", "seller@example.test"),
            ("demo_buyer", "buyer@example.test"),
        ]
        for username, email in users:
            password = self._strong_demo_password()
            user, created = User.objects.get_or_create(username=username, defaults={"email": email})
            if created or reset:
                user.set_password(password)
                user.save(update_fields=["password"])
            self._ensure_demo_balance(user, operator, reset=reset)
            if created or reset:
                self.stdout.write(self.style.SUCCESS(f"{username}: {DEMO_BALANCE}P, password={password}"))
            else:
                self.stdout.write(f"{username}: already exists, unchanged")

    def _strong_demo_password(self):
        return f"Demo-{get_random_string(18)}Aa1!"

    def _get_or_create_operator(self, User, reset):
        password = self._strong_demo_password()
        operator, created = User.objects.get_or_create(
            username="demo_point_operator",
            defaults={"email": "point-operator@example.test", "is_staff": True},
        )
        if created or reset:
            operator.is_staff = True
            operator.set_password(password)
            operator.save(update_fields=["is_staff", "password"])
            self.stdout.write(self.style.SUCCESS(f"demo_point_operator: password={password}"))
        Wallet.objects.get_or_create(user=operator, defaults={"balance": 0})
        return operator

    def _ensure_demo_balance(self, user, operator, *, reset):
        key = uuid.uuid5(uuid.NAMESPACE_URL, f"tiny-secure-market:seed-demo:{user.username}:{DEMO_BALANCE}")
        with transaction.atomic():
            wallet, _ = Wallet.objects.select_for_update().get_or_create(user=user, defaults={"balance": 0})
            existing = WalletAdjustment.objects.filter(actor=operator, idempotency_key=key).first()
            if existing:
                if reset:
                    self._reset_demo_balance(user, operator, wallet)
                return
            if wallet.balance not in {0, DEMO_BALANCE}:
                raise CommandError(
                    f"{user.username} wallet balance is {wallet.balance}; refusing to guess demo ledger correction."
                )
            if wallet.balance == 0:
                wallet.balance = DEMO_BALANCE
                wallet.save(update_fields=["balance", "updated_at"])
            adjustment = WalletAdjustment.objects.create(
                user=user,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=DEMO_BALANCE,
                reason="seed_demo initial demo points",
                idempotency_key=key,
                actor=operator,
                balance_after=DEMO_BALANCE,
            )
            audit_event(
                SimpleNamespace(user=operator, META={"REMOTE_ADDR": "127.0.0.1"}),
                "wallet.adjustment.seed_demo",
                target=str(adjustment.public_id),
                metadata={"user": str(user.public_id), "amount": DEMO_BALANCE},
            )

    def _reset_demo_balance(self, user, operator, wallet):
        if wallet.balance == DEMO_BALANCE:
            return
        delta = DEMO_BALANCE - wallet.balance
        if abs(delta) > MAX_WALLET_ADJUSTMENT_AMOUNT:
            raise CommandError(
                f"{user.username} wallet reset delta is {abs(delta)}P, which exceeds the single adjustment limit. "
                "Use a clean demo database or reset the demo wallet manually after preserving evidence."
            )
        adjustment_type = WalletAdjustment.Type.CREDIT if delta > 0 else WalletAdjustment.Type.DEBIT
        adjustment = WalletAdjustment.objects.create(
            user=user,
            adjustment_type=adjustment_type,
            amount=abs(delta),
            reason="seed_demo reset to demo balance",
            idempotency_key=uuid.uuid4(),
            actor=operator,
            balance_after=DEMO_BALANCE,
        )
        wallet.balance = DEMO_BALANCE
        wallet.save(update_fields=["balance", "updated_at"])
        audit_event(
            SimpleNamespace(user=operator, META={"REMOTE_ADDR": "127.0.0.1"}),
            "wallet.adjustment.seed_demo_reset",
            target=str(adjustment.public_id),
            metadata={"user": str(user.public_id), "delta": delta, "balance_after": DEMO_BALANCE},
        )
