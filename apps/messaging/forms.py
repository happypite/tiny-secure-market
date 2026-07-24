from django import forms

from apps.products.models import Product

from .models import Message


class ConversationStartForm(forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        label="상품",
        empty_label="대화할 상품을 선택하세요",
    )
    body = forms.CharField(
        label="메시지",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
    )

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        products = Product.objects.select_related("seller").filter(
            status=Product.Status.ACTIVE,
            moderation_status=Product.ModerationStatus.VISIBLE,
            seller__status="active",
            seller__is_active=True,
        )
        if user.is_authenticated:
            products = products.exclude(seller=user)
        self.fields["product"].queryset = products.order_by("-created_at")

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError("메시지를 입력하세요.")
        return body


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ("body",)
        widgets = {
            "body": forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
        }

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError("메시지를 입력하세요.")
        return body
