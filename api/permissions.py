from rest_framework.permissions import BasePermission, SAFE_METHODS


def is_api_admin(user):
    return bool(
        getattr(user, 'is_authenticated', False)
        and user.roles.filter(nombre__icontains='admin').exists()
    )


class AdminWriteOrAuthenticatedRead(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or is_api_admin(request.user)


class AdminOrActivityOwner(BasePermission):
    def has_object_permission(self, request, view, obj):
        if is_api_admin(request.user):
            return True
        if obj.funcionario_id != request.user.pk:
            return False
        if request.method in SAFE_METHODS:
            return True
        return obj.estado in {'pendiente', 'en_correccion'}