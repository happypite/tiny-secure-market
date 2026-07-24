import uuid
from io import StringIO
from threading import Barrier, Thread
from unittest import skipIf, skipUnless
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from .admin import TransferAdmin, WalletAdjustmentAdmin, WalletAdmin
from .models import MAX_WALLET_ADJUSTMENT_AMOUNT, MAX_WALLET_BALANCE, Transfer, Wallet, WalletAdjustment
from .services import TransferError, adjust_wallet, transfer_points


class WalletTransferServiceContractTests(TestCase):
    def test_transfer_service_rejects_username_based_target_contract(self):
        sender = User.objects.create_user(username="sendercontract", password="StrongPass123!")
        receiver = User.objects.create_user(username="receivercontract", password="StrongPass123!")

        with self.assertRaises(TypeError):
            transfer_points(
                sender=sender,
                receiver_username=receiver.username,
                amount=1000,
                idempotency_key=uuid.uuid4(),
            )


@skipUnless(connection.features.has_select_for_update, "transfer success tests require row locking")
class WalletTransferTests(TestCase):
    def setUp(self):
        self.sender = User.objects.create_user(username="sender", password="StrongPass123!")
        self.receiver = User.objects.create_user(username="receiver", password="StrongPass123!")
        self.sender.wallet.balance = 10000
        self.sender.wallet.save(update_fields=["balance"])

    def test_transfer_is_idempotent(self):
        key = uuid.uuid4()

        first, first_created = transfer_points(
            sender=self.sender,
            receiver_id=self.receiver.pk,
            amount=1500,
            idempotency_key=key,
        )
        second, second_created = transfer_points(
            sender=self.sender,
            receiver_id=self.receiver.pk,
            amount=1500,
            idempotency_key=key,
        )

        self.sender.wallet.refresh_from_db()
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(first.id, second.id)
        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(Transfer.objects.count(), 1)
        self.assertEqual(self.sender.wallet.balance, 8500)
        self.assertEqual(self.receiver.wallet.balance, 1500)
        self.assertEqual(first.sender_balance_after, 8500)
        self.assertEqual(first.receiver_balance_after, 1500)

    def test_same_idempotency_key_with_different_content_is_rejected(self):
        key = uuid.uuid4()
        other = User.objects.create_user(username="other", password="StrongPass123!")

        transfer_points(
            sender=self.sender,
            receiver_id=self.receiver.pk,
            amount=1500,
            idempotency_key=key,
        )

        with self.assertRaises(ValidationError):
            transfer_points(
                sender=self.sender,
                receiver_id=other.pk,
                amount=1500,
                idempotency_key=key,
            )
        with self.assertRaises(ValidationError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.receiver.pk,
                amount=2000,
                idempotency_key=key,
            )

    def test_idempotent_replay_returns_existing_transfer_after_receiver_suspended(self):
        key = uuid.uuid4()
        transfer_points(
            sender=self.sender,
            receiver_id=self.receiver.pk,
            amount=1500,
            idempotency_key=key,
        )
        self.receiver.status = User.Status.SUSPENDED
        self.receiver.save(update_fields=["status"])

        transfer, created = transfer_points(
            sender=self.sender,
            receiver_id=self.receiver.pk,
            amount=1500,
            idempotency_key=key,
        )

        self.assertFalse(created)
        self.assertEqual(transfer.amount, 1500)
        self.assertEqual(Transfer.objects.count(), 1)

    def test_transfer_rejects_insufficient_balance_and_self_transfer(self):
        with self.assertRaises(TransferError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.receiver.pk,
                amount=20000,
                idempotency_key=uuid.uuid4(),
            )

        with self.assertRaises(ValidationError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.sender.pk,
                amount=1,
                idempotency_key=uuid.uuid4(),
            )

    def test_transfer_uses_receiver_id_as_immutable_target(self):
        original_receiver_id = self.receiver.pk
        self.receiver.username = "renamed"
        self.receiver.save(update_fields=["username"])

        transfer, created = transfer_points(
            sender=self.sender,
            receiver_id=original_receiver_id,
            amount=1000,
            idempotency_key=uuid.uuid4(),
        )

        self.assertTrue(created)
        self.assertEqual(transfer.receiver_id, original_receiver_id)
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.receiver.wallet.balance, 1000)

    def test_transfer_rejects_amount_over_service_limit(self):
        with self.assertRaises(ValidationError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.receiver.pk,
                amount=1_000_001,
                idempotency_key=uuid.uuid4(),
            )

    def test_wallet_and_transfer_admin_are_not_deletable(self):
        self.assertFalse(WalletAdmin(Wallet, None).has_delete_permission(None))
        self.assertFalse(TransferAdmin(Transfer, None).has_delete_permission(None))
        self.assertFalse(WalletAdjustmentAdmin(WalletAdjustment, None).has_delete_permission(None))

    def test_transfer_fails_when_wallet_is_missing(self):
        self.receiver.wallet.delete()

        with self.assertRaises(TransferError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.receiver.pk,
                amount=1,
                idempotency_key=uuid.uuid4(),
            )

    def test_wallet_dashboard_does_not_recreate_missing_wallet(self):
        self.receiver.wallet.delete()
        self.client.force_login(self.receiver)

        response = self.client.get(reverse("wallet_dashboard"))

        self.assertEqual(response.status_code, 500)
        self.assertFalse(Wallet.objects.filter(user=self.receiver).exists())

    def test_transfer_view_requires_current_password(self):
        self.client.force_login(self.sender)

        response = self.client.post(
            reverse("transfer_create"),
            data={
                "receiver": str(self.receiver.public_id),
                "amount": 1000,
                "current_password": "WrongPass123!",
                "idempotency_key": uuid.uuid4(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "비밀번호가 올바르지 않습니다.")
        self.assertEqual(Transfer.objects.count(), 0)
        self.sender.wallet.refresh_from_db()
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.sender.wallet.balance, 10000)
        self.assertEqual(self.receiver.wallet.balance, 0)

    def test_transfer_form_lists_only_active_platform_users(self):
        suspended = User.objects.create_user(username="suspended", password="StrongPass123!")
        suspended.status = User.Status.SUSPENDED
        suspended.save(update_fields=["status"])
        self.client.force_login(self.sender)

        response = self.client.get(reverse("transfer_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.receiver.username)
        self.assertContains(response, str(self.receiver.public_id))
        self.assertNotContains(response, str(self.sender.public_id))
        self.assertNotContains(response, str(suspended.public_id))
        self.assertContains(response, ">비밀번호<", html=False)

    def test_transfer_view_accepts_current_password(self):
        self.client.force_login(self.sender)

        response = self.client.post(
            reverse("transfer_create"),
            data={
                "receiver": str(self.receiver.public_id),
                "amount": 1000,
                "current_password": "StrongPass123!",
                "idempotency_key": uuid.uuid4(),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("wallet_dashboard"))
        self.assertEqual(Transfer.objects.count(), 1)

    def test_admin_wallet_adjustment_credit_and_debit_are_ledgered(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        request = RequestFactory().post("/admin/wallets/walletadjustment/add/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        credit, credit_created = adjust_wallet(
            user=self.receiver,
            adjustment_type=WalletAdjustment.Type.CREDIT,
            amount=3000,
            reason="테스트 지급",
            actor=admin_user,
            idempotency_key=uuid.uuid4(),
            request=request,
        )
        debit, debit_created = adjust_wallet(
            user=self.receiver,
            adjustment_type=WalletAdjustment.Type.DEBIT,
            amount=1000,
            reason="테스트 차감",
            actor=admin_user,
            idempotency_key=uuid.uuid4(),
            request=request,
        )

        self.receiver.wallet.refresh_from_db()
        self.assertTrue(credit_created)
        self.assertTrue(debit_created)
        self.assertEqual(self.receiver.wallet.balance, 2000)
        self.assertEqual(credit.balance_after, 3000)
        self.assertEqual(debit.balance_after, 2000)
        self.assertEqual(WalletAdjustment.objects.count(), 2)

        self.client.force_login(self.receiver)
        response = self.client.get(reverse("wallet_dashboard"))
        self.assertContains(response, "테스트 지급")
        self.assertContains(response, "테스트 차감")

    def test_wallet_adjustment_is_idempotent_and_rejects_key_reuse_with_different_content(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        request = RequestFactory().post("/admin/wallets/walletadjustment/add/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        key = uuid.uuid4()

        first, first_created = adjust_wallet(
            user=self.receiver,
            adjustment_type=WalletAdjustment.Type.CREDIT,
            amount=3000,
            reason="테스트 지급",
            actor=admin_user,
            idempotency_key=key,
            request=request,
        )
        second, second_created = adjust_wallet(
            user=self.receiver,
            adjustment_type=WalletAdjustment.Type.CREDIT,
            amount=3000,
            reason="테스트 지급",
            actor=admin_user,
            idempotency_key=key,
            request=request,
        )

        self.receiver.wallet.refresh_from_db()
        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.receiver.wallet.balance, 3000)
        self.assertEqual(WalletAdjustment.objects.count(), 1)

        with self.assertRaises(ValidationError):
            adjust_wallet(
                user=self.receiver,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=3001,
                reason="테스트 지급",
                actor=admin_user,
                idempotency_key=key,
                request=request,
            )

    def test_wallet_adjustment_admin_service_error_returns_message_instead_of_500(self):
        admin_user = User.objects.create_superuser(username="rootadmin", password="StrongPass123!")
        self.client.force_login(admin_user)

        with patch("apps.wallets.admin.adjust_wallet", side_effect=TransferError("지갑 잔액이 변경되었습니다.")):
            response = self.client.post(
                reverse("admin:wallets_walletadjustment_add"),
                data={
                    "user": self.receiver.pk,
                    "adjustment_type": WalletAdjustment.Type.CREDIT,
                    "amount": 3000,
                    "reason": "관리자 지급",
                    "idempotency_key": uuid.uuid4(),
                    "current_password": "StrongPass123!",
                },
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "지갑 잔액이 변경되었습니다.")
        self.assertContains(response, 'value="3000"')
        self.assertEqual(WalletAdjustment.objects.count(), 0)

    def test_wallet_adjustment_admin_form_validation_has_no_side_effect(self):
        admin_user = User.objects.create_superuser(username="rootform", password="StrongPass123!")
        permission = Permission.objects.get(codename="add_walletadjustment", content_type__app_label="wallets")
        admin_user.user_permissions.add(permission)
        original_balance = self.receiver.wallet.balance
        request = RequestFactory().post("/admin/wallets/walletadjustment/add/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        form_class = WalletAdjustmentAdmin(WalletAdjustment, AdminSite()).get_form(request)
        form = form_class(
            data={
                "user": self.receiver.pk,
                "adjustment_type": WalletAdjustment.Type.CREDIT,
                "amount": 3000,
                "reason": "검증만 수행",
                "idempotency_key": uuid.uuid4(),
                "current_password": "StrongPass123!",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.receiver.wallet.balance, original_balance)
        self.assertFalse(WalletAdjustment.objects.exists())

    def test_wallet_adjustment_admin_password_failures_are_rate_limited(self):
        cache.clear()
        admin_user = User.objects.create_superuser(username="rootratelimit", password="StrongPass123!")
        request = RequestFactory().post("/admin/wallets/walletadjustment/add/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        form_class = WalletAdjustmentAdmin(WalletAdjustment, AdminSite()).get_form(request)

        with patch("apps.core.ratelimit.time.time", return_value=2_000_000):
            for index in range(5):
                form = form_class(
                    data={
                        "user": self.receiver.pk,
                        "adjustment_type": WalletAdjustment.Type.CREDIT,
                        "amount": 3000,
                        "reason": "비밀번호 실패 제한",
                        "idempotency_key": uuid.uuid4(),
                        "current_password": "WrongPass123!",
                    }
                )
                self.assertFalse(form.is_valid(), index)
                self.assertIn("현재 비밀번호가 올바르지 않습니다.", form.non_field_errors())

            blocked_form = form_class(
                data={
                    "user": self.receiver.pk,
                    "adjustment_type": WalletAdjustment.Type.CREDIT,
                    "amount": 3000,
                    "reason": "비밀번호 실패 제한",
                    "idempotency_key": uuid.uuid4(),
                    "current_password": "WrongPass123!",
                }
            )
            self.assertFalse(blocked_form.is_valid())
            self.assertIn("현재 비밀번호 확인 시도가 너무 많습니다. 잠시 후 다시 시도하세요.", blocked_form.non_field_errors())

    def test_wallet_adjustment_requires_staff_add_permission(self):
        normal_user = User.objects.create_user(username="normal", password="StrongPass123!")
        staff_without_permission = User.objects.create_user(
            username="staff",
            password="StrongPass123!",
            is_staff=True,
        )
        permitted_staff = User.objects.create_user(
            username="permitted",
            password="StrongPass123!",
            is_staff=True,
        )
        permission = Permission.objects.get(codename="add_walletadjustment", content_type__app_label="wallets")
        permitted_staff.user_permissions.add(permission)

        for actor in (normal_user, staff_without_permission):
            with self.assertRaises(PermissionDenied):
                adjust_wallet(
                    user=self.receiver,
                    adjustment_type=WalletAdjustment.Type.CREDIT,
                    amount=1,
                    reason="권한 검증",
                    actor=actor,
                    idempotency_key=uuid.uuid4(),
                )

        adjustment, created = adjust_wallet(
            user=self.receiver,
            adjustment_type=WalletAdjustment.Type.CREDIT,
            amount=1,
            reason="권한 검증",
            actor=permitted_staff,
            idempotency_key=uuid.uuid4(),
        )

        self.assertTrue(created)
        self.assertEqual(adjustment.actor, permitted_staff)

    def test_wallet_adjustment_rejects_self_adjustment(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")

        with self.assertRaises(PermissionDenied):
            adjust_wallet(
                user=admin_user,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=1000,
                reason="self adjustment",
                actor=admin_user,
                idempotency_key=uuid.uuid4(),
            )

    def test_wallet_adjustment_rejects_amount_and_balance_limit_overflow(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")

        with self.assertRaises(ValidationError):
            adjust_wallet(
                user=self.receiver,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=MAX_WALLET_ADJUSTMENT_AMOUNT + 1,
                reason="한도 초과",
                actor=admin_user,
                idempotency_key=uuid.uuid4(),
            )

        self.receiver.wallet.balance = MAX_WALLET_BALANCE
        self.receiver.wallet.save(update_fields=["balance"])
        with self.assertRaises(TransferError):
            adjust_wallet(
                user=self.receiver,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=1,
                reason="잔액 상한 초과",
                actor=admin_user,
                idempotency_key=uuid.uuid4(),
            )

    def test_transfer_rejects_receiver_balance_limit_overflow(self):
        self.receiver.wallet.balance = MAX_WALLET_BALANCE
        self.receiver.wallet.save(update_fields=["balance"])

        with self.assertRaises(TransferError):
            transfer_points(
                sender=self.sender,
                receiver_id=self.receiver.pk,
                amount=1,
                idempotency_key=uuid.uuid4(),
            )

        self.sender.wallet.refresh_from_db()
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.sender.wallet.balance, 10000)
        self.assertEqual(self.receiver.wallet.balance, MAX_WALLET_BALANCE)


class WalletViewSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.sender = User.objects.create_user(username="sender", password="StrongPass123!")
        self.receiver = User.objects.create_user(username="receiver", password="StrongPass123!")

    @skipIf(connection.features.has_select_for_update, "SQLite fail-closed test only")
    def test_transfer_form_is_fail_closed_without_row_locking(self):
        self.client.force_login(self.sender)

        response = self.client.get(reverse("transfer_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PostgreSQL")

    @skipUnless(connection.features.has_select_for_update, "password rate limit requires transfer support")
    def test_transfer_password_failures_use_long_dedicated_rate_limit(self):
        self.client.force_login(self.sender)

        with patch("apps.core.ratelimit.time.time", return_value=1_000_000):
            for index in range(5):
                response = self.client.post(
                    reverse("transfer_create"),
                    data={
                        "receiver": str(self.receiver.public_id),
                        "amount": 1000,
                        "current_password": "WrongPass123!",
                        "idempotency_key": uuid.uuid4(),
                    },
                )
                self.assertEqual(response.status_code, 200, index)

            response = self.client.post(
                reverse("transfer_create"),
                data={
                    "receiver": str(self.receiver.public_id),
                    "amount": 1000,
                    "current_password": "WrongPass123!",
                    "idempotency_key": uuid.uuid4(),
                },
            )
            limited_response = response

        self.assertEqual(limited_response.status_code, 429)
        self.assertGreater(int(limited_response["Retry-After"]), 60)
        self.assertEqual(Transfer.objects.count(), 0)


class WalletConstraintTests(TestCase):
    def test_wallet_adjustment_database_constraint_blocks_self_adjustment(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")

        with self.assertRaises(IntegrityError):
            WalletAdjustment.objects.create(
                user=admin_user,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=1000,
                reason="self adjustment",
                actor=admin_user,
                balance_after=1000,
            )


class WalletLedgerCommandTests(TestCase):
    def test_verify_wallet_ledger_passes_for_consistent_adjustment_ledger(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        target = User.objects.create_user(username="target", password="StrongPass123!")
        WalletAdjustment.objects.create(
            user=target,
            adjustment_type=WalletAdjustment.Type.CREDIT,
            amount=500,
            reason="initial credit",
            actor=admin_user,
            balance_after=500,
        )
        target.wallet.balance = 500
        target.wallet.save(update_fields=["balance"])
        stdout = StringIO()

        call_command("verify_wallet_ledger", stdout=stdout)

        self.assertIn("Wallet ledger verification passed.", stdout.getvalue())

    def test_verify_wallet_ledger_fails_for_direct_wallet_balance_change(self):
        User.objects.create_user(username="target", password="StrongPass123!")
        wallet = Wallet.objects.get(user__username="target")
        wallet.balance = 500
        wallet.save(update_fields=["balance"])

        with self.assertRaises(CommandError):
            call_command("verify_wallet_ledger", stdout=StringIO(), stderr=StringIO())

    @override_settings(DEBUG=True)
    def test_seed_demo_reset_restores_balances_with_correction_adjustments(self):
        call_command("seed_demo", stdout=StringIO())
        seller = User.objects.get(username="demo_seller")
        buyer = User.objects.get(username="demo_buyer")
        Transfer.objects.create(
            sender=seller,
            receiver=buyer,
            amount=10000,
            idempotency_key=uuid.uuid4(),
            sender_balance_after=40000,
            receiver_balance_after=60000,
        )
        seller.wallet.balance = 40000
        seller.wallet.save(update_fields=["balance"])
        buyer.wallet.balance = 60000
        buyer.wallet.save(update_fields=["balance"])

        call_command("seed_demo", reset=True, stdout=StringIO())

        seller.wallet.refresh_from_db()
        buyer.wallet.refresh_from_db()
        self.assertEqual(seller.wallet.balance, 50000)
        self.assertEqual(buyer.wallet.balance, 50000)
        self.assertTrue(
            WalletAdjustment.objects.filter(
                user=seller,
                reason="seed_demo reset to demo balance",
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=10000,
                balance_after=50000,
            ).exists()
        )
        self.assertTrue(
            WalletAdjustment.objects.filter(
                user=buyer,
                reason="seed_demo reset to demo balance",
                adjustment_type=WalletAdjustment.Type.DEBIT,
                amount=10000,
                balance_after=50000,
            ).exists()
        )
        stdout = StringIO()
        call_command("verify_wallet_ledger", stdout=stdout)
        self.assertIn("Wallet ledger verification passed.", stdout.getvalue())

    @override_settings(DEBUG=True)
    def test_seed_demo_reset_rejects_delta_over_single_adjustment_limit(self):
        call_command("seed_demo", stdout=StringIO())
        seller = User.objects.get(username="demo_seller")
        seller.wallet.balance = MAX_WALLET_ADJUSTMENT_AMOUNT + 100000
        seller.wallet.save(update_fields=["balance"])

        with self.assertRaises(CommandError):
            call_command("seed_demo", reset=True, stdout=StringIO(), stderr=StringIO())


@skipIf(connection.features.has_select_for_update, "SQLite fail-closed test only runs without row locking")
class WalletDatabaseSafetyTests(TestCase):
    def test_transfer_fails_closed_without_row_locking(self):
        sender = User.objects.create_user(username="sender", password="StrongPass123!")
        receiver = User.objects.create_user(username="receiver", password="StrongPass123!")
        sender.wallet.balance = 10000
        sender.wallet.save(update_fields=["balance"])

        with self.assertRaises(TransferError):
            transfer_points(
                sender=sender,
                receiver_id=receiver.pk,
                amount=1000,
                idempotency_key=uuid.uuid4(),
            )

    def test_wallet_adjustment_fails_closed_without_row_locking(self):
        target = User.objects.create_user(username="target", password="StrongPass123!")
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")

        with self.assertRaises(TransferError):
            adjust_wallet(
                user=target,
                adjustment_type=WalletAdjustment.Type.CREDIT,
                amount=1000,
                reason="sqlite fail closed",
                actor=admin_user,
                idempotency_key=uuid.uuid4(),
            )


@skipUnless(connection.vendor == "postgresql", "row-locking concurrency test requires PostgreSQL")
class WalletTransferConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.sender = User.objects.create_user(username="sender", password="StrongPass123!")
        self.receiver = User.objects.create_user(username="receiver", password="StrongPass123!")
        self.sender.wallet.balance = 10000
        self.sender.wallet.save(update_fields=["balance"])

    def test_same_idempotency_key_concurrent_requests_create_one_transfer(self):
        key = uuid.uuid4()
        barrier = Barrier(2)
        results = []
        errors = []

        def worker():
            close_old_connections()
            try:
                barrier.wait()
                transfer, _ = transfer_points(
                    sender=User.objects.get(pk=self.sender.pk),
                    receiver_id=self.receiver.pk,
                    amount=1500,
                    idempotency_key=key,
                )
                results.append(transfer.public_id)
            except Exception as exc:  # pragma: no cover - failure is asserted below
                errors.append(exc)
            finally:
                connections.close_all()

        threads = [Thread(target=worker), Thread(target=worker)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())

        self.assertEqual(errors, [])
        self.assertEqual(Transfer.objects.count(), 1)
        self.assertEqual(len(set(results)), 1)
        self.sender.wallet.refresh_from_db()
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.sender.wallet.balance, 8500)
        self.assertEqual(self.receiver.wallet.balance, 1500)

    def test_concurrent_different_keys_cannot_overspend(self):
        barrier = Barrier(2)
        results = []
        errors = []

        def worker(key):
            close_old_connections()
            try:
                barrier.wait()
                transfer_points(
                    sender=User.objects.get(pk=self.sender.pk),
                    receiver_id=self.receiver.pk,
                    amount=7000,
                    idempotency_key=key,
                )
                results.append("success")
            except TransferError:
                errors.append("insufficient")
            finally:
                connections.close_all()

        threads = [Thread(target=worker, args=(uuid.uuid4(),)), Thread(target=worker, args=(uuid.uuid4(),))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())

        self.assertEqual(results.count("success"), 1)
        self.assertEqual(errors.count("insufficient"), 1)
        self.assertEqual(Transfer.objects.count(), 1)
        self.sender.wallet.refresh_from_db()
        self.receiver.wallet.refresh_from_db()
        self.assertEqual(self.sender.wallet.balance, 3000)
        self.assertEqual(self.receiver.wallet.balance, 7000)
