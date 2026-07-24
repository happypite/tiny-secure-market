from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.core.services import audit_event
from apps.products.models import Product

from .models import Conversation, Message


REVIEWABLE_REPORT_STATUSES = {"open", "reviewing"}


def can_review_conversations(user):
    return (
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.has_perm("messaging.view_conversation")
        and user.has_perm("moderation.view_report")
    )


def can_view_conversation(user, conversation):
    if not user.is_authenticated:
        return False
    if user.pk in {conversation.buyer_id, conversation.seller_id}:
        return True
    return can_review_conversations(user) and conversation.messages.filter(
        reports__status__in=REVIEWABLE_REPORT_STATUSES,
    ).exists()


def can_send_message(user, conversation):
    return conversation_send_denial_reason(user, conversation) is None


def conversation_send_denial_reason(user, conversation):
    if not getattr(user, "is_authenticated", False):
        return "로그인이 필요합니다."
    if user.pk not in {conversation.buyer_id, conversation.seller_id}:
        return "대화 참여자만 메시지를 보낼 수 있습니다."
    product = conversation.product
    if product.status == Product.Status.DELETED:
        return "삭제된 상품 대화에는 새 메시지를 보낼 수 없습니다."
    if product.moderation_status == Product.ModerationStatus.HIDDEN:
        return "관리자 검토 중인 상품 대화에는 새 메시지를 보낼 수 없습니다."
    participants = (conversation.buyer, conversation.seller)
    if any(participant.status != "active" or not participant.is_active for participant in participants):
        return "정지된 사용자가 포함된 대화에는 새 메시지를 보낼 수 없습니다."
    return None


def validate_conversation_allowed(product, buyer):
    if product.status != Product.Status.ACTIVE or product.moderation_status != Product.ModerationStatus.VISIBLE:
        raise ValidationError("공개 중인 상품에만 대화를 시작할 수 있습니다.")
    if product.seller == buyer:
        raise ValidationError("본인의 상품에는 대화를 시작할 수 없습니다.")
    if (
        product.seller.status != "active"
        or not product.seller.is_active
        or buyer.status != "active"
        or not buyer.is_active
    ):
        raise PermissionDenied("정상 상태의 사용자만 대화할 수 있습니다.")


@transaction.atomic
def get_or_create_conversation(product, buyer, request=None):
    product = Product.objects.select_for_update().select_related("seller").get(pk=product.pk)
    validate_conversation_allowed(product, buyer)
    try:
        conversation = Conversation.objects.get(product=product, buyer=buyer, seller=product.seller)
        created = False
    except Conversation.DoesNotExist:
        conversation = Conversation(product=product, buyer=buyer, seller=product.seller)
        conversation.full_clean()
        conversation.save()
        created = True
    if request is not None:
        action = "conversation.start" if created else "conversation.start_replay"
        audit_event(request, action, target=str(conversation.public_id))
    return conversation


@transaction.atomic
def send_message(conversation, sender, body, request=None):
    conversation = (
        Conversation.objects.select_for_update()
        .select_related("buyer", "seller", "product")
        .get(pk=conversation.pk)
    )
    body = body.strip()
    denial_reason = conversation_send_denial_reason(sender, conversation)
    if denial_reason:
        raise PermissionDenied(denial_reason)
    if not body or len(body) > 1000:
        raise ValidationError("메시지는 1자 이상 1000자 이하로 입력해야 합니다.")
    message = Message(conversation=conversation, sender=sender, body=body)
    message.full_clean()
    message.save()
    conversation.save(update_fields=["updated_at"])
    if request is not None:
        audit_event(request, "message.send", target=str(message.public_id))
    return message
