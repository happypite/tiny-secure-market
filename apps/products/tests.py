import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404, HttpResponse
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.core.models import AuditLog
from apps.moderation.models import Report

from .admin import ProductAdmin, ProductImageAdmin
from .models import Product, ProductImage
from .services import (
    ProductStateError,
    add_product_images,
    create_product_with_images,
    delete_product,
    show_product_for_admin,
    update_product_with_images,
)
from .validators import normalize_product_image
from .views import product_image


TEMP_MEDIA_ROOT = tempfile.mkdtemp()


def valid_image_upload(name="product.jpg"):
    buffer = BytesIO()
    Image.new("RGB", (32, 32), color=(120, 40, 20)).save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ProductSecurityTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        cache.clear()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        Path(TEMP_MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
        self.seller = User.objects.create_user(username="seller", password="StrongPass123!")
        self.other = User.objects.create_user(username="other", password="StrongPass123!")
        self.product = Product.objects.create(
            seller=self.seller,
            title="Clean notebook",
            description="Used but safe",
            category=Product.Category.BOOKS,
            price=5000,
        )

    def test_only_owner_can_update_product(self):
        self.client.force_login(self.other)

        response = self.client.get(reverse("product_update", kwargs={"public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_regular_user_sees_report_actions_but_not_admin_block_action(self):
        self.client.force_login(self.other)

        response = self.client.get(self.product.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "상품 신고")
        self.assertContains(response, "판매자 신고")
        self.assertNotContains(response, "관리자 계정 정지")

    def test_superuser_can_report_and_open_admin_block_action_with_active_report(self):
        admin_user = User.objects.create_superuser(username="marketadmin", password="StrongPass123!")
        Report.objects.create(reporter=self.other, target_product=self.product, reason=Report.Reason.FRAUD)
        self.client.force_login(admin_user)

        response = self.client.get(self.product.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "상품 신고")
        self.assertContains(response, "관리자 계정 정지")

    def test_product_update_rejects_request_without_any_changes(self):
        self.client.force_login(self.seller)
        before_updated_at = self.product.updated_at

        response = self.client.post(
            reverse("product_update", kwargs={"public_id": self.product.public_id}),
            data={
                "title": self.product.title,
                "description": self.product.description,
                "category": self.product.category,
                "price": self.product.price,
            },
        )

        self.product.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "수정된 내용이 없습니다.")
        self.assertEqual(self.product.updated_at, before_updated_at)
        self.assertFalse(AuditLog.objects.filter(action="product.update").exists())

    def test_product_update_page_keeps_existing_image_preview(self):
        image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"existing image", name="existing.jpg"),
            order=0,
            content_sha256="a" * 64,
        )
        self.client.force_login(self.seller)

        response = self.client.get(
            reverse("product_update", kwargs={"public_id": self.product.public_id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("product_image", kwargs={"public_id": image.public_id}))
        self.assertContains(response, "현재 등록된 이미지")

    def test_owner_cannot_update_admin_hidden_product(self):
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        self.client.force_login(self.seller)

        response = self.client.post(
            reverse("product_update", kwargs={"public_id": self.product.public_id}),
            data={
                "title": "Updated title",
                "description": "Owner can edit text but cannot force status.",
                "category": Product.Category.BOOKS,
                "price": 6000,
            },
        )

        self.product.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.product.moderation_status, Product.ModerationStatus.HIDDEN)

    def test_owner_cannot_delete_admin_hidden_product(self):
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        self.client.force_login(self.seller)

        response = self.client.post(reverse("product_delete", kwargs={"public_id": self.product.public_id}))

        self.product.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.product.moderation_status, Product.ModerationStatus.HIDDEN)

    def test_product_update_service_rolls_back_fields_and_files_when_image_save_fails(self):
        original_create = ProductImage.objects.create
        calls = 0

        def create_then_fail(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                return original_create(**kwargs)
            raise RuntimeError("simulated image save failure")

        with patch("apps.products.services.ProductImage.objects.create", side_effect=create_then_fail):
            with self.assertRaises(RuntimeError):
                update_product_with_images(
                    product=self.product,
                    user=self.seller,
                    cleaned_data={
                        "title": "Partially saved title",
                        "description": "This should not persist.",
                        "category": Product.Category.BOOKS,
                        "price": 6000,
                    },
                    files=[valid_image_upload("one.jpg"), valid_image_upload("two.jpg")],
                )

        self.product.refresh_from_db()
        self.assertEqual(self.product.title, "Clean notebook")
        self.assertEqual(self.product.description, "Used but safe")
        self.assertEqual(self.product.price, 5000)
        self.assertEqual(self.product.images.count(), 0)
        self.assertFalse(AuditLog.objects.filter(action="product.update").exists())
        self.assertFalse([path for path in Path(settings.MEDIA_ROOT).rglob("*") if path.is_file()])

    def test_product_create_service_rolls_back_when_image_save_fails(self):
        original_create = ProductImage.objects.create
        calls = 0

        def create_then_fail(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                return original_create(**kwargs)
            raise RuntimeError("simulated image save failure")

        with patch("apps.products.services.ProductImage.objects.create", side_effect=create_then_fail):
            with self.assertRaises(RuntimeError):
                create_product_with_images(
                    seller=self.seller,
                    cleaned_data={
                        "title": "Atomic product",
                        "description": "Rollback all writes",
                        "category": Product.Category.BOOKS,
                        "price": 7000,
                    },
                    files=[valid_image_upload("one.jpg"), valid_image_upload("two.jpg")],
                )

        self.assertFalse(Product.objects.filter(title="Atomic product").exists())
        self.assertFalse(ProductImage.objects.filter(product__title="Atomic product").exists())
        self.assertFalse([path for path in Path(settings.MEDIA_ROOT).rglob("*") if path.is_file()])

    def test_create_rejects_too_many_images_before_decode(self):
        files = [SimpleUploadedFile(f"{index}.jpg", b"not decoded") for index in range(6)]

        with patch("apps.products.services.normalize_product_image") as normalize:
            with self.assertRaises(ValidationError):
                create_product_with_images(
                    seller=self.seller,
                    cleaned_data={
                        "title": "Too many",
                        "description": "Reject before decode",
                        "category": Product.Category.BOOKS,
                        "price": 7000,
                    },
                    files=files,
                )

        normalize.assert_not_called()

    def test_update_rejects_too_many_images_before_decode(self):
        files = [SimpleUploadedFile(f"{index}.jpg", b"not decoded") for index in range(6)]

        with patch("apps.products.services.normalize_product_image") as normalize:
            with self.assertRaises(ValidationError):
                add_product_images(product_id=self.product.id, user=self.seller, files=files)

        normalize.assert_not_called()

    def test_update_rejects_total_image_limit_before_decode(self):
        for index in range(5):
            ProductImage.objects.create(
                product=self.product,
                image=ContentFile(b"old", name=f"old-{index}.jpg"),
                order=index,
                content_sha256=f"{index}" * 64,
            )
        files = [SimpleUploadedFile("extra.jpg", b"not decoded")]

        with patch("apps.products.services.normalize_product_image") as normalize:
            with self.assertRaises(ValidationError):
                update_product_with_images(
                    product=self.product,
                    user=self.seller,
                    cleaned_data={
                        "title": "Updated title",
                        "description": "Reject total image overflow before decode.",
                        "category": Product.Category.BOOKS,
                        "price": 6000,
                    },
                    files=files,
                )

        normalize.assert_not_called()

    def test_product_create_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.seller)

        response = client.post(
            reverse("product_create"),
            data={
                "title": "CSRF probe",
                "description": "Should be rejected without token",
                "category": Product.Category.ETC,
                "price": 1000,
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_image_validator_accepts_real_image_and_rejects_fake_image(self):
        normalized, digest = normalize_product_image(valid_image_upload())

        self.assertTrue(normalized.name.endswith(".jpg"))
        self.assertEqual(len(digest), 64)

        fake = SimpleUploadedFile("payload.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")
        with self.assertRaises(ValidationError):
            normalize_product_image(fake)

    def test_search_uses_whitelisted_sort_fallback(self):
        cache.clear()
        response = self.client.get(reverse("product_list"), {"sort": "price;drop table"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Clean notebook")
        self.assertNotContains(response, "검색 초기화")

    def test_product_search_shows_result_count_filters_and_empty_reset(self):
        response = self.client.get(reverse("product_list"), {"q": "missing", "category": Product.Category.BOOKS})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "검색어: missing")
        self.assertContains(response, "카테고리: 도서")
        self.assertContains(response, "<strong>0개</strong>의 상품", html=False)
        self.assertContains(response, "검색 조건과 일치하는 상품이 없습니다.")
        self.assertContains(response, "검색 조건 초기화")

    def test_my_products_shows_only_owned_products(self):
        Product.objects.create(
            seller=self.other,
            title="Other user's item",
            description="Should not be listed",
            category=Product.Category.ETC,
            price=1000,
        )
        self.client.force_login(self.seller)

        response = self.client.get(reverse("product_my_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Clean notebook")
        self.assertNotContains(response, "Other user's item")

    def test_product_search_is_rate_limited(self):
        cache.clear()

        with patch("apps.core.ratelimit.time.time", return_value=1_000_000):
            for index in range(60):
                response = self.client.get(reverse("product_list"), {"q": f"notebook {index}"})
                self.assertEqual(response.status_code, 200)

            response = self.client.get(reverse("product_list"), {"q": "notebook overflow"})

        self.assertEqual(response.status_code, 429)

    def test_product_list_uses_stable_tie_breaker_for_same_price(self):
        first = Product.objects.create(
            seller=self.seller,
            title="Same price first",
            description="Tie breaker first",
            category=Product.Category.ETC,
            price=7777,
        )
        second = Product.objects.create(
            seller=self.seller,
            title="Same price second",
            description="Tie breaker second",
            category=Product.Category.ETC,
            price=7777,
        )
        fixed_time = timezone.now()
        Product.objects.filter(pk__in=[first.pk, second.pk]).update(created_at=fixed_time)

        response = self.client.get(reverse("product_list"), {"sort": "price_low"})

        product_ids = [product.id for product in response.context["page_obj"].object_list if product.price == 7777]
        self.assertEqual(product_ids, sorted(product_ids))

    def test_product_update_is_rate_limited(self):
        cache.clear()
        self.client.force_login(self.seller)

        for index in range(20):
            response = self.client.post(
                reverse("product_update", kwargs={"public_id": self.product.public_id}),
                data={
                    "title": f"Updated title {index}",
                    "description": "Rate limited updates still validate before the limit is reached.",
                    "category": Product.Category.BOOKS,
                    "price": 6000,
                },
            )
            self.assertEqual(response.status_code, 302)

        response = self.client.post(
            reverse("product_update", kwargs={"public_id": self.product.public_id}),
            data={
                "title": "Blocked update",
                "description": "This request should be rate limited.",
                "category": Product.Category.BOOKS,
                "price": 6000,
            },
        )

        self.assertEqual(response.status_code, 429)

    def test_suspended_seller_product_is_hidden_from_public_views(self):
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])

        list_response = self.client.get(reverse("product_list"))
        detail_response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertNotContains(list_response, "Clean notebook")
        self.assertEqual(detail_response.status_code, 404)

    def test_staff_needs_restricted_review_permission_for_suspended_seller_product(self):
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])
        staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True)
        self.client.force_login(staff)

        denied = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        permission = Permission.objects.get(codename="review_restricted_product", content_type__app_label="products")
        staff.user_permissions.add(permission)
        allowed = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertEqual(denied.status_code, 404)
        self.assertEqual(allowed.status_code, 200)
        self.assertContains(allowed, "관리자 조사 모드")
        self.assertNotContains(allowed, "판매자와 대화하기")
        self.assertNotContains(allowed, "상품 신고")
        self.assertNotContains(allowed, "판매자 신고")
        self.assertTrue(
            AuditLog.objects.filter(
                actor=staff,
                action="admin.product_restricted_view",
                target=str(self.product.public_id),
            ).exists(),
        )

    def test_product_detail_uses_full_sanction_permission_for_admin_block_button(self):
        reporter = User.objects.create_user(username="buttonreporter", password="StrongPass123!")
        staff = User.objects.create_user(username="partialmoderator", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
        )
        Report.objects.create(reporter=reporter, target_product=self.product, reason=Report.Reason.FRAUD)
        self.client.force_login(staff)

        response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "관리자 계정 정지")

        staff.user_permissions.add(
            Permission.objects.get(codename="view_report", content_type__app_label="moderation"),
            Permission.objects.get(codename="change_report", content_type__app_label="moderation"),
        )
        response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertContains(response, "관리자 계정 정지")

    def test_non_staff_with_restricted_review_permission_cannot_view_restricted_product(self):
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])
        user = User.objects.create_user(username="notstaff", password="StrongPass123!")
        permission = Permission.objects.get(codename="review_restricted_product", content_type__app_label="products")
        user.user_permissions.add(permission)
        self.client.force_login(user)

        response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_mark_sold_requires_post_and_hides_product_from_public_list(self):
        self.client.force_login(self.seller)

        confirm_response = self.client.get(reverse("product_sold_confirm", kwargs={"public_id": self.product.public_id}))
        get_response = self.client.get(reverse("product_mark_sold", kwargs={"public_id": self.product.public_id}))
        post_response = self.client.post(reverse("product_mark_sold", kwargs={"public_id": self.product.public_id}))
        list_response = self.client.get(reverse("product_list"))

        self.product.refresh_from_db()
        self.assertEqual(confirm_response.status_code, 200)
        self.assertContains(confirm_response, "판매 완료로 변경할까요?")
        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(post_response.status_code, 302)
        self.assertEqual(self.product.status, Product.Status.SOLD)
        self.assertNotContains(list_response, "Clean notebook")

    def test_sold_product_cannot_be_updated(self):
        self.product.status = Product.Status.SOLD
        self.product.save(update_fields=["status"])
        self.client.force_login(self.seller)

        response = self.client.post(
            reverse("product_update", kwargs={"public_id": self.product.public_id}),
            data={
                "title": "Updated sold title",
                "description": "Sold product should not change.",
                "category": Product.Category.BOOKS,
                "price": 6000,
            },
        )

        self.product.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.product.title, "Clean notebook")

    def test_superuser_without_active_report_does_not_see_admin_block_action(self):
        admin_user = User.objects.create_superuser(username="marketadmin2", password="StrongPass123!")
        self.client.force_login(admin_user)

        response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "관리자 계정 정지")

    def test_image_validator_rejects_svg_and_large_pixel_image(self):
        svg = SimpleUploadedFile("payload.svg", b"<svg></svg>", content_type="image/svg+xml")
        with self.assertRaises(ValidationError):
            normalize_product_image(svg)

        buffer = BytesIO()
        Image.new("RGB", (4500, 4500), color=(255, 255, 255)).save(buffer, format="JPEG")
        huge = SimpleUploadedFile("huge.jpg", buffer.getvalue(), content_type="image/jpeg")
        with self.assertRaises(ValidationError):
            normalize_product_image(huge)

    def test_image_order_uses_max_existing_order_not_count(self):
        ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"old", name="old.jpg"),
            order=4,
            content_sha256="a" * 64,
        )

        add_product_images(product_id=self.product.id, user=self.seller, files=[valid_image_upload("new.jpg")])

        self.assertTrue(self.product.images.filter(order=5).exists())

    def test_product_image_templates_use_protected_url_and_direct_media_url_is_not_served(self):
        image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"protected image", name="protected.jpg"),
            order=0,
            content_sha256="b" * 64,
        )
        protected_url = reverse("product_image", kwargs={"public_id": image.public_id})

        list_response = self.client.get(reverse("product_list"))
        detail_response = self.client.get(reverse("product_detail", kwargs={"public_id": self.product.public_id}))
        direct_media_response = self.client.get(image.image.url)

        self.assertContains(list_response, protected_url)
        self.assertContains(detail_response, protected_url)
        self.assertNotContains(list_response, image.image.url)
        self.assertEqual(direct_media_response.status_code, 404)

    def test_hidden_product_image_is_not_public(self):
        image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"hidden image", name="hidden.jpg"),
            order=0,
            content_sha256="c" * 64,
        )
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        url = reverse("product_image", kwargs={"public_id": image.public_id})
        public_request = RequestFactory().get(url)
        public_request.user = AnonymousUser()

        with self.assertRaises(Http404):
            product_image(public_request, image.public_id)

    def test_public_product_image_skips_conversation_lookup_and_allows_short_cache(self):
        image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"public image", name="public.jpg"),
            order=0,
            content_sha256="f" * 64,
        )
        request = RequestFactory().get(reverse("product_image", kwargs={"public_id": image.public_id}))
        request.user = self.other

        def fake_file_response(file_obj, content_type):
            file_obj.close()
            return HttpResponse(b"image", content_type=content_type)

        with patch("apps.products.views.FileResponse", side_effect=fake_file_response):
            with self.assertNumQueries(1):
                response = product_image(request, image.public_id)

        self.assertEqual(response.status_code, 200)
        self.assertIn("max-age=300", response["Cache-Control"])
        self.assertNotIn("no-store", response["Cache-Control"])

    def test_product_image_rejects_unsafe_methods(self):
        image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"public image", name="public-post.jpg"),
            order=0,
            content_sha256="7" * 64,
        )

        response = self.client.post(reverse("product_image", kwargs={"public_id": image.public_id}))

        self.assertEqual(response.status_code, 405)

    def test_product_and_image_admin_are_not_deletable(self):
        self.assertFalse(ProductAdmin(Product, None).has_delete_permission(None))
        self.assertFalse(ProductAdmin(Product, None).has_add_permission(None))
        self.assertFalse(ProductImageAdmin(ProductImage, None).has_delete_permission(None))

    def test_non_superuser_product_admin_requires_restricted_review_permission_for_hidden_products(self):
        staff = User.objects.create_user(username="adminviewer", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_product", content_type__app_label="products"))
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden admin item",
            description="Should not be visible in product admin",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        request = RequestFactory().get("/admin/products/product/")
        request.user = staff
        product_admin = ProductAdmin(Product, AdminSite())

        self.assertIn(self.product, list(product_admin.get_queryset(request)))
        self.assertNotIn(hidden_product, list(product_admin.get_queryset(request)))
        self.assertFalse(product_admin.has_view_permission(request, hidden_product))

    def test_product_moderator_can_review_and_show_hidden_active_products(self):
        staff = User.objects.create_user(username="productmoderator", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="view_product", content_type__app_label="products"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
            Permission.objects.get(codename="review_restricted_product", content_type__app_label="products"),
        )
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden review item",
            description="Moderator should be able to restore this",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        request = RequestFactory().post("/admin/products/product/")
        request.user = staff
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        product_admin = ProductAdmin(Product, AdminSite())

        self.assertIn(hidden_product, list(product_admin.get_queryset(request)))
        self.assertTrue(product_admin.has_view_permission(request, hidden_product))
        show_product_for_admin(
            product_id=hidden_product.pk,
            request=request,
            reason="신고 재검토 결과 공개 가능",
        )

        hidden_product.refresh_from_db()
        self.assertEqual(hidden_product.moderation_status, Product.ModerationStatus.VISIBLE)
        self.assertTrue(
            AuditLog.objects.filter(action="admin.product_show", target=str(hidden_product.public_id)).exists()
        )

    def test_product_show_requires_reason_and_no_active_product_report(self):
        admin_user = User.objects.create_superuser(username="rootshowguard", password="StrongPass123!")
        reporter = User.objects.create_user(username="showguardreporter", password="StrongPass123!")
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden guarded item",
            description="Open report should block restore",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        request = RequestFactory().post("/admin/products/product/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        with self.assertRaises(ProductStateError):
            show_product_for_admin(product_id=hidden_product.pk, request=request)

        Report.objects.create(reporter=reporter, target_product=hidden_product, reason=Report.Reason.PROHIBITED)
        with self.assertRaises(ProductStateError):
            show_product_for_admin(
                product_id=hidden_product.pk,
                request=request,
                reason="검토 중 신고가 남아 있으면 공개하면 안 됩니다.",
            )

        hidden_product.refresh_from_db()
        self.assertEqual(hidden_product.moderation_status, Product.ModerationStatus.HIDDEN)

    def test_product_admin_show_action_is_not_exposed_without_reason_form(self):
        staff = User.objects.create_user(username="httpmoderator", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="view_product", content_type__app_label="products"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
            Permission.objects.get(codename="review_restricted_product", content_type__app_label="products"),
        )
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden action item",
            description="HTTP action should restore this",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        self.client.force_login(staff)

        list_response = self.client.get(reverse("admin:products_product_changelist"))
        hidden_product.refresh_from_db()
        self.assertEqual(list_response.status_code, 200)
        self.assertNotContains(list_response, 'value="show_products"')
        self.assertEqual(hidden_product.moderation_status, Product.ModerationStatus.HIDDEN)

    def test_product_admin_hidden_detail_view_is_audited_for_non_superuser(self):
        staff = User.objects.create_user(username="hiddenviewer", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(codename="view_product", content_type__app_label="products"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
            Permission.objects.get(codename="review_restricted_product", content_type__app_label="products"),
        )
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden detail item",
            description="Admin detail access should be audited",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        self.client.force_login(staff)

        response = self.client.get(reverse("admin:products_product_change", args=[hidden_product.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=staff,
                action="admin.product_restricted_view",
                target=str(hidden_product.public_id),
            ).exists()
        )

    def test_product_admin_hidden_detail_view_is_audited_for_superuser(self):
        admin_user = User.objects.create_superuser(username="rootsuperview", password="StrongPass123!")
        hidden_product = Product.objects.create(
            seller=self.seller,
            title="Hidden superuser item",
            description="Superuser detail access should be audited",
            category=Product.Category.ETC,
            price=1000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin:products_product_change", args=[hidden_product.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=admin_user,
                action="admin.product_restricted_view",
                target=str(hidden_product.public_id),
            ).exists()
        )

    def test_product_admin_hide_preserves_sold_sale_status(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        self.product.status = Product.Status.SOLD
        self.product.save(update_fields=["status"])
        request = RequestFactory().post("/admin/products/product/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        ProductAdmin(Product, AdminSite()).hide_products(request, Product.objects.filter(pk=self.product.pk))

        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.SOLD)
        self.assertEqual(self.product.moderation_status, Product.ModerationStatus.HIDDEN)
        self.assertTrue(AuditLog.objects.filter(action="admin.product_hide", target=str(self.product.public_id)).exists())

    def test_product_admin_moderation_actions_require_dedicated_permission(self):
        staff = User.objects.create_user(username="productstaff", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="change_product", content_type__app_label="products"))
        request = RequestFactory().post("/admin/products/product/")
        request.user = staff
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        product_admin = ProductAdmin(Product, AdminSite())

        self.assertNotIn("hide_products", product_admin.get_actions(request))
        product_admin.hide_products(request, Product.objects.filter(pk=self.product.pk))

        self.product.refresh_from_db()
        self.assertEqual(self.product.moderation_status, Product.ModerationStatus.VISIBLE)
        self.assertFalse(AuditLog.objects.filter(action="admin.product_hide").exists())

    def test_admin_cannot_show_product_for_suspended_seller(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        self.seller.status = User.Status.SUSPENDED
        self.seller.save(update_fields=["status"])
        self.product.moderation_status = Product.ModerationStatus.HIDDEN
        self.product.save(update_fields=["moderation_status"])
        request = RequestFactory().post("/admin/products/product/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        with self.assertRaises(ProductStateError):
            show_product_for_admin(product_id=self.product.id, request=request, reason="판매자 상태 확인 후 공개")

    def test_product_delete_rolls_back_when_audit_log_fails(self):
        request = RequestFactory().post("/products/delete/")
        request.user = self.seller
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        with patch("apps.products.services.audit_event", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                delete_product(product_id=self.product.id, seller=self.seller, request=request)

        self.product.refresh_from_db()
        self.assertEqual(self.product.status, Product.Status.ACTIVE)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ProductImageAccessTransactionTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        Path(TEMP_MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
        self.seller = User.objects.create_user(username="seller", password="StrongPass123!")
        self.product = Product.objects.create(
            seller=self.seller,
            title="Hidden item",
            description="Seller can still inspect evidence",
            category=Product.Category.BOOKS,
            price=5000,
            moderation_status=Product.ModerationStatus.HIDDEN,
        )
        self.image = ProductImage.objects.create(
            product=self.product,
            image=ContentFile(b"hidden image", name="hidden.jpg"),
            order=0,
            content_sha256="e" * 64,
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def test_hidden_product_image_is_available_to_seller_through_protected_view(self):
        self.client.force_login(self.seller)

        def fake_file_response(file_obj, content_type):
            file_obj.close()
            return HttpResponse(b"image", content_type=content_type)

        with patch("apps.products.views.FileResponse", side_effect=fake_file_response):
            response = self.client.get(reverse("product_image", kwargs={"public_id": self.image.public_id}))

        self.assertEqual(response.status_code, 200)
