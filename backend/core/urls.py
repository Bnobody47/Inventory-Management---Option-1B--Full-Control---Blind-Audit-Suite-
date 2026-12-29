from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AuditLogViewSet, NotificationLogViewSet, UserListView

router = DefaultRouter()
router.register("audit-logs", AuditLogViewSet, basename="audit-log")
router.register("notifications", NotificationLogViewSet, basename="notification-log")

urlpatterns = [
    path("users/", UserListView.as_view(), name="core-user-list"),
    path("", include(router.urls)),
]
