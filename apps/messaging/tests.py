from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.core.models import AuditLog
from apps.moderation.models import Report
from apps.products.models import Product

from .models import Conversation, Message
from .services import can_send_message, can_view_conversation, get_or_create_conversation, send_message


class MessagingSecurityTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(username="seller", password="StrongPass123!")
        self.buyer = User.objects.create_user(username="buyer", password="StrongPass123!")
        self.outsider = User.objects.create_user(username="outsider", password="StrongPass123!")
        self.product = Product.objects.create(
            seller=self.seller,
            title="Phone",
            description="Unlocked",
            category=Product.Category.DIGITAL,
            price=100000,
        )

    def test_only_participants_can_view_conversation(self):
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)

        self.assertTrue(can_view_conversation(self.buyer, conversation))
        self.assertTrue(can_view_conversation(self.seller, conversation))
        self.assertFalse(can_view_conversation(self.outsider, conversation))

    def test_conversation_list_shows_new_message_composer_when_product_is_available(self):
        self.client.force_login(self.buyer)

        response = self.client.get(reverse("conversation_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "새 대화 시작")
        self.assertContains(response, "Phone")
        self.assertContains(response, "seller")
        self.assertContains(response, "선택한 판매자에게 메시지 보내기")

    def test_conversation_list_post_starts_conversation_and_sends_first_message(self):
        self.client.force_login(self.buyer)

        response = self.client.post(
            reverse("conversation_list"),
            {"product": self.product.pk, "body": "안녕하세요, 아직 판매 중인가요?"},
        )

        conversation = Conversation.objects.get(product=self.product, buyer=self.buyer, seller=self.seller)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            f"{reverse('conversation_detail', kwargs={'public_id': conversation.public_id})}?page=1",
        )
        self.assertEqual(Message.objects.get(conversation=conversation).body, "안녕하세요, 아직 판매 중인가요?")
        self.assertTrue(AuditLog.objects.filter(action="conversation.start", target=str(conversation.public_id)).exists())
        self.assertTrue(AuditLog.objects.filter(action="message.send").exists())

    def test_existing_conversation_start_is_audited_as_replay(self):
        self.client.force_login(self.buyer)
        conversation = get_or_create_conversation(self.product, self.buyer)

        response = self.client.post(reverse("start_conversation", kwargs={"product_public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AuditLog.objects.filter(action="conversation.start_replay", target=str(conversation.public_id)).exists(),
        )

    def test_conversation_composer_does_not_offer_own_product(self):
        self.client.force_login(self.seller)

        response = self.client.get(reverse("conversation_list"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Phone")
        self.assertContains(response, "대화를 시작할 수 있는 상품이 없습니다.")

    def test_conversation_composer_paginates_and_filters_available_products(self):
        other_seller = User.objects.create_user(username="otherseller", password="StrongPass123!")
        for index in range(13):
            Product.objects.create(
                seller=other_seller,
                title=f"Keyboard {index:02d}",
                description="Searchable keyboard item",
                category=Product.Category.DIGITAL,
                price=1000 + index,
            )
        Product.objects.create(
            seller=other_seller,
            title="Desk lamp",
            description="Lighting item",
            category=Product.Category.ETC,
            price=9000,
        )
        self.client.force_login(self.buyer)

        response = self.client.get(reverse("conversation_list"), {"product_query": "Keyboard"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["available_products"].paginator.count, 13)
        self.assertEqual(len(response.context["available_products"].object_list), 12)
        self.assertContains(response, "Keyboard 12")
        self.assertNotContains(response, "Desk lamp")

    def test_conversation_composer_rejects_hidden_product_direct_post(self):
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        self.client.force_login(self.buyer)

        response = self.client.post(
            reverse("conversation_list"),
            {"product": self.product.pk, "body": "hidden direct post"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Conversation.objects.count(), 0)

    def test_suspended_users_cannot_start_conversation(self):
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])

        with self.assertRaises(PermissionDenied):
            get_or_create_conversation(self.product, self.buyer)

    def test_staff_without_conversation_permission_cannot_view_others_conversation(self):
        staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True)
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)

        self.assertFalse(can_view_conversation(staff, conversation))
        self.client.force_login(staff)

        response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))

        self.assertEqual(response.status_code, 404)
        with self.assertRaises(PermissionDenied):
            send_message(conversation, staff, "admin should not speak as a participant")

    def test_staff_with_conversation_permission_can_review_with_audit_log(self):
        staff = User.objects.create_user(username="reviewer", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="view_conversation", content_type__app_label="messaging"),
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
        )
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        message = Message.objects.create(conversation=conversation, sender=self.seller, body="review target")
        report = Report.objects.create(reporter=self.buyer, target_message=message, reason=Report.Reason.SPAM)

        self.assertTrue(can_view_conversation(staff, conversation))
        self.client.force_login(staff)
        response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "전송</button>")
        self.assertTrue(
            AuditLog.objects.filter(
                actor=staff,
                action="admin.conversation_view",
                target=str(conversation.public_id),
            ).exists(),
        )
        report.status = Report.Status.RESOLVED
        report.processed_by = staff
        report.processed_at = timezone.now()
        report.resolution_summary = "메시지 신고 검토를 완료했습니다."
        report.save(update_fields=["status", "processed_by", "processed_at", "resolution_summary"])
        self.assertFalse(can_view_conversation(staff, conversation))

    def test_conversation_review_requires_report_view_permission(self):
        staff = User.objects.create_user(username="reviewerlimited", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_conversation", content_type__app_label="messaging"))
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        message = Message.objects.create(conversation=conversation, sender=self.seller, body="review target")
        Report.objects.create(reporter=self.buyer, target_message=message, reason=Report.Reason.SPAM)

        self.assertFalse(can_view_conversation(staff, conversation))
        self.client.force_login(staff)

        response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_participant_with_review_permission_reading_own_read_only_conversation_is_not_review_audit(self):
        staff_buyer = User.objects.create_user(username="staffbuyer", password="StrongPass123!", is_staff=True)
        staff_buyer.user_permissions.add(
            Permission.objects.get(codename="view_conversation", content_type__app_label="messaging")
        )
        conversation = Conversation.objects.create(product=self.product, buyer=staff_buyer, seller=self.seller)
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        self.client.force_login(staff_buyer)

        response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            AuditLog.objects.filter(
                actor=staff_buyer,
                action="admin.conversation_view",
                target=str(conversation.public_id),
            ).exists()
        )

    def test_reviewer_keeps_personal_conversations_separate_from_review_queue(self):
        staff = User.objects.create_user(username="reviewer2", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="view_conversation", content_type__app_label="messaging"),
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
        )
        own_conversation = Conversation.objects.create(product=self.product, buyer=staff, seller=self.seller)
        reported_seller = User.objects.create_user(username="reported", password="StrongPass123!")
        reported_product = Product.objects.create(
            seller=reported_seller,
            title="Reported camera",
            description="Reported conversation target",
            category=Product.Category.DIGITAL,
            price=120000,
        )
        review_conversation = Conversation.objects.create(
            product=reported_product,
            buyer=self.buyer,
            seller=reported_seller,
        )
        message = Message.objects.create(conversation=review_conversation, sender=reported_seller, body="review me")
        Report.objects.create(reporter=self.buyer, target_message=message, reason=Report.Reason.SPAM)
        self.client.force_login(staff)

        response = self.client.get(reverse("conversation_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "내 대화")
        self.assertContains(response, "신고 조사")
        self.assertIn(own_conversation, list(response.context["my_conversations"].object_list))
        self.assertIn(review_conversation, list(response.context["review_conversations"].object_list))
        self.assertNotIn(own_conversation, list(response.context["review_conversations"].object_list))

    def test_suspended_participant_blocks_new_messages(self):
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])

        with self.assertRaises(PermissionDenied):
            send_message(conversation, self.buyer, "still available?")

    def test_hidden_or_deleted_product_conversation_is_read_only(self):
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])

        conversation.refresh_from_db()
        self.assertTrue(can_view_conversation(self.buyer, conversation))
        self.assertFalse(can_send_message(self.buyer, conversation))
        with self.assertRaises(PermissionDenied):
            send_message(conversation, self.buyer, "still available?")

        self.client.force_login(self.buyer)
        detail_response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))
        post_response = self.client.post(
            reverse("conversation_detail", kwargs={"public_id": conversation.public_id}),
            {"body": "direct post"},
        )

        self.assertEqual(detail_response.status_code, 200)
        self.assertNotContains(detail_response, "전송</button>")
        self.assertEqual(post_response.status_code, 200)
        self.assertContains(post_response, "관리자 검토 중인 상품 대화에는 새 메시지를 보낼 수 없습니다.")
        self.assertEqual(Message.objects.count(), 0)

        self.product.moderation_status = Product.ModerationStatus.VISIBLE
        self.product.status = Product.Status.DELETED
        self.product.save(update_fields=["moderation_status", "status"])
        conversation.refresh_from_db()

        with self.assertRaises(PermissionDenied):
            send_message(conversation, self.seller, "deleted product")

    def test_conversation_detail_defaults_to_last_page_and_post_redirects_to_last_page(self):
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        for index in range(52):
            Message.objects.create(conversation=conversation, sender=self.buyer, body=f"message-{index:02d}")
        self.client.force_login(self.buyer)

        response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))

        self.assertContains(response, "message-50")
        self.assertContains(response, "message-51")
        self.assertNotContains(response, "message-00")

        post_response = self.client.post(
            reverse("conversation_detail", kwargs={"public_id": conversation.public_id}),
            {"body": "message-52"},
        )

        self.assertEqual(post_response.status_code, 302)
        self.assertEqual(
            post_response["Location"],
            f"{reverse('conversation_detail', kwargs={'public_id': conversation.public_id})}?page=2",
        )

    def test_conversation_product_search_is_rate_limited(self):
        cache.clear()
        self.client.force_login(self.buyer)

        with patch("apps.core.ratelimit.time.time", return_value=1_000_000):
            for index in range(60):
                response = self.client.get(reverse("conversation_list"), {"product_query": f"phone {index}"})
                self.assertEqual(response.status_code, 200)

            response = self.client.get(reverse("conversation_list"), {"product_query": "phone overflow"})

        self.assertEqual(response.status_code, 429)

    def test_suspended_participant_hides_form_and_blocks_direct_post(self):
        conversation = Conversation.objects.create(product=self.product, buyer=self.buyer, seller=self.seller)
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])
        self.client.force_login(self.buyer)

        get_response = self.client.get(reverse("conversation_detail", kwargs={"public_id": conversation.public_id}))
        post_response = self.client.post(
            reverse("conversation_detail", kwargs={"public_id": conversation.public_id}),
            {"body": "direct post"},
        )

        self.assertEqual(get_response.status_code, 200)
        self.assertNotContains(get_response, "<form method=\"post\">")
        self.assertEqual(post_response.status_code, 200)
        self.assertContains(post_response, "정지된 사용자가 포함된 대화에는 새 메시지를 보낼 수 없습니다.")

    def test_start_conversation_requires_post_and_csrf(self):
        self.client.force_login(self.buyer)

        get_response = self.client.get(reverse("start_conversation", kwargs={"product_public_id": self.product.public_id}))

        self.assertEqual(get_response.status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.buyer)
        post_response = csrf_client.post(reverse("start_conversation", kwargs={"product_public_id": self.product.public_id}))

        self.assertEqual(post_response.status_code, 403)

    def test_start_conversation_failure_redirects_to_product_list(self):
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        self.client.force_login(self.buyer)

        response = self.client.post(reverse("start_conversation", kwargs={"product_public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("product_list"))
        self.assertEqual(Conversation.objects.count(), 0)
