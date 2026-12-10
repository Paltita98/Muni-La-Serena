from django.db.models import Q
from rest_framework.permissions import BasePermission, SAFE_METHODS


def is_api_admin(user):
    return bool(
        getattr(user, 'is_authenticated', False)
        and user.roles.filter(nombre__icontains='admin').exists()
    )


def is_api_global_viewer(user):
    if not getattr(user, 'is_authenticated', False):
        return False
    return user.roles.filter(
        Q(nombre__icontains='admin')
        | Q(nombre__icontains='coordinador')
        | Q(nombre__icontains='verificador')
        | Q(nombre__icontains='alcalde')
    ).exists()


def user_delegation_ids(user):
    ids = set()
    if getattr(user, 'delegacion_id', None):
        ids.add(user.delegacion_id)
    if hasattr(user, 'delegaciones_autorizadas'):
        ids.update(user.delegaciones_autorizadas.values_list('pk', flat=True))
    return ids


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


class CompromisoAccessPermission(BasePermission):
    def has_object_permission(self, request, view, obj):
        if is_api_global_viewer(request.user):
            return True
        if obj.responsable_id == request.user.pk:
            return True
        return obj.delegacion_id in user_delegation_ids(request.user)
