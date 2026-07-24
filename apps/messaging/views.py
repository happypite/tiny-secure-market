from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import OuterRef, Prefetch, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.decorators import active_user_required
from apps.core.ratelimit import hit_rate_limit, too_many_requests
from apps.core.services import audit_event
from apps.products.models import Product

from .forms import ConversationStartForm, MessageForm
from .models import Conversation
from .services import (
    REVIEWABLE_REPORT_STATUSES,
    can_review_conversations,
    can_send_message,
    can_view_conversation,
    get_or_create_conversation,
    send_message,
)


MESSAGES_PER_PAGE = 50
PRODUCT_CHOICES_PER_PAGE = 12


def _validation_error_message(exc):
    error_messages = getattr(exc, "messages", None)
    if error_messages:
        return error_messages[0]
    message = getattr(exc, "message", None)
    return message or str(exc)


def _conversation_last_page_url(conversation):
    message_count = conversation.messages.count()
    page_number = max(1, (message_count + MESSAGES_PER_PAGE - 1) // MESSAGES_PER_PAGE)
    base_url = reverse("conversation_detail", kwargs={"public_id": conversation.public_id})
    return f"{base_url}?page={page_number}"


@active_user_required
def conversation_list(request):
    base_conversations = Conversation.objects.select_related("product", "buyer", "seller").prefetch_related(
        Prefetch("product__images", to_attr="prefetched_images"),
    )
    my_conversations = base_conversations.filter(Q(buyer=request.user) | Q(seller=request.user)).distinct()
    review_conversations = Conversation.objects.none()
    can_review = can_review_conversations(request.user)
    if can_review:
        review_conversations = base_conversations.filter(
            messages__reports__status__in=REVIEWABLE_REPORT_STATUSES,
        ).exclude(
            Q(buyer=request.user) | Q(seller=request.user)
        ).distinct()

    if request.method == "POST":
        if hit_rate_limit(request, scope="conversation_start", limit=20, window_seconds=3600):
            return too_many_requests(window_seconds=3600)
        if hit_rate_limit(request, scope="message_send", limit=20, window_seconds=60):
            return too_many_requests(window_seconds=60)
        start_form = ConversationStartForm(request.user, request.POST)
        if start_form.is_valid():
            try:
                with transaction.atomic():
                    conversation = get_or_create_conversation(
                        start_form.cleaned_data["product"],
                        request.user,
                        request=request,
                    )
                    send_message(
                        conversation,
                        request.user,
                        start_form.cleaned_data["body"],
                        request=request,
                    )
            except ValidationError as exc:
                start_form.add_error(None, _validation_error_message(exc))
            except PermissionDenied as exc:
                start_form.add_error(None, str(exc))
            else:
                messages.success(request, "대화를 시작하고 메시지를 보냈습니다.")
                return redirect(_conversation_last_page_url(conversation))
    else:
        start_form = ConversationStartForm(request.user)

    product_query = " ".join(request.GET.get("product_query", "").split())[:100]
    if product_query and hit_rate_limit(request, scope="conversation_product_search", limit=60, window_seconds=60):
        return too_many_requests(window_seconds=60)
    available_products_qs = start_form.fields["product"].queryset.select_related("seller").prefetch_related(
        Prefetch("images", to_attr="prefetched_images"),
    )
    if product_query:
        available_products_qs = available_products_qs.filter(
            Q(title__icontains=product_query) | Q(description__icontains=product_query)
        )
    existing_conversation = Conversation.objects.filter(product=OuterRef("pk"), buyer=request.user).order_by("pk")
    available_products_qs = available_products_qs.annotate(
        existing_conversation_public_id=Subquery(existing_conversation.values("public_id")[:1])
    )
    available_products = Paginator(available_products_qs, PRODUCT_CHOICES_PER_PAGE).get_page(
        request.GET.get("product_page")
    )
    can_start_conversation = available_products.paginator.count > 0
    my_page_obj = Paginator(my_conversations, 20).get_page(request.GET.get("my_page"))
    review_page_obj = Paginator(review_conversations, 20).get_page(request.GET.get("review_page"))
    for conversation in [*my_page_obj.object_list, *review_page_obj.object_list]:
        if request.user.pk == conversation.buyer_id:
            conversation.counterpart = conversation.seller
        elif request.user.pk == conversation.seller_id:
            conversation.counterpart = conversation.buyer
        else:
            conversation.counterpart = None
    return render(
        request,
        "messaging/conversation_list.html",
        {
            "conversations": my_page_obj,
            "page_obj": my_page_obj,
            "my_conversations": my_page_obj,
            "review_conversations": review_page_obj,
            "can_review_conversation_list": can_review,
            "start_form": start_form,
            "can_start_conversation": can_start_conversation,
            "available_products": available_products,
            "selected_product": str(start_form["product"].value() or ""),
            "product_query": product_query,
        },
    )


@active_user_required
def conversation_detail(request, public_id):
    conversation = get_object_or_404(
        Conversation.objects.select_related("product", "buyer", "seller"),
        public_id=public_id,
    )
    if not can_view_conversation(request.user, conversation):
        raise Http404
    can_send = can_send_message(request.user, conversation)
    if request.user.pk == conversation.buyer_id:
        counterpart = conversation.seller
    elif request.user.pk == conversation.seller_id:
        counterpart = conversation.buyer
    else:
        counterpart = None
    is_participant = request.user.pk in {conversation.buyer_id, conversation.seller_id}
    if not is_participant and can_review_conversations(request.user):
        audit_event(request, "admin.conversation_view", target=str(conversation.public_id))

    if request.method == "POST":
        if hit_rate_limit(request, scope="message_send", limit=20, window_seconds=60):
            return too_many_requests(window_seconds=60)
        form = MessageForm(request.POST)
        if form.is_valid():
            try:
                send_message(conversation, request.user, form.cleaned_data["body"], request=request)
            except PermissionDenied as exc:
                form.add_error(None, str(exc))
            else:
                return redirect(_conversation_last_page_url(conversation))
    else:
        form = MessageForm()

    messages_paginator = Paginator(
        conversation.messages.select_related("sender").order_by("created_at", "id"),
        MESSAGES_PER_PAGE,
    )
    page_number = request.GET.get("page") or messages_paginator.num_pages
    messages_page = messages_paginator.get_page(page_number)
    return render(
        request,
        "messaging/conversation_detail.html",
        {
            "conversation": conversation,
            "messages_qs": messages_page,
            "messages_page": messages_page,
            "form": form,
            "can_send_message": can_send,
            "counterpart": counterpart,
        },
    )


@require_POST
@active_user_required
def start_conversation(request, product_public_id):
    if hit_rate_limit(request, scope="conversation_start", limit=20, window_seconds=3600):
        return too_many_requests(window_seconds=3600)
    product = get_object_or_404(Product.objects.select_related("seller"), public_id=product_public_id)
    try:
        conversation = get_or_create_conversation(product, request.user, request=request)
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
        return redirect("product_list")
    except PermissionDenied as exc:
        messages.error(request, str(exc))
        return redirect("product_list")
    return redirect(_conversation_last_page_url(conversation))
