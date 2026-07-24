import re
import unicodedata
import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower


USERNAME_PATTERN = re.compile(r"^[a-z0-9_]{4,30}$")
USERNAME_POLICY_MESSAGE = "사용자명은 영문 소문자, 숫자, 밑줄로 4~30자만 사용할 수 있습니다."


def normalize_username_value(username):
    return unicodedata.normalize("NFKC", username or "").strip().casefold()


def validate_username_value(username):
    normalized_username = normalize_username_value(username)
    if not USERNAME_PATTERN.fullmatch(normalized_username):
        raise ValidationError(USERNAME_POLICY_MESSAGE)
    return normalized_username


class SecureUserManager(UserManager):
    def create_user(self, username, email=None, password=None, **extra_fields):
        return super().create_user(validate_username_value(username), email, password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        return super().create_superuser(validate_username_value(username), email, password, **extra_fields)


class User(AbstractUser):
    class Status(models.TextChoices):
        ACTIVE = "active", "활성"
        SUSPENDED = "suspended", "정지"

    objects = SecureUserManager()

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    suspension_reason = models.CharField(max_length=255, blank=True)
    session_version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_suspended(self):
        return self.status == self.Status.SUSPENDED

    class Meta:
        permissions = [
            ("suspend_user", "Can suspend platform user"),
            ("activate_user", "Can activate platform user"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("username"), name="unique_username_case_insensitive"),
            models.CheckConstraint(
                check=(
                    models.Q(status="active", is_active=True)
                    | models.Q(status="suspended", is_active=False)
                ),
                name="user_status_matches_is_active",
            ),
        ]

    def save(self, *args, **kwargs):
        self.username = validate_username_value(self.username)
        update_fields = kwargs.get("update_fields")
        update_field_set = set(update_fields) if update_fields is not None else None
        if update_field_set is not None:
            update_field_set.add("username")
        if self.pk and self.status == self.Status.SUSPENDED:
            old_status = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            if old_status != self.Status.SUSPENDED:
                self.session_version += 1
                if update_field_set is not None:
                    update_field_set.add("session_version")
        self.is_active = self.status == self.Status.ACTIVE
        if update_field_set is not None:
            update_field_set.add("is_active")
            if "status" in update_field_set or "session_version" in update_field_set:
                update_field_set.add("updated_at")
            kwargs["update_fields"] = update_field_set
        super().save(*args, **kwargs)
