from unittest.mock import patch
from datetime import timedelta

from django.contrib.admin.sites import AdminSite
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import suspend_platform_user
from apps.core.admin import AuditLogAdmin
from apps.core.models import AuditLog
from apps.messaging.models import Conversation, Message
from apps.products.models import Product, ProductImage

from .admin import ReportAdmin
from .models import ProductModerationAction, Report, ReportAction, SanctionEvidence, UserSanction
from .services import transition_report_status


class ModerationTests(TestCase):
    def test_report_requires_exactly_one_target(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )

        report = Report(reporter=reporter, target_user=seller, target_product=product, reason=Report.Reason.FRAUD)

        with self.assertRaises(ValidationError):
            report.full_clean()

    def test_duplicate_report_for_same_product_is_rejected(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        report = Report.objects.create(
            reporter=reporter,
            target_product=product,
            reason=Report.Reason.FRAUD,
            detail="상품 설명과 실제 상태가 다릅니다.",
            target_snapshot={"type": "product", "title": product.title, "price": product.price},
        )

        with self.assertRaises(IntegrityError):
            Report.objects.create(reporter=reporter, target_product=product, reason=Report.Reason.SPAM)

    def test_duplicate_report_through_view_returns_form_error(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        self.client.force_login(reporter)
        url = reverse("report_product", kwargs={"public_id": product.public_id})

        first = self.client.post(url, {"reason": Report.Reason.FRAUD, "detail": "선입금 요구 후 연락이 끊겼고 거래 증빙이 있습니다."})
        second = self.client.post(url, {"reason": Report.Reason.SPAM, "detail": "again"})

        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, "이미 진행 중인 같은 대상 신고")
        self.assertEqual(Report.objects.count(), 1)

    def test_context_required_report_reasons_need_detail(self):
        reporter = User.objects.create_user(username="detailreporter", password="StrongPass123!")
        seller = User.objects.create_user(username="detailseller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Detail item",
            description="Needs detail",
            category=Product.Category.ETC,
            price=3000,
        )
        self.client.force_login(reporter)

        response = self.client.post(
            reverse("report_product", kwargs={"public_id": product.public_id}),
            {"reason": Report.Reason.FRAUD, "detail": "짧음"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "상세 내용을 20자 이상 입력하세요.")
        self.assertFalse(Report.objects.filter(reporter=reporter, target_product=product).exists())

    def test_product_report_snapshot_contains_status_and_image_hashes(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Evidence item",
            description="Needs durable snapshot",
            category=Product.Category.ETC,
            price=3000,
        )
        ProductImage.objects.create(
            product=product,
            image="products/evidence.jpg",
            order=0,
            content_sha256="d" * 64,
        )
        self.client.force_login(reporter)

        response = self.client.post(
            reverse("report_product", kwargs={"public_id": product.public_id}),
            {"reason": Report.Reason.FRAUD, "detail": "신고 당시 상품 상태와 이미지를 보존해야 합니다."},
        )

        self.assertEqual(response.status_code, 302)
        snapshot = Report.objects.get(target_product=product).target_snapshot
        self.assertEqual(snapshot["status"], Product.Status.ACTIVE)
        self.assertEqual(snapshot["moderation_status"], Product.ModerationStatus.VISIBLE)
        self.assertEqual(snapshot["seller_status"], User.Status.ACTIVE)
        self.assertEqual(snapshot["image_hashes"], ["d" * 64])

    def test_resolved_user_or_product_report_can_be_reported_again(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        report = Report.objects.create(
            reporter=reporter,
            target_product=product,
            reason=Report.Reason.FRAUD,
            status=Report.Status.REJECTED,
            processed_by=seller,
            processed_at=timezone.now(),
            resolution_summary="이전 신고는 반려되었습니다.",
        )
        self.client.force_login(reporter)

        response = self.client.post(
            reverse("report_product", kwargs={"public_id": product.public_id}),
            {"reason": Report.Reason.SPAM, "detail": "new incident"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Report.objects.filter(reporter=reporter, target_product=product).count(), 2)

    def test_report_is_not_deleted_when_target_product_delete_is_attempted(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        report = Report.objects.create(
            reporter=reporter,
            target_product=product,
            reason=Report.Reason.FRAUD,
            detail="상품 설명과 실제 상태가 다릅니다.",
            target_snapshot={"type": "product", "title": product.title, "price": product.price},
        )

        with self.assertRaises(ProtectedError):
            product.delete()
        self.assertEqual(Report.objects.count(), 1)

    def test_legacy_user_block_endpoint_is_fail_closed(self):
        blocker = User.objects.create_user(username="blocker", password="StrongPass123!")
        blocked = User.objects.create_user(username="blocked", password="StrongPass123!")
        self.client.force_login(blocker)

        response = self.client.post(
            reverse("block_user", kwargs={"public_id": blocked.public_id}),
            {"next": "https://evil.example/phish"},
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_can_block_reported_seller_and_hide_products(self):
        buyer = User.objects.create_user(username="buyer", password="StrongPass123!")
        other_buyer = User.objects.create_user(username="otherbuyer", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Visible item",
            description="Will be hidden after block",
            category=Product.Category.ETC,
            price=3000,
        )
        source_report = Report.objects.create(reporter=buyer, target_product=product, reason=Report.Reason.FRAUD)
        other_report = Report.objects.create(reporter=other_buyer, target_user=seller, reason=Report.Reason.ABUSE)
        self.client.force_login(admin_user)

        response = self.client.post(
            reverse("moderator_block_user", kwargs={"public_id": seller.public_id}),
            {"source_report": source_report.pk, "reason": "사기 신고 검토 완료"},
        )

        self.assertEqual(response.status_code, 302)
        seller.refresh_from_db()
        product.refresh_from_db()
        source_report.refresh_from_db()
        other_report.refresh_from_db()
        self.assertEqual(seller.status, User.Status.SUSPENDED)
        self.assertFalse(seller.is_active)
        self.assertEqual(product.moderation_status, Product.ModerationStatus.HIDDEN)
        self.assertEqual(source_report.status, Report.Status.RESOLVED)
        self.assertEqual(source_report.resolution_summary, "신고 대상 계정에 플랫폼 이용 제한 조치를 적용했습니다.")
        self.assertEqual(other_report.status, Report.Status.OPEN)
        sanction = UserSanction.objects.get(target_user=seller, source_report=source_report)
        self.assertEqual(sanction.reason, "사기 신고 검토 완료")
        self.assertEqual(sanction.actor, admin_user)
        self.assertIsNone(sanction.released_at)
        self.assertTrue(SanctionEvidence.objects.filter(sanction=sanction, report=source_report).exists())
        product_action = ProductModerationAction.objects.get(product=product, source_report=source_report)
        self.assertEqual(product_action.action, ProductModerationAction.Action.HIDE)
        self.assertTrue(product_action.state_changed)
        self.assertEqual(product_action.reason, "사기 신고 검토 완료")
        self.assertEqual(product_action.actor, admin_user)
        self.assertEqual(
            list(ReportAction.objects.filter(report=source_report).values_list("from_status", "to_status")),
            [(Report.Status.OPEN, Report.Status.REVIEWING), (Report.Status.REVIEWING, Report.Status.RESOLVED)],
        )
        self.assertEqual(
            ReportAction.objects.filter(report=source_report).latest("created_at").user_visible_result,
            "신고 대상 계정에 플랫폼 이용 제한 조치를 적용했습니다.",
        )
        suspension_log = AuditLog.objects.get(action="admin.user_suspend", target=str(seller.public_id))
        self.assertEqual(suspension_log.metadata["source_report_id"], source_report.id)
        self.assertEqual(suspension_log.metadata["source_report_ids"], [source_report.id])
        self.assertTrue(
            AuditLog.objects.filter(action="admin.report_reviewing_by_user_suspend", target=str(source_report.id)).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(action="admin.report_resolved_by_user_suspend", target=str(source_report.id)).exists()
        )

        activate_response = self.client.post(
            reverse("moderator_activate_user", kwargs={"public_id": seller.public_id}),
            {"release_reason": "남은 신고가 있어 해제할 수 없어야 합니다."},
        )
        self.assertEqual(activate_response.status_code, 200)
        self.assertContains(activate_response, "진행 중인 신고가 남아 있어 계정을 활성화할 수 없습니다.")
        seller.refresh_from_db()
        self.assertEqual(seller.status, User.Status.SUSPENDED)

        review_request = RequestFactory().post("/admin/moderation/report/")
        review_request.user = admin_user
        review_request.META["REMOTE_ADDR"] = "127.0.0.1"
        transition_report_status(
            report_id=other_report.pk,
            status=Report.Status.REJECTED,
            actor=admin_user,
            request=review_request,
            action="admin.report_rejected_before_activation",
            note="후속 신고 검토 결과 추가 제재 없음",
        )

        activate_response = self.client.post(
            reverse("moderator_activate_user", kwargs={"public_id": seller.public_id}),
            {"release_reason": "후속 신고 반려 후 제재 해제"},
        )
        self.assertEqual(activate_response.status_code, 302)
        seller.refresh_from_db()
        sanction.refresh_from_db()
        self.assertEqual(seller.status, User.Status.ACTIVE)
        self.assertIsNotNone(sanction.released_at)
        self.assertEqual(sanction.released_by, admin_user)
        self.assertEqual(sanction.release_reason, "후속 신고 반려 후 제재 해제")

    def test_moderator_block_page_shows_source_report_context(self):
        buyer = User.objects.create_user(username="contextbuyer", password="StrongPass123!")
        seller = User.objects.create_user(username="contextseller", password="StrongPass123!")
        admin_user = User.objects.create_superuser(username="contextroot", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Context camera",
            description="Report context target",
            category=Product.Category.DIGITAL,
            price=3000,
        )
        Report.objects.create(
            reporter=buyer,
            target_product=product,
            reason=Report.Reason.FRAUD,
            detail="선입금 요구 후 연락이 끊겼다는 구체적인 신고입니다.",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("moderator_block_user", kwargs={"public_id": seller.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "상품 신고 · Context camera")
        self.assertContains(response, "신고자: contextbuyer")
        self.assertContains(response, "선입금 요구 후 연락이 끊겼다는 구체적인 신고입니다.")

    def test_suspending_already_suspended_user_adds_sanction_evidence_without_duplicate_active_sanction(self):
        first_reporter = User.objects.create_user(username="firstreporter", password="StrongPass123!")
        second_reporter = User.objects.create_user(username="secondreporter", password="StrongPass123!")
        target = User.objects.create_user(username="repeattarget", password="StrongPass123!")
        admin_user = User.objects.create_superuser(username="rootrepeat", password="StrongPass123!")
        first_report = Report.objects.create(reporter=first_reporter, target_user=target, reason=Report.Reason.FRAUD)
        second_report = Report.objects.create(reporter=second_reporter, target_user=target, reason=Report.Reason.ABUSE)
        request = RequestFactory().post("/moderation/repeat/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        first_target, first_changed = suspend_platform_user(
            target_user_id=target.pk,
            actor=admin_user,
            reason="첫 번째 신고 기반 정지",
            request=request,
            source_report_id=first_report.pk,
        )
        second_target, second_changed = suspend_platform_user(
            target_user_id=target.pk,
            actor=admin_user,
            reason="두 번째 신고 근거 추가",
            request=request,
            source_report_id=second_report.pk,
        )

        self.assertTrue(first_changed)
        self.assertFalse(second_changed)
        self.assertEqual(first_target.pk, second_target.pk)
        sanction = UserSanction.objects.get(target_user=target, released_at__isnull=True)
        self.assertEqual(UserSanction.objects.filter(target_user=target, released_at__isnull=True).count(), 1)
        self.assertEqual(
            set(SanctionEvidence.objects.filter(sanction=sanction).values_list("report_id", flat=True)),
            {first_report.pk, second_report.pk},
        )
        second_report.refresh_from_db()
        self.assertEqual(second_report.status, Report.Status.RESOLVED)
        self.assertTrue(
            AuditLog.objects.filter(
                action="admin.user_sanction_evidence_add",
                target=str(target.public_id),
            ).exists()
        )

    def test_moderator_block_requires_active_report(self):
        moderator = User.objects.create_user(username="moderator", password="StrongPass123!", is_staff=True)
        moderator.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
            Permission.objects.get(codename="change_report", content_type__app_label="moderation"),
        )
        target = User.objects.create_user(username="target", password="StrongPass123!")
        self.client.force_login(moderator)

        response = self.client.post(
            reverse("moderator_block_user", kwargs={"public_id": target.public_id}),
            {"reason": "no active report"},
        )

        target.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(target.status, User.Status.ACTIVE)

    def test_moderator_block_requires_report_view_and_change_permissions(self):
        moderator = User.objects.create_user(username="limitedmoderator", password="StrongPass123!", is_staff=True)
        moderator.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
        )
        reporter = User.objects.create_user(username="limitedreporter", password="StrongPass123!")
        target = User.objects.create_user(username="limitedtarget", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        self.client.force_login(moderator)

        response = self.client.get(reverse("moderator_block_user", kwargs={"public_id": target.public_id}))
        self.assertEqual(response.status_code, 403)

        moderator.user_permissions.add(Permission.objects.get(codename="view_report", content_type__app_label="moderation"))
        response = self.client.post(
            reverse("moderator_block_user", kwargs={"public_id": target.public_id}),
            {"source_report": report.pk, "reason": "view only should not close report"},
        )
        target.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(target.status, User.Status.ACTIVE)
        self.assertEqual(report.status, Report.Status.OPEN)

        moderator.user_permissions.add(Permission.objects.get(codename="change_report", content_type__app_label="moderation"))
        response = self.client.post(
            reverse("moderator_block_user", kwargs={"public_id": target.public_id}),
            {"source_report": report.pk, "reason": "필요 권한을 모두 가진 신고 기반 정지"},
        )

        target.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(target.status, User.Status.SUSPENDED)
        self.assertEqual(report.status, Report.Status.RESOLVED)

    def test_non_superuser_staff_cannot_suspend_staff_even_with_report(self):
        moderator = User.objects.create_user(username="moderator2", password="StrongPass123!", is_staff=True)
        moderator.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
            Permission.objects.get(codename="change_report", content_type__app_label="moderation"),
        )
        reporter = User.objects.create_user(username="reporter3", password="StrongPass123!")
        target_staff = User.objects.create_user(username="stafftarget", password="StrongPass123!", is_staff=True)
        report = Report.objects.create(reporter=reporter, target_user=target_staff, reason=Report.Reason.ABUSE)
        self.client.force_login(moderator)

        get_response = self.client.get(reverse("moderator_block_user", kwargs={"public_id": target_staff.public_id}))
        self.assertEqual(get_response.status_code, 404)
        self.assertNotContains(get_response, "reported staff", status_code=404)

        response = self.client.post(
            reverse("moderator_block_user", kwargs={"public_id": target_staff.public_id}),
            {"source_report": report.pk, "reason": "reported staff"},
        )

        target_staff.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(target_staff.status, User.Status.ACTIVE)

    def test_conversation_participant_can_report_suspended_seller_product_as_evidence(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Visible item",
            description="Past buyer can still preserve evidence",
            category=Product.Category.ETC,
            price=3000,
        )
        Conversation.objects.create(product=product, buyer=reporter, seller=seller)
        seller.status = User.Status.SUSPENDED
        seller.save(update_fields=["status"])
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_product", kwargs={"public_id": product.public_id}))

        self.assertEqual(response.status_code, 200)

    def test_unrelated_user_cannot_report_suspended_seller_product(self):
        reporter = User.objects.create_user(username="reporter2", password="StrongPass123!")
        seller = User.objects.create_user(username="seller2", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Visible item",
            description="No prior relationship",
            category=Product.Category.ETC,
            price=3000,
        )
        seller.status = User.Status.SUSPENDED
        seller.save(update_fields=["status"])
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_product", kwargs={"public_id": product.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_unrelated_user_cannot_report_admin_hidden_product(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Hidden item",
            description="Unrelated reporter should not report",
            category=Product.Category.ETC,
            price=3000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_product", kwargs={"public_id": product.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_conversation_participant_can_report_hidden_product_as_evidence(self):
        buyer = User.objects.create_user(username="buyer", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Hidden item",
            description="Past buyer can report",
            category=Product.Category.ETC,
            price=3000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        self.client.force_login(buyer)

        response = self.client.get(reverse("report_product", kwargs={"public_id": product.public_id}))

        self.assertEqual(response.status_code, 200)

    def test_unrelated_user_cannot_report_suspended_user_by_uuid_only(self):
        reporter = User.objects.create_user(username="userreporter", password="StrongPass123!")
        target = User.objects.create_user(username="suspendedtarget", password="StrongPass123!")
        target.status = User.Status.SUSPENDED
        target.save(update_fields=["status"])
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_user", kwargs={"public_id": target.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_conversation_participant_can_report_suspended_user_as_evidence(self):
        buyer = User.objects.create_user(username="pastbuyer", password="StrongPass123!")
        seller = User.objects.create_user(username="pastseller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Past trade item",
            description="Past relationship evidence",
            category=Product.Category.ETC,
            price=3000,
        )
        Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        seller.status = User.Status.SUSPENDED
        seller.save(update_fields=["status"])
        self.client.force_login(buyer)

        response = self.client.get(reverse("report_user", kwargs={"public_id": seller.public_id}))

        self.assertEqual(response.status_code, 200)

    def test_staff_without_review_permission_cannot_report_message(self):
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        buyer = User.objects.create_user(username="buyer", password="StrongPass123!")
        staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True)
        product = Product.objects.create(
            seller=seller,
            title="Private item",
            description="Message report target",
            category=Product.Category.ETC,
            price=3000,
        )
        conversation = Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        message = Message.objects.create(conversation=conversation, sender=seller, body="private message")
        self.client.force_login(staff)

        response = self.client.get(reverse("report_message", kwargs={"public_id": message.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_reviewer_with_permission_cannot_create_general_message_report(self):
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        buyer = User.objects.create_user(username="buyer", password="StrongPass123!")
        reviewer = User.objects.create_user(username="reviewer", password="StrongPass123!", is_staff=True)
        reviewer.user_permissions.add(
            Permission.objects.get(codename="view_conversation", content_type__app_label="messaging"),
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
        )
        product = Product.objects.create(
            seller=seller,
            title="Private item",
            description="Message report target",
            category=Product.Category.ETC,
            price=3000,
        )
        conversation = Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        message = Message.objects.create(conversation=conversation, sender=seller, body="private message")
        Report.objects.create(reporter=buyer, target_message=message, reason=Report.Reason.SPAM)
        self.client.force_login(reviewer)

        response = self.client.get(reverse("report_message", kwargs={"public_id": message.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_conversation_participant_can_report_message(self):
        seller = User.objects.create_user(username="sellermsg", password="StrongPass123!")
        buyer = User.objects.create_user(username="buyermsg", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Participant item",
            description="Message report target",
            category=Product.Category.ETC,
            price=3000,
        )
        conversation = Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        message = Message.objects.create(conversation=conversation, sender=seller, body="private message")
        self.client.force_login(buyer)

        response = self.client.get(reverse("report_message", kwargs={"public_id": message.public_id}))

        self.assertEqual(response.status_code, 200)

    def test_audit_log_admin_is_not_deletable(self):
        self.assertFalse(AuditLogAdmin(AuditLog, None).has_delete_permission(None))

    def test_report_admin_is_not_deletable(self):
        self.assertFalse(ReportAdmin(Report, None).has_delete_permission(None))
        self.assertFalse(ReportAdmin(Report, None).has_add_permission(None))

    def test_regular_user_cannot_open_block_list(self):
        user = User.objects.create_user(username="viewer", password="StrongPass123!")
        self.client.force_login(user)

        response = self.client.get(reverse("block_list"))

        self.assertEqual(response.status_code, 404)

    def test_report_list_shows_only_current_users_reports(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        other_reporter = User.objects.create_user(username="otherreporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Reported item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        other_product = Product.objects.create(
            seller=seller,
            title="Other report item",
            description="Should not be listed",
            category=Product.Category.ETC,
            price=3000,
        )
        report = Report.objects.create(
            reporter=reporter,
            target_product=product,
            reason=Report.Reason.FRAUD,
            detail="상품 설명과 실제 상태가 다릅니다.",
            target_snapshot={"type": "product", "title": product.title, "price": product.price},
            status=Report.Status.RESOLVED,
            resolution_summary="신고가 검토되어 필요한 조치가 완료되었습니다.",
            processed_by=seller,
            processed_at=timezone.now(),
        )
        ReportAction.objects.create(
            report=report,
            actor=seller,
            from_status=Report.Status.REVIEWING,
            to_status=Report.Status.RESOLVED,
            note="사용자에게 보이지 않는 내부 메모",
            user_visible_result="상품 조치 결과를 사용자에게 공개합니다.",
        )
        ProductModerationAction.objects.create(
            product=product,
            source_report=report,
            action=ProductModerationAction.Action.HIDE,
            state_changed=True,
            status_before=Product.Status.ACTIVE,
            status_after=Product.Status.ACTIVE,
            moderation_status_before=Product.ModerationStatus.VISIBLE,
            moderation_status_after=Product.ModerationStatus.HIDDEN,
            reason="신고 검토 결과 상품을 비공개 처리했습니다.",
            actor=seller,
        )
        Report.objects.create(reporter=other_reporter, target_product=other_product, reason=Report.Reason.SPAM)
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reported item")
        self.assertContains(response, "상품 설명과 실제 상태가 다릅니다.")
        self.assertContains(response, "신고가 검토되어 필요한 조치가 완료되었습니다.")
        self.assertContains(response, "처리 타임라인")
        self.assertContains(response, "상품 조치 결과를 사용자에게 공개합니다.")
        self.assertContains(response, "신고 검토 결과 상품을 비공개 처리했습니다.")
        self.assertNotContains(response, "Other report item")

    def test_report_list_does_not_link_restricted_user_profile(self):
        reporter = User.objects.create_user(username="reporterlink", password="StrongPass123!")
        target = User.objects.create_user(username="blockedlink", password="StrongPass123!")
        Report.objects.create(
            reporter=reporter,
            target_user=target,
            reason=Report.Reason.ABUSE,
            target_snapshot={"type": "user", "username": "blocked-at-report"},
        )
        target.status = User.Status.SUSPENDED
        target.save(update_fields=["status"])
        self.client.force_login(reporter)

        response = self.client.get(reverse("report_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "blocked-at-report")
        self.assertNotContains(response, reverse("public_profile", kwargs={"public_id": target.public_id}))

    def test_admin_block_rolls_back_when_audit_log_fails(self):
        admin_user = User.objects.create_superuser(username="rootblock", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporterblock", password="StrongPass123!")
        blocked = User.objects.create_user(username="blocked", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=blocked, reason=Report.Reason.ABUSE)
        self.client.force_login(admin_user)

        with patch("apps.accounts.services.audit_event", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("moderator_block_user", kwargs={"public_id": blocked.public_id}),
                    {"source_report": report.pk, "reason": "audit failure test"},
                )

        blocked.refresh_from_db()
        self.assertEqual(blocked.status, User.Status.ACTIVE)

    def test_report_rolls_back_when_audit_log_fails(self):
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Suspicious item",
            description="Needs review",
            category=Product.Category.ETC,
            price=3000,
        )
        self.client.force_login(reporter)

        with patch("apps.moderation.views.audit_event", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("report_product", kwargs={"public_id": product.public_id}),
                    {"reason": Report.Reason.FRAUD, "detail": "감사 로그 실패 시 신고 생성도 롤백되어야 합니다."},
                )

        self.assertFalse(Report.objects.filter(reporter=reporter, target_product=product).exists())

    def test_report_admin_enforces_allowed_status_transitions(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=seller, reason=Report.Reason.ABUSE)
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        report_admin = ReportAdmin(Report, AdminSite())

        report_admin.mark_reviewing(request, Report.objects.filter(pk=report.pk))
        report_admin.mark_resolved(request, Report.objects.filter(pk=report.pk))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)
        self.assertIsNotNone(report.processed_at)
        self.assertEqual(report.resolution_summary, "신고 대상 사용자에 대한 검토를 완료했습니다. 별도 플랫폼 이용 제한 조치는 적용하지 않았습니다.")
        self.assertEqual(
            list(ReportAction.objects.filter(report=report).values_list("from_status", "to_status")),
            [(Report.Status.OPEN, Report.Status.REVIEWING), (Report.Status.REVIEWING, Report.Status.RESOLVED)],
        )
        self.assertEqual(
            ReportAction.objects.filter(report=report).latest("created_at").user_visible_result,
            "신고 대상 사용자에 대한 검토를 완료했습니다. 별도 플랫폼 이용 제한 조치는 적용하지 않았습니다.",
        )

        report_admin.mark_reviewing(request, Report.objects.filter(pk=report.pk))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)

    def test_report_admin_can_resolve_and_hide_reported_product_with_ledger(self):
        admin_user = User.objects.create_superuser(username="roothide", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporterhide", password="StrongPass123!")
        seller = User.objects.create_user(username="sellerhide", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Policy violation item",
            description="Should be hidden from report admin",
            category=Product.Category.ETC,
            price=3000,
        )
        report = Report.objects.create(reporter=reporter, target_product=product, reason=Report.Reason.PROHIBITED)
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        report_admin = ReportAdmin(Report, AdminSite())

        report_admin.resolve_and_hide_product(request, Report.objects.filter(pk=report.pk))

        product.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(product.moderation_status, Product.ModerationStatus.HIDDEN)
        self.assertEqual(report.status, Report.Status.RESOLVED)
        self.assertEqual(report.resolution_summary, "신고된 상품을 비공개 처리했습니다.")
        product_action = ProductModerationAction.objects.get(product=product, source_report=report)
        self.assertEqual(product_action.action, ProductModerationAction.Action.HIDE)
        self.assertEqual(product_action.actor, admin_user)
        self.assertEqual(
            list(ReportAction.objects.filter(report=report).values_list("from_status", "to_status")),
            [(Report.Status.OPEN, Report.Status.REVIEWING), (Report.Status.REVIEWING, Report.Status.RESOLVED)],
        )
        self.assertTrue(
            AuditLog.objects.filter(action="admin.report_resolved_by_product_hide", target=str(report.id)).exists()
        )

    def test_report_admin_records_noop_product_hide_for_second_report_on_already_hidden_product(self):
        admin_user = User.objects.create_superuser(username="rootnoop", password="StrongPass123!")
        first_reporter = User.objects.create_user(username="firstnoop", password="StrongPass123!")
        second_reporter = User.objects.create_user(username="secondnoop", password="StrongPass123!")
        seller = User.objects.create_user(username="sellernoop", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Repeated policy item",
            description="Already hidden before second report",
            category=Product.Category.ETC,
            price=3000,
        )
        first_report = Report.objects.create(reporter=first_reporter, target_product=product, reason=Report.Reason.PROHIBITED)
        second_report = Report.objects.create(reporter=second_reporter, target_product=product, reason=Report.Reason.FRAUD)
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        report_admin = ReportAdmin(Report, AdminSite())

        report_admin.resolve_and_hide_product(request, Report.objects.filter(pk=first_report.pk))
        report_admin.resolve_and_hide_product(request, Report.objects.filter(pk=second_report.pk))

        product.refresh_from_db()
        second_report.refresh_from_db()
        self.assertEqual(product.moderation_status, Product.ModerationStatus.HIDDEN)
        self.assertEqual(second_report.status, Report.Status.RESOLVED)
        self.assertTrue(
            ProductModerationAction.objects.filter(
                product=product,
                source_report=second_report,
                action=ProductModerationAction.Action.HIDE,
                state_changed=False,
            ).exists()
        )

    def test_report_admin_does_not_hide_product_from_message_report_without_override(self):
        admin_user = User.objects.create_superuser(username="rootmsgproduct", password="StrongPass123!")
        seller = User.objects.create_user(username="sellermsgproduct", password="StrongPass123!")
        buyer = User.objects.create_user(username="buyermsgproduct", password="StrongPass123!")
        product = Product.objects.create(
            seller=seller,
            title="Normal product behind message",
            description="Message report should not hide product by default",
            category=Product.Category.ETC,
            price=3000,
        )
        conversation = Conversation.objects.create(product=product, buyer=buyer, seller=seller)
        message = Message.objects.create(conversation=conversation, sender=seller, body="욕설 메시지")
        report = Report.objects.create(reporter=buyer, target_message=message, reason=Report.Reason.ABUSE)
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        report_admin = ReportAdmin(Report, AdminSite())

        report_admin.resolve_and_hide_product(request, Report.objects.filter(pk=report.pk))

        product.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(product.moderation_status, Product.ModerationStatus.VISIBLE)
        self.assertEqual(report.status, Report.Status.OPEN)
        self.assertFalse(ProductModerationAction.objects.filter(source_report=report).exists())

    def test_report_transition_service_requires_internal_permission(self):
        staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True)
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=seller, reason=Report.Reason.ABUSE)
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = staff
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        with self.assertRaises(PermissionDenied):
            transition_report_status(
                report_id=report.pk,
                status=Report.Status.REVIEWING,
                actor=staff,
                request=request,
                action="admin.report_reviewing",
                note="unauthorized",
            )

        self.assertFalse(ReportAction.objects.filter(report=report).exists())

    def test_report_closure_requires_internal_note_or_user_visible_result(self):
        admin_user = User.objects.create_superuser(username="rootclose", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporterclose", password="StrongPass123!")
        seller = User.objects.create_user(username="sellerclose", password="StrongPass123!")
        report = Report.objects.create(
            reporter=reporter,
            target_user=seller,
            reason=Report.Reason.ABUSE,
            status=Report.Status.REVIEWING,
            processed_by=admin_user,
        )
        request = RequestFactory().post("/admin/moderation/report/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        with self.assertRaises(ValidationError):
            transition_report_status(
                report_id=report.pk,
                status=Report.Status.RESOLVED,
                actor=admin_user,
                request=request,
                action="admin.report_resolved",
            )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REVIEWING)

    def test_report_processing_fields_are_enforced_by_db_constraint(self):
        reporter = User.objects.create_user(username="reporterconstraint", password="StrongPass123!")
        target = User.objects.create_user(username="targetconstraint", password="StrongPass123!")
        actor = User.objects.create_superuser(username="rootconstraint", password="StrongPass123!")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(
                reporter=reporter,
                target_user=target,
                reason=Report.Reason.ABUSE,
                status=Report.Status.RESOLVED,
                resolution_summary="종료 상태지만 처리자와 처리 시각이 없습니다.",
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(
                reporter=reporter,
                target_user=target,
                reason=Report.Reason.ABUSE,
                status=Report.Status.OPEN,
                processed_by=actor,
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(
                reporter=reporter,
                target_user=target,
                reason=Report.Reason.ABUSE,
                status=Report.Status.REVIEWING,
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(
                reporter=reporter,
                target_user=target,
                reason=Report.Reason.ABUSE,
                status=Report.Status.RESOLVED,
                processed_by=actor,
                processed_at=timezone.now(),
                resolution_summary="",
            )

    def test_report_action_status_change_is_enforced_by_db_constraint(self):
        actor = User.objects.create_superuser(username="rootaction", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporteraction", password="StrongPass123!")
        target = User.objects.create_user(username="targetaction", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)

        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportAction.objects.create(
                report=report,
                actor=actor,
                from_status=Report.Status.OPEN,
                to_status=Report.Status.OPEN,
                note="동일 상태 전이는 DB에서 거부되어야 합니다.",
            )

    def test_report_action_allowed_transitions_are_enforced_by_db_constraint(self):
        actor = User.objects.create_superuser(username="roottransition", password="StrongPass123!")
        reporter = User.objects.create_user(username="reportertransition", password="StrongPass123!")
        target = User.objects.create_user(username="targettransition", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)

        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportAction.objects.create(
                report=report,
                actor=actor,
                from_status=Report.Status.RESOLVED,
                to_status=Report.Status.REVIEWING,
                note="종료 상태에서 검토중으로 되돌릴 수 없습니다.",
            )

    def test_report_action_protects_report_from_delete(self):
        actor = User.objects.create_superuser(username="rootprotectaction", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporterprotectaction", password="StrongPass123!")
        target = User.objects.create_user(username="targetprotectaction", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        ReportAction.objects.create(
            report=report,
            actor=actor,
            from_status=Report.Status.OPEN,
            to_status=Report.Status.REVIEWING,
            note="삭제 보호 테스트",
        )

        with self.assertRaises(ProtectedError):
            report.delete()

    def test_user_sanction_ledger_constraints_are_enforced_by_db(self):
        actor = User.objects.create_superuser(username="rootsanction", password="StrongPass123!")
        reporter = User.objects.create_user(username="reportersanction", password="StrongPass123!")
        target = User.objects.create_user(username="targetsanction", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        sanction = UserSanction.objects.create(
            target_user=target,
            source_report=report,
            reason="첫 번째 활성 제재",
            actor=actor,
            suspended_at=timezone.now(),
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            UserSanction.objects.create(
                target_user=target,
                source_report=report,
                reason="중복 활성 제재",
                actor=actor,
                suspended_at=timezone.now(),
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            released = UserSanction.objects.get(pk=sanction.pk)
            released.released_at = timezone.now()
            released.released_by = actor
            released.release_reason = ""
            released.save(update_fields=["released_at", "released_by", "release_reason"])

        with self.assertRaises(IntegrityError), transaction.atomic():
            released = UserSanction.objects.get(pk=sanction.pk)
            released.released_at = released.suspended_at - timedelta(minutes=1)
            released.released_by = actor
            released.release_reason = "시간 역전 데이터"
            released.save(update_fields=["released_at", "released_by", "release_reason"])

    def test_sanction_evidence_is_unique_per_sanction_and_report(self):
        actor = User.objects.create_superuser(username="rootevidence", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporterevidence", password="StrongPass123!")
        target = User.objects.create_user(username="targetevidence", password="StrongPass123!")
        other_target = User.objects.create_user(username="otherevidence", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        other_report = Report.objects.create(reporter=reporter, target_user=other_target, reason=Report.Reason.SPAM)
        sanction = UserSanction.objects.create(
            target_user=target,
            source_report=report,
            reason="근거 중복 검사",
            actor=actor,
            suspended_at=timezone.now(),
        )
        other_sanction = UserSanction.objects.create(
            target_user=other_target,
            source_report=other_report,
            reason="다른 제재",
            actor=actor,
            suspended_at=timezone.now(),
        )
        SanctionEvidence.objects.create(sanction=sanction, report=report, actor=actor, note="first")

        with self.assertRaises(IntegrityError), transaction.atomic():
            SanctionEvidence.objects.create(sanction=sanction, report=report, actor=actor, note="duplicate")

        with self.assertRaises(IntegrityError), transaction.atomic():
            SanctionEvidence.objects.create(sanction=other_sanction, report=report, actor=actor, note="same report")
