from django.db.models.deletion import ProtectedError, RestrictedError
from rest_framework import status, viewsets
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.utils import extend_schema, extend_schema_view

from admin_demo_app.models import Actividad, CatalogoTipo, ItemMedicion
from .permissions import AdminOrActivityOwner, AdminWriteOrAuthenticatedRead, is_api_admin
from .serializers import (
    ActividadAdminSerializer,
    ActividadPublicSerializer,
    CatalogoTipoAdminSerializer,
    CatalogoTipoPublicSerializer,
    ItemMedicionAdminSerializer,
    ItemMedicionPublicSerializer,
    TokenObtainSerializer,
    TokenPairSerializer,
    UsuarioTokenRefreshSerializer,
)
from rest_framework.views import APIView


class RelatedRecordConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'No se puede eliminar porque existen registros relacionados.'
    default_code = 'related_record_conflict'


class TokenObtainView(APIView):
    authentication_classes = []
    permission_classes = []
    name = 'Obtener token JWT'
    description = 'Ingresa tu correo institucional o identificador y contraseña para obtener los tokens de acceso y renovación.'

    @extend_schema(
        summary='Obtener tokens de acceso y renovación',
        description=(
            'Autentica con correo institucional o identificador y contraseña. '
            'Devuelve un access token JWT de 15 minutos y un refresh token de 1 día. '
            'Solo admite usuarios activos con rol asignado y contraseña vigente.'
        ),
        tags=['Autenticación'],
        request=TokenObtainSerializer,
        responses={200: TokenPairSerializer, 401: None, 403: None},
    )
    def post(self, request):
        serializer = TokenObtainSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class ApiTokenRefreshView(TokenRefreshView):
    authentication_classes = []
    permission_classes = []
    serializer_class = UsuarioTokenRefreshSerializer

    @extend_schema(
        summary='Renovar access token',
        description=(
            'Recibe un refresh token vigente y devuelve un nuevo access token. '
            'Al rotar, también devuelve un refresh token nuevo e invalida el anterior. '
            'No requiere access token.'
        ),
        tags=['Autenticación'],
        responses={200: UsuarioTokenRefreshSerializer, 401: None},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


@extend_schema_view(
    list=extend_schema(
        summary='Listar tipos de atención',
        description='Devuelve los tipos y subtipos de atención disponibles. Requiere JWT; la respuesta omite campos administrativos.',
        tags=['Mantenedores'],
    ),
    create=extend_schema(
        summary='Crear tipo de atención',
        description='Registra un tipo de atención o una subatención. Solo administradores; valida categoría y relación con el tipo padre.',
        tags=['Mantenedores'],
    ),
    retrieve=extend_schema(
        summary='Consultar tipo de atención',
        description='Obtiene el detalle de un tipo o subtipo por su ID. Requiere JWT.',
        tags=['Mantenedores'],
    ),
    update=extend_schema(
        summary='Reemplazar tipo de atención',
        description='Reemplaza los datos del tipo o subtipo indicado. Solo administradores; envía todos los campos editables.',
        tags=['Mantenedores'],
    ),
    partial_update=extend_schema(
        summary='Modificar tipo de atención',
        description='Actualiza parcialmente un tipo o subtipo. Solo administradores; envía únicamente los campos a cambiar.',
        tags=['Mantenedores'],
    ),
    destroy=extend_schema(
        summary='Eliminar tipo de atención',
        description='Elimina el tipo o subtipo indicado. Solo administradores; responde 409 si existen registros relacionados.',
        tags=['Mantenedores'],
    ),
)
class CatalogoTipoViewSet(viewsets.ModelViewSet):
    queryset = CatalogoTipo.objects.select_related('padre').order_by('categoria', 'nombre')
    public_serializer_class = CatalogoTipoPublicSerializer
    admin_serializer_class = CatalogoTipoAdminSerializer
    permission_classes = (IsAuthenticated, AdminWriteOrAuthenticatedRead)

    def get_serializer_class(self):
        if is_api_admin(self.request.user):
            return self.admin_serializer_class
        return self.public_serializer_class

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except (ProtectedError, RestrictedError) as error:
            raise RelatedRecordConflict() from error


@extend_schema_view(
    list=extend_schema(
        summary='Listar ítems de medición',
        description='Devuelve los ítems activos y sus datos operacionales. Requiere JWT; el perfil funcionario no recibe datos administrativos.',
        tags=['Mantenedores'],
    ),
    create=extend_schema(
        summary='Crear ítem de medición',
        description='Registra un ítem asociado a un cargo. Solo administradores; valida los campos con las reglas del formulario existente.',
        tags=['Mantenedores'],
    ),
    retrieve=extend_schema(
        summary='Consultar ítem de medición',
        description='Obtiene los datos de un ítem de medición por su ID. Requiere JWT.',
        tags=['Mantenedores'],
    ),
    update=extend_schema(
        summary='Reemplazar ítem de medición',
        description='Reemplaza los datos editables del ítem indicado. Solo administradores; envía todos los campos requeridos.',
        tags=['Mantenedores'],
    ),
    partial_update=extend_schema(
        summary='Modificar ítem de medición',
        description='Actualiza parcialmente un ítem de medición. Solo administradores; envía únicamente los campos a cambiar.',
        tags=['Mantenedores'],
    ),
    destroy=extend_schema(
        summary='Eliminar ítem de medición',
        description='Elimina el ítem indicado. Solo administradores; responde 409 si hay metas o actividades asociadas.',
        tags=['Mantenedores'],
    ),
)
@extend_schema_view(
    list=extend_schema(
        summary='Listar actividades',
        description='Administradores consultan todas las actividades; funcionarios solo las propias. El perfil funcionario recibe una respuesta sin datos personales del contacto.',
        tags=['Transacciones'],
    ),
    create=extend_schema(
        summary='Registrar actividad',
        description='Registra una actividad en el período abierto. El funcionario se determina desde el JWT; aplica validaciones de fecha, ítem, contacto, organización y evidencia.',
        tags=['Transacciones'],
    ),
    retrieve=extend_schema(
        summary='Consultar actividad',
        description='Obtiene el detalle de una actividad propia; administración puede consultar cualquiera. Los campos sensibles solo se incluyen para administradores.',
        tags=['Transacciones'],
    ),
    update=extend_schema(
        summary='Reemplazar actividad',
        description='Reemplaza los datos de una actividad. El funcionario solo puede modificar la propia si está pendiente o en corrección; administración puede modificar cualquier actividad.',
        tags=['Transacciones'],
    ),
    partial_update=extend_schema(
        summary='Modificar actividad',
        description='Actualiza parcialmente una actividad. El funcionario solo puede modificar la propia si está pendiente o en corrección; administración puede modificar cualquiera.',
        tags=['Transacciones'],
    ),
    destroy=extend_schema(
        summary='Eliminar actividad',
        description='Elimina una actividad propia pendiente o en corrección. Solo administración puede eliminar actividades de otros estados; responde 409 si hay registros relacionados.',
        tags=['Transacciones'],
    ),
)
class ItemMedicionViewSet(viewsets.ModelViewSet):
    queryset = ItemMedicion.objects.select_related('cargo').order_by('nombre')
    public_serializer_class = ItemMedicionPublicSerializer
    admin_serializer_class = ItemMedicionAdminSerializer
    permission_classes = (IsAuthenticated, AdminWriteOrAuthenticatedRead)

    def get_serializer_class(self):
        if is_api_admin(self.request.user):
            return self.admin_serializer_class
        return self.public_serializer_class

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except (ProtectedError, RestrictedError) as error:
            raise RelatedRecordConflict() from error


@extend_schema_view(
    list=extend_schema(
        summary='Listar actividades',
        description='Administradores consultan todas las actividades; funcionarios solo las propias. El perfil funcionario recibe una respuesta sin datos personales del contacto.',
        tags=['Transacciones'],
    ),
    create=extend_schema(
        summary='Registrar actividad',
        description='Registra una actividad en el período abierto. El funcionario se determina desde el JWT; aplica validaciones de fecha, ítem, contacto, organización y evidencia.',
        tags=['Transacciones'],
    ),
    retrieve=extend_schema(
        summary='Consultar actividad',
        description='Obtiene el detalle de una actividad propia; administración puede consultar cualquiera. Los campos sensibles solo se incluyen para administradores.',
        tags=['Transacciones'],
    ),
    update=extend_schema(
        summary='Reemplazar actividad',
        description='Reemplaza los datos de una actividad. El funcionario solo puede modificar la propia si está pendiente o en corrección; administración puede modificar cualquier actividad.',
        tags=['Transacciones'],
    ),
    partial_update=extend_schema(
        summary='Modificar actividad',
        description='Actualiza parcialmente una actividad. El funcionario solo puede modificar la propia si está pendiente o en corrección; administración puede modificar cualquiera.',
        tags=['Transacciones'],
    ),
    destroy=extend_schema(
        summary='Eliminar actividad',
        description='Elimina una actividad propia pendiente o en corrección. Solo administración puede eliminar actividades de otros estados; responde 409 si hay registros relacionados.',
        tags=['Transacciones'],
    ),
)
class ActividadViewSet(viewsets.ModelViewSet):
    permission_classes = (IsAuthenticated, AdminOrActivityOwner)
    queryset = Actividad.objects.none()

    def get_queryset(self):
        queryset = Actividad.objects.select_related(
            'funcionario', 'periodo', 'item', 'organizacion', 'contacto_persona',
        ).order_by('-fecha_registro')
        if is_api_admin(self.request.user):
            return queryset
        return queryset.filter(funcionario=self.request.user)

    def get_serializer_class(self):
        return ActividadAdminSerializer if is_api_admin(self.request.user) else ActividadPublicSerializer

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except (ProtectedError, RestrictedError) as error:
            raise RelatedRecordConflict(
                'No se puede eliminar la actividad porque tiene registros relacionados.'
            ) from error