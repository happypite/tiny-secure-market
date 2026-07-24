import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.views.decorators.http import require_POST, require_safe

from apps.core.decorators import active_user_required
from apps.core.ratelimit import hit_rate_limit, too_many_requests
from apps.core.services import audit_event
from apps.accounts.services import can_moderate_users
from apps.moderation.services import active_reports_for_user, can_report_product

from .forms import ProductForm
from .models import Product, ProductImage
from .services import (
    NoProductChangesError,
    ProductStateError,
    create_product_with_images,
    delete_product,
    mark_product_sold,
    update_product_with_images,
)


SORTS = {
    "newest": ("-created_at", "-id"),
    "price_low": ("price", "id"),
    "price_high": ("-price", "-id"),
}


def _error_message(exc):
    messages = getattr(exc, "messages", None)
    if messages:
        return messages[0]
    return str(exc)


def _is_publicly_visible(product):
    return (
        product.status == Product.Status.ACTIVE
        and product.moderation_status == Product.ModerationStatus.VISIBLE
        and product.seller.status == "active"
        and product.seller.is_active
    )


def _can_view_as_product_reviewer(user):
    return (
        getattr(user, "is_authenticated", False)
        and user.is_staff
        and user.has_perm("products.review_restricted_product")
    )


def _audit_restricted_product_view(request, product, *, action="admin.product_restricted_view"):
    if _can_view_as_product_reviewer(request.user) and not _is_publicly_visible(product):
        audit_event(request, action, target=str(product.public_id))


def _product_list_url(request, **updates):
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in updates.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    query_string = params.urlencode()
    url = reverse("product_list")
    return f"{url}?{query_string}" if query_string else url


def product_list(request):
    is_search_request = any(
        request.GET.get(param, "").strip()
        for param in ("q", "category", "sort")
    )
    if is_search_request and hit_rate_limit(request, scope="product_search", limit=60, window_seconds=60):
        return too_many_requests(window_seconds=60)

    products = Product.objects.select_related("seller").prefetch_related(
        Prefetch("images", to_attr="prefetched_images"),
    ).filter(
        status=Product.Status.ACTIVE,
        moderation_status=Product.ModerationStatus.VISIBLE,
        seller__status="active",
        seller__is_active=True,
    )
    query = " ".join(request.GET.get("q", "").split())[:100]
    category = request.GET.get("category", "").strip()
    sort = request.GET.get("sort", "newest").strip()

    if query:
        products = products.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if category in Product.Category.values:
        products = products.filter(category=category)
    normalized_sort = sort if sort in SORTS else "newest"
    products = products.order_by(*SORTS[normalized_sort])
    active_category_label = dict(Product.Category.choices).get(category, "")
    has_active_filters = bool(query or category in Product.Category.values or normalized_sort != "newest")

    paginator = Paginator(products, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "products/product_list.html",
        {
            "page_obj": page_obj,
            "query": query,
            "category": category,
            "sort": normalized_sort,
            "categories": Product.Category.choices,
            "active_category_label": active_category_label,
            "has_active_filters": has_active_filters,
            "result_count": paginator.count,
            "clear_query_url": _product_list_url(request, q=None),
            "clear_category_url": _product_list_url(request, category=None),
            "clear_sort_url": _product_list_url(request, sort=None),
        },
    )


def product_detail(request, public_id):
    product = get_object_or_404(Product.objects.select_related("seller"), public_id=public_id)
    if not product.is_visible_to(request.user):
        raise Http404
    _audit_restricted_product_view(request, product)
    is_publicly_visible = _is_publicly_visible(product)
    is_restricted_review = (
        not is_publicly_visible
        and _can_view_as_product_reviewer(request.user)
        and request.user != product.seller
    )
    can_start_conversation = (
        is_publicly_visible
        and request.user.is_authenticated
        and request.user != product.seller
    )
    can_report_current_product = (
        not is_restricted_review
        and request.user.is_authenticated
        and can_report_product(request.user, product)
    )
    can_report_seller = (
        not is_restricted_review
        and is_publicly_visible
        and request.user.is_authenticated
        and request.user != product.seller
    )
    can_moderator_block_seller = (
        not is_restricted_review
        and can_moderate_users(request.user)
        and active_reports_for_user(product.seller).exists()
    )
    return render(
        request,
        "products/product_detail.html",
        {
            "product": product,
            "is_restricted_review": is_restricted_review,
            "can_start_conversation": can_start_conversation,
            "can_report_product": can_report_current_product,
            "can_report_seller": can_report_seller,
            "can_moderator_block_seller": can_moderator_block_seller,
        },
    )


