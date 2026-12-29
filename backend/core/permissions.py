from rest_framework.permissions import BasePermission

from .models import User

MANAGER_ROLES = {User.Role.ADMIN, User.Role.DIRECTOR, User.Role.INVENTORY_MANAGER}
OPERATIONAL_ROLES = MANAGER_ROLES | {User.Role.STOREKEEPER}


class RolePermission(BasePermission):
    """Base permission checking authenticated user's role against allowed_roles."""

    allowed_roles: set[str] = set()

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.role == User.Role.ADMIN:
            return True
        return user.role in self.allowed_roles


def require_roles(*roles: str) -> type[RolePermission]:
    """Factory creating a DRF permission class for an explicit set of roles."""

    class _DynamicRolePermission(RolePermission):
        allowed_roles = set(roles)

    _DynamicRolePermission.__name__ = f"RequireRoles_{'_'.join(sorted(roles))}"
    return _DynamicRolePermission


class IsManagerOrAbove(RolePermission):
    allowed_roles = MANAGER_ROLES


class IsNotAuditor(BasePermission):
    """Blocks AUDITOR role from accessing live stock balances, dashboards, or ledger history."""

    message = "Blind audit policy: Auditors cannot access live balances or ledger records."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.role == User.Role.ADMIN:
            return True
        return user.role != User.Role.AUDITOR
