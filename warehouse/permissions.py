from rest_framework.permissions import BasePermission


class IsAdmin(BasePermission):
    """
    Allows access only to Admin users.
    """
    message = "Admin access required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_wms_admin
        )


class IsAuditorOrAdmin(BasePermission):
    """
    Allows access to Auditor and Admin users (e.g. auditor dashboard).
    """
    message = "Auditor or Admin access required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.is_wms_admin or request.user.is_auditor)
        )


class IsTechnicianOrAdmin(BasePermission):
    """
    Allows access to Technician and Admin users (e.g. pallet load/unload operations).
    """
    message = "Technician or Admin access required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.is_wms_admin or request.user.is_technician)
        )
