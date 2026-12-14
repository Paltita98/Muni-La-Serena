from pathlib import PurePosixPath

from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import FileResponse, Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework import status, viewsets
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.utils import extend_schema, extend_schema_view

from admin_demo_app.models import (
    Actividad, AtencionSocial, CatalogoTipo, Compromiso, CompromisoEvidencia,
    Delegacion, Evidencia, ItemMedicion, Notificacion, Periodo, PersonaUsuaria, Validacion,
)
from .permissions import (
    AdminOrActivityOwner, AdminWriteOrAuthenticatedRead, CompromisoAccessPermission,
    is_api_admin, is_api_global_viewer, user_delegation_ids,
)
from .serializers import (
    ActividadAdminSerializer,
    ActividadPublicSerializer,
    CatalogoTipoAdminSerializer,
    CatalogoTipoPublicSerializer,
    ItemMedicionAdminSerializer,
    ItemMedicionPublicSerializer,
    TokenObtainSerializer,
    CompromisoEvidenciaSerializer,
    CompromisoSerializer,
    DelegacionSerializer,
    NotificacionSerializer,
    TokenPairSerializer,
    UsuarioPerfilSerializer,
    VerificacionMovilSerializer,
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


class MeView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        summary='Perfil del usuario autenticado',
        description='Devuelve los datos del usuario autenticado vía JWT (nombre, correo, roles y delegación).',
        tags=['App Móvil'],
        responses={200: UsuarioPerfilSerializer},
    )
    def get(self, request):
        serializer = UsuarioPerfilSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PersonasMovilSearchView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if not request.user.roles.filter(nombre__icontains='funcionario').exists():
            return Response({'detail': 'La búsqueda de personas está disponible para funcionarios.'}, status=status.HTTP_403_FORBIDDEN)
        query = (request.query_params.get('q') or '').strip()
        if len(query) < 2:
            return Response([], status=status.HTTP_200_OK)
        personas = PersonaUsuaria.objects.filter(
            Q(nombre__icontains=query)
            | Q(rut__icontains=query)
            | Q(referencia_anonima__icontains=query)
        ).order_by('nombre', 'rut')[:10]
        return Response([{
            'id': persona.pk,
            'nombre': persona.nombre or 'Persona sin nombre',
            'rut': persona.rut or '',
            'referencia': persona.referencia_anonima,
        } for persona in personas], status=status.HTTP_200_OK)


class PeriodoActualView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        periodo = Periodo.objects.filter(estado='abierto').order_by('-fecha_inicio').first()
        if not periodo:
            return Response({'periodo': None}, status=status.HTTP_200_OK)
        return Response({'periodo': {
            'id': periodo.pk,
            'fecha_inicio': periodo.fecha_inicio,
            'fecha_termino': periodo.fecha_termino,
            'estado': periodo.estado,
        }}, status=status.HTTP_200_OK)


def _delegacion_del_usuario(user):
    return user.delegacion or Delegacion.objects.filter(responsable=user).first()


def _es_delegado(user):
    return user.roles.filter(nombre__icontains='delegado').exists()


class DelegadoTuboView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if not _es_delegado(request.user):
            return Response({'detail': 'Esta función es solo para delegados.'}, status=status.HTTP_403_FORBIDDEN)
        delegacion = _delegacion_del_usuario(request.user)
        periodo = Periodo.objects.filter(estado='abierto').order_by('-fecha_inicio').first()
        counts = {'ingresado': 0, 'pendiente': 0, 'en_proceso': 0, 'realizado': 0}

        if delegacion and periodo:
            compromisos = Compromiso.objects.filter(delegacion=delegacion, periodo=periodo)
            counts['ingresado'] += compromisos.filter(estado='ingresado').count()
            counts['pendiente'] += compromisos.filter(estado__in=('pendiente', 'revision')).count()
            counts['en_proceso'] += compromisos.filter(estado='en_proceso').count()
            counts['realizado'] += compromisos.filter(estado='realizado').count()

            actividades = Actividad.objects.filter(funcionario__delegacion=delegacion, periodo=periodo)
            counts['pendiente'] += actividades.filter(estado__in=('pendiente', 'rechazada')).count()
            counts['en_proceso'] += actividades.filter(estado='en_correccion').count()
            counts['realizado'] += actividades.filter(estado='validada').count()

            atenciones = AtencionSocial.objects.filter(funcionario__delegacion=delegacion, periodo=periodo)
            counts['pendiente'] += atenciones.filter(Q(resultado='') | Q(resultado__isnull=True)).count()
            counts['en_proceso'] += atenciones.filter(resultado='En proceso').count()
            counts['realizado'] += atenciones.exclude(
                Q(resultado='') | Q(resultado__isnull=True) | Q(resultado='En proceso')
            ).count()

        return Response({
            'delegacion': {
                'id': delegacion.pk,
                'nombre': delegacion.nombre,
                'codigo': delegacion.codigo,
                'comuna': delegacion.comuna,
                'estado': delegacion.estado,
            } if delegacion else None,
            'periodo': {
                'id': periodo.pk,
                'fecha_inicio': periodo.fecha_inicio,
                'fecha_termino': periodo.fecha_termino,
                'estado': periodo.estado,
            } if periodo else None,
            'conteos': counts,
            'total': sum(counts.values()),
        }, status=status.HTTP_200_OK)


