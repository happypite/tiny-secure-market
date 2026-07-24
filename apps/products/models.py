import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse


class Product(models.Model):
    class Category(models.TextChoices):
        DIGITAL = "digital", "디지털"
        FASHION = "fashion", "패션"
        BOOKS = "books", "도서"
        LIVING = "living", "생활"
        ETC = "etc", "기타"

    class Status(models.TextChoices):
        ACTIVE = "active", "판매중"
        SOLD = "sold", "판매완료"
        DELETED = "deleted", "삭제됨"

    class ModerationStatus(models.TextChoices):
        VISIBLE = "visible", "공개"
        HIDDEN = "hidden", "관리자 숨김"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="products")
    title = models.CharField(max_length=80)
    description = models.TextField(max_length=2000)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.ETC)
    price = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    moderation_status = models.CharField(
        max_length=20,
        choices=ModerationStatus.choices,
        default=ModerationStatus.VISIBLE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("moderate_product", "Can moderate product visibility"),
            ("review_restricted_product", "Can review restricted product details"),
        ]
        indexes = [
            models.Index(fields=["status", "moderation_status", "created_at"]),
            models.Index(fields=["category", "status", "moderation_status"]),
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(price__gte=0) & models.Q(price__lte=100_000_000),
                name="valid_product_price",
            ),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("product_detail", kwargs={"public_id": self.public_id})

    def is_visible_to(self, user):
        seller_active = self.seller.status == "active" and self.seller.is_active
        if (
            self.status == self.Status.ACTIVE
            and self.moderation_status == self.ModerationStatus.VISIBLE
            and seller_active
        ):
            return True
        if user.is_authenticated and user == self.seller and self.status != self.Status.DELETED:
            return True
        if user.is_authenticated and user.is_staff and user.has_perm("products.review_restricted_product"):
            return True
        return False


class ProductImage(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/%Y/%m/")
    order = models.PositiveSmallIntegerField(default=0)
    content_sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["product", "order"], name="unique_product_image_order"),
        ]

    def __str__(self):
        return f"{self.product} image {self.order}"
