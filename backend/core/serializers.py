from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import AuditLog, NotificationLog, User


class UserProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "phone_number",
            "telegram_chat_id",
            "is_active",
        )
        read_only_fields = fields

    def get_full_name(self, obj: User) -> str:
        full = f"{obj.first_name} {obj.last_name}".strip()
        return full or obj.username


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        token["role"] = user.role
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserProfileSerializer(self.user).data
        return data


class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "user",
            "username",
            "action",
            "model_name",
            "object_id",
            "payload_json",
            "ip_address",
            "created_at",
        )
        read_only_fields = fields


class NotificationLogSerializer(serializers.ModelSerializer):
    recipient_username = serializers.CharField(source="recipient.username", read_only=True, default=None)

    class Meta:
        model = NotificationLog
        fields = (
            "id",
            "recipient",
            "recipient_username",
            "recipient_role",
            "channel",
            "severity",
            "title",
            "message",
            "metadata",
            "delivered",
            "created_at",
        )
        read_only_fields = fields
