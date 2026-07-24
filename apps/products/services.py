import logging

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.services import audit_event
from apps.moderation.models import ProductModerationAction, Report

from .models import Product, ProductImage
from .validators import MAX_IMAGES_PER_PRODUCT, normalize_product_image


logger = logging.getLogger(__name__)


class ProductStateError(ValidationError):
    pass


class NoProductChangesError(ValidationError):
    pass


def _can_moderate_product(actor):
    return (
        actor is not None
        and getattr(actor, "is_authenticated", False)
        and actor.is_active
        and actor.is_staff
        and actor.has_perm("products.moderate_product")
    )


def create_product_with_images(*, seller, cleaned_data, files, request=None):
    files = list(files)
    _reject_too_many_new_files(files)
    normalized = [normalize_product_image(uploaded) for uploaded in files]
    saved_files = []
    try:
        with transaction.atomic():
            product = Product.objects.create(
                seller=seller,
                title=cleaned_data["title"],
                description=cleaned_data["description"],
                category=cleaned_data["category"],
                price=cleaned_data["price"],
                status=Product.Status.ACTIVE,
                moderation_status=Product.ModerationStatus.VISIBLE,
            )
            _create_normalized_images(product, normalized, saved_files)
            if request is not None:
                audit_event(request, "product.create", target=str(product.public_id))
            return product
    except Exception:
        _cleanup_saved_files(saved_files)
        raise


def add_product_images(*, product_id, user, files):
    files = list(files)
    _reject_too_many_new_files(files)
    current_count = ProductImage.objects.filter(product_id=product_id).count()
    _reject_total_image_overflow(current_count, len(files))
    normalized = [normalize_product_image(uploaded) for uploaded in files]
    saved_files = []
    try:
        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=product_id, seller=user)
            _ensure_product_editable(product)
            _create_normalized_images(product, normalized, saved_files)
            return product
    except Exception:
        _cleanup_saved_files(saved_files)
        raise


def update_product_with_images(*, product, user, cleaned_data, files, request=None):
    files = list(files)
    _reject_too_many_new_files(files)
    current_count = product.images.count()
    _reject_total_image_overflow(current_count, len(files))
    normalized = [normalize_product_image(uploaded) for uploaded in files]
    saved_files = []
    try:
        with transaction.atomic():
            locked_product = Product.objects.select_for_update().get(pk=product.pk, seller=user)
            _ensure_product_editable(locked_product)

            field_names = ("title", "description", "category", "price")
            changed_fields = [
                field_name
                for field_name in field_names
                if getattr(locked_product, field_name) != cleaned_data[field_name]
            ]
            if not changed_fields and not normalized:
                raise NoProductChangesError("수정된 내용이 없습니다.")

            for field_name in changed_fields:
                setattr(locked_product, field_name, cleaned_data[field_name])
            if changed_fields:
                locked_product.save(update_fields=[*changed_fields, "updated_at"])
            _create_normalized_images(locked_product, normalized, saved_files)
            if request is not None:
                audit_event(
                    request,
                    "product.update",
                    target=str(locked_product.public_id),
                    metadata={
                        "changed_fields": changed_fields,
                        "added_image_count": len(normalized),
                    },
                )
            return locked_product
    except Exception:
        _cleanup_saved_files(saved_files)
        raise


def delete_product(*, product_id, seller, request):
    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id, seller=seller)
        _ensure_product_editable(product)
        product.status = Product.Status.DELETED
        product.save(update_fields=["status", "updated_at"])
        audit_event(request, "product.delete", target=str(product.public_id))
        return product


def mark_product_sold(*, product_id, seller, request):
    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id, seller=seller)
        _ensure_product_editable(product)
        product.status = Product.Status.SOLD
        product.save(update_fields=["status", "updated_at"])
        audit_event(request, "product.mark_sold", target=str(product.public_id))
        return product


def hide_product_for_admin(*, product_id, request, source_report_id=None, reason=""):
    if not _can_moderate_product(getattr(request, "user", None)):
        raise ProductStateError("상품을 조치할 관리자 권한이 없습니다.")
    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id)
        before = {
            "status": product.status,
            "moderation_status": product.moderation_status,
        }
        if product.status == Product.Status.DELETED or product.moderation_status == Product.ModerationStatus.HIDDEN:
            if source_report_id:
                _record_product_moderation_action(
                    product=product,
                    action=ProductModerationAction.Action.HIDE,
                    source_report_id=source_report_id,
                    reason=reason,
                    actor=request.user,
                    before=before,
                    state_changed=False,
                )
                audit_event(
                    request,
                    "admin.product_hide_noop",
                    target=str(product.public_id),
                    metadata={
                        "before": before,
                        "after": {"status": product.status, "moderation_status": product.moderation_status},
                        "source_report_id": source_report_id,
                        "reason": (reason or "").strip(),
                    },
                )
            return product, False
        product.moderation_status = Product.ModerationStatus.HIDDEN
        product.save(update_fields=["moderation_status", "updated_at"])
        _record_product_moderation_action(
            product=product,
            action=ProductModerationAction.Action.HIDE,
            actor=request.user,
            source_report_id=source_report_id,
            reason=reason,
            before=before,
            state_changed=True,
        )
        audit_event(
            request,
            "admin.product_hide",
            target=str(product.public_id),
            metadata={
                "before": before,
                "after": {"status": product.status, "moderation_status": product.moderation_status},
                "source_report_id": source_report_id,
                "reason": (reason or "").strip(),
            },
        )
        return product, True


