import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Conversation(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE, related_name="conversations")
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="buying_conversations")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="selling_conversations")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["product", "buyer", "seller"], name="unique_product_buyer_seller_chat"),
            models.CheckConstraint(check=~models.Q(buyer=models.F("seller")), name="prevent_self_conversation"),
        ]

    def __str__(self):
        return f"{self.product} / {self.buyer} -> {self.seller}"

    def clean(self):
        if self.product_id and self.seller_id:
            seller_id = getattr(self.product, "seller_id", None)
            if seller_id is None:
                seller_id = type(self.product).objects.values_list("seller_id", flat=True).get(pk=self.product_id)
            if self.seller_id != seller_id:
                raise ValidationError("대화의 판매자는 상품 판매자와 같아야 합니다.")


class Message(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages_sent")
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["conversation", "created_at"]),
        ]

    def __str__(self):
        return f"{self.sender}: {self.body[:30]}"

    def clean(self):
        if self.conversation_id and self.sender_id:
            participant_ids = {self.conversation.buyer_id, self.conversation.seller_id}
            if self.sender_id not in participant_ids:
                raise ValidationError("대화 참여자만 메시지를 작성할 수 있습니다.")
