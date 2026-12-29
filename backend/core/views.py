from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import generics, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import AuditLog, NotificationLog, User
from .permissions import MANAGER_ROLES, IsManagerOrAbove
from .serializers import (
    AuditLogSerializer,
    CustomTokenObtainPairSerializer,
    NotificationLogSerializer,
    UserProfileSerializer,
)


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserProfileSerializer

    @extend_schema(responses=UserProfileSerializer)
    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)


class UserListView(generics.ListAPIView):
    """Lists active users, filterable by role (used for receiver/auditor assignment dropdowns)."""

    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["role", "is_active"]
    search_fields = ["username", "first_name", "last_name", "email"]

    def get_queryset(self):
        return User.objects.filter(is_active=True).order_by("role", "username")


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.select_related("user").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsManagerOrAbove]
    filterset_fields = ["action", "model_name", "user"]
    search_fields = ["action", "model_name", "object_id", "user__username"]


class NotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = NotificationLog.objects.none()
    serializer_class = NotificationLogSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["severity", "channel", "delivered"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationLog.objects.none()
        user = self.request.user
        qs = NotificationLog.objects.select_related("recipient").all()
        if user.is_superuser or user.role in MANAGER_ROLES:
            return qs
        return qs.filter(Q(recipient=user) | Q(recipient_role__icontains=user.role))