def show_product_for_admin(*, product_id, request, source_report_id=None, reason=""):
    if not _can_moderate_product(getattr(request, "user", None)):
        raise ProductStateError("상품을 조치할 관리자 권한이 없습니다.")
    with transaction.atomic():
        product = Product.objects.select_for_update().select_related("seller").get(pk=product_id)
        reason = (reason or "").strip()
        before = {
            "status": product.status,
            "moderation_status": product.moderation_status,
        }
        if product.status == Product.Status.DELETED or product.moderation_status == Product.ModerationStatus.VISIBLE:
            if source_report_id:
                _record_product_moderation_action(
                    product=product,
                    action=ProductModerationAction.Action.SHOW,
                    source_report_id=source_report_id,
                    reason=reason,
                    actor=request.user,
                    before=before,
                    state_changed=False,
                )
            return product, False
        if not reason:
            raise ProductStateError("상품 공개 사유를 입력하세요.")
        if product.seller.status != "active" or not product.seller.is_active:
            raise ProductStateError("정지된 판매자의 상품은 공개할 수 없습니다.")
        if (
            source_report_id is None
            and Report.objects.select_for_update(of=("self",))
            .filter(target_product=product, status__in=[Report.Status.OPEN, Report.Status.REVIEWING])
            .exists()
        ):
            raise ProductStateError("진행 중인 상품 신고가 있어 공개할 수 없습니다.")
        product.moderation_status = Product.ModerationStatus.VISIBLE
        product.save(update_fields=["moderation_status", "updated_at"])
        _record_product_moderation_action(
            product=product,
            action=ProductModerationAction.Action.SHOW,
            actor=request.user,
            source_report_id=source_report_id,
            reason=reason,
            before=before,
            state_changed=True,
        )
        audit_event(
            request,
            "admin.product_show",
            target=str(product.public_id),
            metadata={
                "before": before,
                "after": {"status": product.status, "moderation_status": product.moderation_status},
                "source_report_id": source_report_id,
                "reason": reason,
            },
        )
        return product, True


def _record_product_moderation_action(*, product, action, actor, source_report_id, reason, before, state_changed):
    return ProductModerationAction.objects.create(
        product=product,
        source_report_id=source_report_id,
        action=action,
        state_changed=state_changed,
        status_before=before["status"],
        status_after=product.status,
        moderation_status_before=before["moderation_status"],
        moderation_status_after=product.moderation_status,
        reason=(reason or "").strip(),
        actor=actor,
    )


def _reject_too_many_new_files(files):
    if len(files) > MAX_IMAGES_PER_PRODUCT:
        raise ValidationError(f"한 번에 최대 {MAX_IMAGES_PER_PRODUCT}개의 이미지만 업로드할 수 있습니다.")


def _reject_total_image_overflow(current_count, new_file_count):
    if current_count + new_file_count > MAX_IMAGES_PER_PRODUCT:
        raise ValidationError(f"상품 이미지는 최대 {MAX_IMAGES_PER_PRODUCT}장까지 업로드할 수 있습니다.")


def _ensure_product_editable(product):
    if product.status != Product.Status.ACTIVE or product.moderation_status != Product.ModerationStatus.VISIBLE:
        raise ProductStateError("판매 중이고 공개된 상품만 변경할 수 있습니다.")


def _create_normalized_images(product, normalized, saved_files):
    current_count = product.images.count()
    if current_count + len(normalized) > MAX_IMAGES_PER_PRODUCT:
        raise ValidationError(f"상품 이미지는 최대 {MAX_IMAGES_PER_PRODUCT}장까지 업로드할 수 있습니다.")
    max_order = product.images.aggregate(max_order=Max("order"))["max_order"]
    next_order = 0 if max_order is None else max_order + 1
    for offset, (content, digest) in enumerate(normalized):
        storage_name = _normalized_image_storage_name(content)
        content.seek(0)
        stored_name = default_storage.save(storage_name, content)
        saved_files.append(stored_name)
        ProductImage.objects.create(
            product=product,
            image=stored_name,
            order=next_order + offset,
            content_sha256=digest,
        )


def _normalized_image_storage_name(content):
    now = timezone.now()
    return f"products/{now:%Y/%m}/{content.name}"


def _cleanup_saved_files(saved_files):
    for name in saved_files:
        try:
            default_storage.delete(name)
        except Exception:
            logger.exception("Failed to remove orphaned product image %s", name)
