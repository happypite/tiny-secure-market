import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class ComplexPasswordValidator:
    """Require a long password with English letters, numbers and symbols."""

    min_length = 12

    def validate(self, password, user=None):
        errors = []
        if len(password) < self.min_length:
            errors.append(_("비밀번호는 12자 이상이어야 합니다."))
        if re.search(r"\s", password):
            errors.append(_("비밀번호에는 띄어쓰기나 공백 문자를 사용할 수 없습니다."))
        if not re.search(r"[A-Za-z]", password):
            errors.append(_("비밀번호에는 영문자를 1자 이상 포함해야 합니다."))
        if not re.search(r"[0-9]", password):
            errors.append(_("비밀번호에는 숫자를 1자 이상 포함해야 합니다."))
        if not re.search(r"[^A-Za-z0-9\s]", password):
            errors.append(_("비밀번호에는 특수문자를 1자 이상 포함해야 합니다."))
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return _(
            "12자 이상이며 영문자, 숫자, 특수문자를 각각 1자 이상 포함해야 하고 "
            "띄어쓰기는 사용할 수 없습니다."
        )
