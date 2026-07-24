from django.contrib import admin, messages

from apps.core.services import audit_event

from .models import Product, ProductImage
from .services import ProductStateError, hide_product_for_admin, show_product_for_admin


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0
    readonly_fields = ("content_sha256", "created_at")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("title", "seller", "category", "price", "status", "moderation_status", "created_at")
    list_filter = ("status", "moderation_status", "category", "created_at")
    search_fields = ("title", "description", "seller__username")
    readonly_fields = (
        "public_id",
        "seller",
        "title",
        "description",
        "category",
        "price",
        "status",
        "moderation_status",
        "created_at",
        "updated_at",
    )
    inlines = [ProductImageInline]
    actions = ["hide_products"]

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("seller")
        if request.user.is_superuser:
            return queryset
        queryset = queryset.filter(
            status=Product.Status.ACTIVE,
            seller__status="active",
            seller__is_active=True,
        )
        if not request.user.has_perm("products.review_restricted_product"):
            queryset = queryset.filter(moderation_status=Product.ModerationStatus.VISIBLE)
        return queryset

    def has_view_permission(self, request, obj=None):
        if obj is not None and not request.user.is_superuser:
            if (
                obj.status != Product.Status.ACTIVE
                or obj.seller.status != "active"
                or not obj.seller.is_active
            ):
                return False
            if (
                obj.moderation_status == Product.ModerationStatus.HIDDEN
                and not request.user.has_perm("products.review_restricted_product")
            ):
                return False
        return super().has_view_permission(request, obj)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        product = self.get_object(request, object_id)
        if (
            product is not None
            and (
                product.status != Product.Status.ACTIVE
                or product.moderation_status == Product.ModerationStatus.HIDDEN
                or product.seller.status != "active"
                or not product.seller.is_active
            )
        ):
            audit_event(
                request,
                "admin.product_restricted_view",
                target=str(product.public_id),
                metadata={
                    "source": "django_admin",
                    "status": product.status,
                    "moderation_status": product.moderation_status,
                },
            )
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.action(permissions=["moderate"], description="선택한 상품 숨김")
    def hide_products(self, request, queryset):
        for product_id in queryset.values_list("pk", flat=True):
            try:
                hide_product_for_admin(product_id=product_id, request=request)
            except ProductStateError as exc:
                messages.warning(request, exc.messages[0], fail_silently=True)

    @admin.action(permissions=["moderate"], description="숨김 상품 공개")
    def show_products(self, request, queryset):
        for product_id in queryset.values_list("pk", flat=True):
            try:
                show_product_for_admin(product_id=product_id, request=request)
            except ProductStateError as exc:
                messages.warning(request, exc.messages[0], fail_silently=True)

    def has_moderate_permission(self, request):
        return request.user.has_perm("products.moderate_product")

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.has_perm("products.moderate_product"):
            actions.pop("hide_products", None)
        actions.pop("show_products", None)
        return actions


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "order", "content_sha256", "created_at")
    readonly_fields = ("product", "image", "order", "content_sha256", "created_at")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