@require_safe
def product_image(request, public_id):
    image = get_object_or_404(
        ProductImage.objects.select_related("product", "product__seller"),
        public_id=public_id,
    )
    product = image.product
    public_access = _is_publicly_visible(product)
    if public_access:
        participant_access = False
    else:
        participant_access = (
            request.user.is_authenticated
            and product.conversations.filter(
                Q(buyer=request.user) | Q(seller=request.user),
            ).exists()
        )
        if not product.is_visible_to(request.user) and not participant_access:
            raise Http404
    _audit_restricted_product_view(request, product, action="admin.product_restricted_image_view")
    content_type, _encoding = mimetypes.guess_type(image.image.name)
    try:
        image_file = image.image.open("rb")
    except FileNotFoundError:
        raise Http404
    response = FileResponse(image_file, content_type=content_type or "application/octet-stream")
    if public_access:
        patch_cache_control(response, private=True, max_age=300)
    else:
        patch_cache_control(response, private=True, no_cache=True, no_store=True, must_revalidate=True)
        response["Pragma"] = "no-cache"
        response["Expires"] = "0"
    return response


@active_user_required
def my_products(request):
    products = Product.objects.prefetch_related(
        Prefetch("images", to_attr="prefetched_images"),
    ).filter(seller=request.user)
    page_obj = Paginator(products, 12).get_page(request.GET.get("page"))
    return render(request, "products/my_products.html", {"page_obj": page_obj})


@active_user_required
def product_create(request):
    if request.method == "POST":
        if hit_rate_limit(request, scope="product_create", limit=10, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        form = ProductForm(request.POST)
        files = request.FILES.getlist("images")
        if form.is_valid():
            try:
                product = create_product_with_images(
                    seller=request.user,
                    cleaned_data=form.cleaned_data,
                    files=files,
                    request=request,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "상품이 등록되었습니다.")
                return redirect(product)
    else:
        form = ProductForm()
    return render(request, "products/product_form.html", {"form": form, "mode": "create"})


@active_user_required
def product_update(request, public_id):
    product = get_object_or_404(Product, public_id=public_id, seller=request.user)
    if product.status != Product.Status.ACTIVE or product.moderation_status != Product.ModerationStatus.VISIBLE:
        raise PermissionDenied("판매 중이고 공개된 상품만 수정할 수 있습니다.")
    if request.method == "POST":
        if hit_rate_limit(request, scope="product_update", limit=20, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        form = ProductForm(request.POST, instance=product)
        files = request.FILES.getlist("images")
        if form.is_valid():
            try:
                product = update_product_with_images(
                    product=product,
                    user=request.user,
                    cleaned_data=form.cleaned_data,
                    files=files,
                    request=request,
                )
            except NoProductChangesError as exc:
                form.add_error(None, _error_message(exc))
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "상품이 수정되었습니다.")
                return redirect(product)
    else:
        form = ProductForm(instance=product)
    return render(request, "products/product_form.html", {"form": form, "product": product, "mode": "update"})


@login_required
def product_delete_confirm(request, public_id):
    product = get_object_or_404(Product, public_id=public_id, seller=request.user)
    if product.status != Product.Status.ACTIVE or product.moderation_status != Product.ModerationStatus.VISIBLE:
        raise PermissionDenied("판매 중이고 공개된 상품만 삭제할 수 있습니다.")
    return render(request, "products/product_confirm_delete.html", {"product": product})


@login_required
def product_sold_confirm(request, public_id):
    product = get_object_or_404(Product, public_id=public_id, seller=request.user)
    if product.status != Product.Status.ACTIVE or product.moderation_status != Product.ModerationStatus.VISIBLE:
        raise PermissionDenied("판매 중이고 공개된 상품만 판매 완료로 변경할 수 있습니다.")
    return render(request, "products/product_confirm_sold.html", {"product": product})


@require_POST
@active_user_required
def product_delete(request, public_id):
    product = get_object_or_404(Product, public_id=public_id, seller=request.user)
    try:
        delete_product(product_id=product.id, seller=request.user, request=request)
    except ProductStateError as exc:
        raise PermissionDenied(_error_message(exc))
    messages.success(request, "상품이 삭제 처리되었습니다.")
    return redirect("product_list")


@require_POST
@active_user_required
def product_mark_sold(request, public_id):
    product = get_object_or_404(Product, public_id=public_id, seller=request.user)
    try:
        product = mark_product_sold(product_id=product.id, seller=request.user, request=request)
    except ProductStateError as exc:
        raise PermissionDenied(_error_message(exc))
    messages.success(request, "상품을 판매 완료로 변경했습니다.")
    return redirect(product)
