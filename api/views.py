from django.db.models.deletion import ProtectedError, RestrictedError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.utils import extend_schema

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

    @extend_schema(request=TokenObtainSerializer, responses={200: TokenPairSerializer})
    def post(self, request):
        serializer = TokenObtainSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class ApiTokenRefreshView(TokenRefreshView):
    authentication_classes = []
    permission_classes = []
    serializer_class = UsuarioTokenRefreshSerializer


class BaseCatalogViewSet(viewsets.ModelViewSet):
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


class CatalogoTipoViewSet(BaseCatalogViewSet):
    queryset = CatalogoTipo.objects.select_related('padre').order_by('categoria', 'nombre')
    public_serializer_class = CatalogoTipoPublicSerializer
    admin_serializer_class = CatalogoTipoAdminSerializer


class ItemMedicionViewSet(BaseCatalogViewSet):
    queryset = ItemMedicion.objects.select_related('cargo').order_by('nombre')
    public_serializer_class = ItemMedicionPublicSerializer
    admin_serializer_class = ItemMedicionAdminSerializer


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