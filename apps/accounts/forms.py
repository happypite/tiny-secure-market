from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, UsernameField

from .models import User, normalize_username_value, validate_username_value


class SignUpForm(UserCreationForm):
    password1 = forms.CharField(
        label="비밀번호",
        min_length=12,
        max_length=128,
        strip=False,
        help_text="12자 이상, 영문자·숫자·특수문자를 각각 포함하고 띄어쓰기는 사용할 수 없습니다.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="비밀번호 확인",
        min_length=12,
        max_length=128,
        strip=False,
        help_text="위 비밀번호를 한 번 더 입력하세요.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("username", "password1", "password2")

    def clean_username(self):
        username = validate_username_value(self.cleaned_data["username"])
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("이미 사용 중인 사용자명입니다.")
        return username


class LoginForm(AuthenticationForm):
    username = UsernameField(widget=forms.TextInput(attrs={"autofocus": True}))
    password = forms.CharField(
        label="비밀번호",
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def clean(self):
        if "username" in self.cleaned_data:
            self.cleaned_data["username"] = normalize_username_value(self.cleaned_data["username"])
        return super().clean()
