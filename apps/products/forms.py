from django import forms

from .models import Product


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ("title", "description", "category", "price")
        labels = {
            "title": "상품명",
            "description": "상품 설명",
            "category": "카테고리",
            "price": "가격",
        }
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "예: 거의 새 제품인 무선 키보드",
                    "maxlength": 80,
                    "autocomplete": "off",
                }
            ),
            # 상품 설명은 여러 줄 입력과 자동 줄바꿈이 필요하므로 textarea를
            # 사용한다. 단일 행 input은 브라우저에서 줄바꿈을 지원하지 않는다.
            "description": forms.Textarea(
                attrs={
                    "rows": 7,
                    "maxlength": 2000,
                    "wrap": "soft",
                    "placeholder": "상품 상태, 사용 기간, 거래 시 참고할 내용을 자세히 작성하세요.",
                }
            ),
            "category": forms.Select(),
            "price": forms.NumberInput(
                attrs={
                    "min": 0,
                    "max": 100_000_000,
                    "inputmode": "numeric",
                    "placeholder": "0",
                }
            ),
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if not title:
            raise forms.ValidationError("상품명을 입력하세요.")
        return title

    def clean_description(self):
        description = self.cleaned_data["description"].strip()
        if not description:
            raise forms.ValidationError("상품 설명을 입력하세요.")
        return description

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price < 0 or price > 100_000_000:
            raise forms.ValidationError("가격은 0원 이상 1억원 이하로 입력하세요.")
        return price