class VerificacionesMovilView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if not _es_delegado(request.user):
            return Response({'detail': 'Esta función es solo para delegados.'}, status=status.HTTP_403_FORBIDDEN)
        delegacion = _delegacion_del_usuario(request.user)
        evidencias = Evidencia.objects.none()
        if delegacion:
            evidencias = Evidencia.objects.filter(
                estado='pendiente',
                actividad__funcionario__delegacion=delegacion,
            ).select_related('actividad', 'actividad__funcionario', 'actividad__item').order_by('fecha_carga')
        return Response([{
            'id': evidencia.pk,
            'archivo_url': request.build_absolute_uri(f'/api/movil/verificaciones/{evidencia.pk}/archivo/'),
            'fecha_carga': evidencia.fecha_carga,
            'actividad_id': evidencia.actividad_id,
            'codigo_actividad': evidencia.actividad.codigo_evidencia,
            'descripcion': evidencia.actividad.descripcion,
            'accion': evidencia.actividad.accion,
            'item': evidencia.actividad.item.nombre,
            'funcionario': f'{evidencia.actividad.funcionario.nombres} {evidencia.actividad.funcionario.apellidos}'.strip(),
        } for evidencia in evidencias], status=status.HTTP_200_OK)


class VerificacionMovilDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, evidencia_id):
        if not _es_delegado(request.user):
            return Response({'detail': 'Esta función es solo para delegados.'}, status=status.HTTP_403_FORBIDDEN)
        delegacion = _delegacion_del_usuario(request.user)
        if not delegacion:
            return Response({'detail': 'No tienes una delegación asignada.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = VerificacionMovilSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            evidencia = Evidencia.objects.select_for_update().select_related(
                'actividad', 'actividad__funcionario',
            ).filter(
                pk=evidencia_id,
                estado='pendiente',
                actividad__funcionario__delegacion=delegacion,
            ).first()
            if not evidencia:
                return Response({'detail': 'La evidencia pendiente no existe en tu delegación.'}, status=status.HTTP_404_NOT_FOUND)

            decision = serializer.validated_data['decision']
            observacion = serializer.validated_data['observacion']
            Validacion.objects.create(
                evidencia=evidencia,
                verificador=request.user,
                decision=decision,
                observacion=observacion or None,
            )
            evidencia.estado = 'aprobada' if decision == 'aprobada' else 'en_correccion'
            evidencia.save(update_fields=['estado'])

            actividad = evidencia.actividad
            if decision == 'rechazada':
                actividad.estado = 'en_correccion'
            else:
                otras = actividad.evidencias.exclude(pk=evidencia.pk)
                if otras.filter(estado='pendiente').exists():
                    actividad.estado = 'pendiente'
                elif otras.filter(estado__in=('en_correccion', 'rechazada')).exists():
                    actividad.estado = 'en_correccion'
                else:
                    actividad.estado = 'validada'
            actividad.save(update_fields=['estado'])

            from main.notifications import notificar, notificar_administradores

            verificador_nombre = f'{request.user.nombres} {request.user.apellidos}'.strip()
            if decision == 'aprobada':
                mensaje = f'Tu evidencia {actividad.codigo_evidencia} fue revisada y aprobada por {verificador_nombre}.'
            else:
                mensaje = (
                    f'Tu evidencia {actividad.codigo_evidencia} fue revisada por {verificador_nombre} '
                    f'y requiere corrección: {observacion}'
                )
            notificar(
                actividad.funcionario_id,
                mensaje,
                tipo='evidencia',
                url=reverse('mis_evidencias_view'),
                actor_id=request.user.pk,
            )
            notificar_administradores(
                request.user.pk,
                f'{verificador_nombre} revisó la evidencia de {actividad.codigo_evidencia}: '
                f'{"aprobada" if decision == "aprobada" else "requiere corrección"}.',
                tipo='evidencia',
                url='/administrador/panel/',
            )

        return Response({
            'id': evidencia.pk,
            'decision': decision,
            'estado_evidencia': evidencia.estado,
            'estado_actividad': actividad.estado,
        }, status=status.HTTP_200_OK)


class VerificacionMovilArchivoView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request, evidencia_id):
        if not _es_delegado(request.user):
            return Response({'detail': 'Esta función es solo para delegados.'}, status=status.HTTP_403_FORBIDDEN)
        delegacion = _delegacion_del_usuario(request.user)
        evidencia = Evidencia.objects.select_related('actividad__funcionario').filter(
            pk=evidencia_id,
            actividad__funcionario__delegacion=delegacion,
        ).first() if delegacion else None
        if not evidencia:
            raise Http404('Evidencia no disponible en tu delegación.')
        if not evidencia.archivo:
            raise Http404('Archivo no disponible.')
        ext = PurePosixPath(evidencia.archivo.name).suffix.lower()
        content_type = {
            '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
            '.webp': 'image/webp', '.gif': 'image/gif', '.bmp': 'image/bmp',
        }.get(ext, 'application/octet-stream')
        try:
            archivo = evidencia.archivo.open('rb')
        except FileNotFoundError as error:
            raise Http404('El archivo físico no se encontró en el servidor.') from error
        return FileResponse(archivo, content_type=content_type)


class DelegacionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Delegacion.objects.filter(estado='activa').order_by('nombre')
    serializer_class = DelegacionSerializer
    permission_classes = (IsAuthenticated,)


class CompromisoViewSet(viewsets.ModelViewSet):
    serializer_class = CompromisoSerializer
    permission_classes = (IsAuthenticated, CompromisoAccessPermission)
    queryset = Compromiso.objects.none()

    def get_queryset(self):
        qs = Compromiso.objects.select_related(
            'delegacion', 'responsable', 'persona', 'periodo',
        ).prefetch_related(
            'evidencias__autor',
            'historial_estados__autor',
        ).order_by('-fecha_registro', '-pk')

        user = self.request.user
        if not is_api_global_viewer(user):
            deleg_ids = user_delegation_ids(user)
            qs = qs.filter(Q(responsable=user) | Q(delegacion_id__in=deleg_ids))

        periodo_id = (self.request.query_params.get('periodo') or '').strip()
        if periodo_id:
            qs = qs.filter(periodo_id=periodo_id) if periodo_id.isdigit() else qs.none()

        estado = self.request.query_params.get('estado')
        if estado:
            qs = qs.filter(estado=estado)

        delegacion_id = self.request.query_params.get('delegacion')
        if delegacion_id:
            qs = qs.filter(delegacion_id=delegacion_id)

        q = (self.request.query_params.get('q') or '').strip()
        if q:
            qs = qs.filter(
                Q(solicitante__icontains=q)
                | Q(observacion__icontains=q)
                | Q(territorio__icontains=q)
                | Q(delegacion__nombre__icontains=q)
            )
        return qs


class EvidenciaMovilViewSet(viewsets.ModelViewSet):
    serializer_class = CompromisoEvidenciaSerializer
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser, FormParser, JSONParser)
    http_method_names = ['get', 'post', 'head', 'options']
    queryset = CompromisoEvidencia.objects.none()

    def get_queryset(self):
        qs = CompromisoEvidencia.objects.select_related(
            'compromiso', 'compromiso__delegacion', 'autor',
        ).order_by('-fecha_carga')
        user = self.request.user
        if not is_api_global_viewer(user):
            deleg_ids = user_delegation_ids(user)
            qs = qs.filter(
                Q(autor=user)
                | Q(compromiso__responsable=user)
                | Q(compromiso__delegacion_id__in=deleg_ids)
            )
        compromiso_id = self.request.query_params.get('compromiso')
        if compromiso_id:
            qs = qs.filter(compromiso_id=compromiso_id)
        return qs

    @action(detail=True, methods=['get'], url_path='archivo')
    def archivo(self, request, pk=None):
        evidencia = self.get_object()
        if not evidencia.archivo:
            raise Http404('Archivo no disponible.')
        ext = PurePosixPath(evidencia.archivo.name).suffix.lower()
        content_type = {
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.webp': 'image/webp',
            '.gif': 'image/gif',
            '.bmp': 'image/bmp',
            '.pdf': 'application/pdf',
        }.get(ext, 'application/octet-stream')
        try:
            fh = evidencia.archivo.open('rb')
        except FileNotFoundError as error:
            raise Http404('El archivo físico no se encontró en el servidor.') from error
        return FileResponse(fh, content_type=content_type)


class NotificacionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificacionSerializer
    permission_classes = (IsAuthenticated,)
    queryset = Notificacion.objects.none()

    def get_queryset(self):
        return Notificacion.objects.filter(destinatario=self.request.user).order_by('-creada')[:50]

    @action(detail=False, methods=['post'], url_path='marcar-leidas')
    def marcar_leidas(self, request):
        updated = Notificacion.objects.filter(
            destinatario=request.user, leida__isnull=True,
        ).update(leida=timezone.now())
        return Response({'actualizadas': updated}, status=status.HTTP_200_OK)
