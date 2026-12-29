import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class ImmutableQuerySet(models.QuerySet):
    """QuerySet that prevents bulk updates and deletions on append-only records."""

    def update(self, **kwargs):
        raise ValidationError(
            f"{self.model.__name__} records are immutable and cannot be updated."
        )

    def delete(self):
        raise ValidationError(
            f"{self.model.__name__} records are immutable and cannot be deleted."
        )


class ImmutableManager(models.Manager):
    """Model manager enforcing append-only behavior on QuerySet bulk operations."""

    def get_queryset(self):
        return ImmutableQuerySet(self.model, using=self._db)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        DIRECTOR = "DIRECTOR", "Director"
        INVENTORY_MANAGER = "INVENTORY_MANAGER", "Inventory Manager"
        STOREKEEPER = "STOREKEEPER", "Storekeeper"
        SITE_ENGINEER = "SITE_ENGINEER", "Site Engineer"
        AUDITOR = "AUDITOR", "Auditor"

    role = models.CharField(
        max_length=32,
        choices=Role.choices,
        default=Role.STOREKEEPER,
        db_index=True,
    )
    phone_number = models.CharField(max_length=32, blank=True, default="")
    telegram_chat_id = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        ordering = ["username"]

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"


class AuditLog(models.Model):
    """Append-only system audit trail for all sensitive inventory and administrative events."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=64, db_index=True)
    model_name = models.CharField(max_length=64, db_index=True)
    object_id = models.CharField(max_length=64, db_index=True)
    payload_json = models.JSONField(default=dict)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableManager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["model_name", "object_id"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("AuditLog entries are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("AuditLog entries are immutable and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} | {self.action} | {self.model_name}:{self.object_id}"


class NotificationLog(models.Model):
    """Persistent log of outbound Telegram or console-fallback operational alerts."""

    class Channel(models.TextChoices):
        TELEGRAM = "TELEGRAM", "Telegram"
        LOG = "LOG", "Console/DB Log"

    class Severity(models.TextChoices):
        INFO = "INFO", "Info"
        WARNING = "WARNING", "Warning"
        URGENT = "URGENT", "Urgent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    recipient_role = models.CharField(max_length=32, blank=True, default="")
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.LOG)
    severity = models.CharField(max_length=20, choices=Severity.choices, default=Severity.INFO)
    title = models.CharField(max_length=200)
    message = models.TextField()
    metadata = models.JSONField(default=dict)
    delivered = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.severity}] {self.title} ({self.channel})"
