import secrets
from datetime import datetime, timezone as datetime_timezone

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from admin_demo_app.forms import CatalogoTipoForm, ItemMedicionForm
from pathlib import PurePosixPath

from admin_demo_app.models import (
    Actividad, CatalogoTipo, Compromiso, CompromisoEstadoHistorial, CompromisoEvidencia,
    Delegacion, Evidencia, ItemMedicion, Notificacion, Periodo, PersonaUsuaria,
    RevokedRefreshToken,
)
from funcionario_demo_app.forms import ActividadForm
from .permissions import is_api_admin, user_delegation_ids


class TokenObtainSerializer(serializers.Serializer):
    username = serializers.CharField(help_text='Correo institucional o identificador institucional.')
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        from django.contrib.auth.hashers import check_password
        from django.db.models import Q

        from admin_demo_app.models import Usuario

        identifier = attrs['username'].strip()
        user = Usuario.objects.prefetch_related('roles').filter(
            Q(email__iexact=identifier) | Q(identificador_inst__iexact=identifier),
            estado='activo',
        ).first()
        if not user or not check_password(attrs['password'], user.password_hash or ''):
            raise AuthenticationFailed('Credenciales inválidas.')
        if user.debe_cambiar_password:
            raise PermissionDenied('Debe cambiar su contraseña antes de usar la API.')
        if not user.roles.exists():
            raise PermissionDenied('El usuario no tiene un rol habilitado para la API.')

        refresh = RefreshToken()
        refresh[api_settings.USER_ID_CLAIM] = str(user.pk)
        refresh['role'] = ','.join(user.roles.values_list('nombre', flat=True))
        refresh['name'] = f'{user.nombres} {user.apellidos}'.strip()
        return {'refresh': str(refresh), 'access': str(refresh.access_token)}


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class VerificacionMovilSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=('aprobada', 'rechazada'))
    observacion = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs['decision'] == 'rechazada' and not attrs.get('observacion', '').strip():
            raise serializers.ValidationError({
                'observacion': 'Describe qué debe corregir el funcionario antes de devolver la evidencia.'
            })
        attrs['observacion'] = attrs.get('observacion', '').strip()
        return attrs


class UsuarioTokenRefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def validate(self, attrs):
        from admin_demo_app.models import Usuario

        try:
            refresh = RefreshToken(attrs['refresh'])
            user_id = refresh[api_settings.USER_ID_CLAIM]
            old_jti = refresh['jti']
            with transaction.atomic():
                user = Usuario.objects.select_for_update().get(pk=user_id, estado='activo')
                if RevokedRefreshToken.objects.filter(jti=old_jti).exists():
                    raise InvalidToken('El refresh token ya fue utilizado o revocado.')
                if user.debe_cambiar_password:
                    raise InvalidToken('Debe cambiar su contraseña antes de renovar el token.')

                data = {'access': str(refresh.access_token)}
                if api_settings.ROTATE_REFRESH_TOKENS:
                    if api_settings.BLACKLIST_AFTER_ROTATION:
                        RevokedRefreshToken.objects.create(
                            jti=old_jti,
                            usuario=user,
                            expira=datetime.fromtimestamp(refresh['exp'], tz=datetime_timezone.utc),
                        )
                    refresh.set_jti()
                    refresh.set_exp()
                    refresh.set_iat()
                    data['refresh'] = str(refresh)
        except (KeyError, TypeError, ValueError, TokenError, Usuario.DoesNotExist) as error:
            raise InvalidToken('El refresh token no corresponde a un usuario activo.') from error
        return data


class ExistingModelFormValidationMixin:
    form_class = None

    def validate(self, attrs):
        form_data = {}
        for field_name in self.form_class._meta.fields:
            if field_name in attrs:
                value = attrs[field_name]
            elif self.instance:
                value = getattr(self.instance, field_name)
            else:
                continue
            form_data[field_name] = value.pk if hasattr(value, 'pk') else value
        form = self.form_class(data=form_data, instance=self.instance)
        if not form.is_valid():
            raise serializers.ValidationError(form.errors)
        return attrs


class CatalogoTipoPublicSerializer(ExistingModelFormValidationMixin, serializers.ModelSerializer):
    form_class = CatalogoTipoForm

    class Meta:
        model = CatalogoTipo
        fields = ('id', 'codigo', 'nombre', 'descripcion', 'categoria', 'area', 'padre', 'estado')


class CatalogoTipoAdminSerializer(ExistingModelFormValidationMixin, serializers.ModelSerializer):
    form_class = CatalogoTipoForm

    class Meta:
        model = CatalogoTipo
        fields = '__all__'


class ItemMedicionPublicSerializer(ExistingModelFormValidationMixin, serializers.ModelSerializer):
    form_class = ItemMedicionForm

    class Meta:
        model = ItemMedicion
        fields = ('id', 'codigo', 'nombre', 'descripcion', 'cargo', 'tipo', 'unidad', 'estado')


class ItemMedicionAdminSerializer(ExistingModelFormValidationMixin, serializers.ModelSerializer):
    form_class = ItemMedicionForm

    class Meta:
        model = ItemMedicion
        fields = '__all__'


class ActividadAdminSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        funcionario = attrs.get('funcionario') or (self.instance.funcionario if self.instance else None)
        form_data = {}
        for field_name in ActividadForm.Meta.fields:
            if field_name in attrs:
                value = attrs[field_name]
            elif self.instance:
                value = getattr(self.instance, field_name, None)
            else:
                continue
            form_data[field_name] = value.pk if hasattr(value, 'pk') else value
        form = ActividadForm(data=form_data, funcionario=funcionario, instance=self.instance)
        if not form.is_valid():
            raise serializers.ValidationError(form.errors)
        return attrs

    class Meta:
        model = Actividad
        fields = '__all__'
        read_only_fields = ('fecha_registro',)


class ActividadPublicSerializer(serializers.ModelSerializer):
    contacto_persona = serializers.PrimaryKeyRelatedField(
        queryset=PersonaUsuaria.objects.all(), write_only=True, required=False, allow_null=True,
    )
    contacto_nombre = serializers.CharField(write_only=True, required=False, allow_blank=True)
    contacto_telefono = serializers.CharField(write_only=True, required=False, allow_blank=True)
    nuevo_rut = serializers.CharField(write_only=True, required=False, allow_blank=True)
    nuevo_nombre = serializers.CharField(write_only=True, required=False, allow_blank=True)
    nuevo_telefono = serializers.CharField(write_only=True, required=False, allow_blank=True)
    evidencia = serializers.FileField(write_only=True, required=False)
    funcionario = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = Actividad
        fields = (
            'id', 'codigo_evidencia', 'funcionario', 'periodo', 'fecha_actividad',
            'descripcion', 'accion', 'item', 'origen_tipo', 'organizacion', 'estado',
            'fecha_registro', 'contacto_persona', 'contacto_nombre', 'contacto_telefono',
            'nuevo_rut', 'nuevo_nombre', 'nuevo_telefono', 'evidencia',
        )
        read_only_fields = ('id', 'codigo_evidencia', 'funcionario', 'periodo', 'estado', 'fecha_registro')

    def _form_data(self, attrs):
        fields = (
            'fecha_actividad', 'item', 'accion', 'descripcion', 'contacto_nombre',
            'contacto_telefono', 'contacto_persona', 'nuevo_rut', 'nuevo_nombre',
            'nuevo_telefono', 'origen_tipo', 'organizacion',
        )
        form_data = {}
        for field in fields:
            value = attrs.get(field)
            if value is None and self.instance:
                value = getattr(self.instance, f'{field}_id', None) if field in {'item', 'contacto_persona', 'organizacion'} else getattr(self.instance, field, None)
            if value is not None:
                form_data[field] = value.pk if hasattr(value, 'pk') else value
        return form_data

    def validate(self, attrs):
        request = self.context['request']
        form = ActividadForm(
            data=self._form_data(attrs),
            files=request.FILES,
            funcionario=request.user,
            instance=self.instance,
        )
        if not form.is_valid():
            raise serializers.ValidationError(form.errors)
        self.activity_form = form
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        request = self.context['request']
        actividad = self.activity_form.save(commit=False)
        periodo = Periodo.objects.filter(estado='abierto').order_by('-fecha_inicio').first()
        if not periodo:
            raise serializers.ValidationError({'periodo': 'No existe un período de medición abierto.'})
        actividad.funcionario = request.user
        actividad.periodo = periodo
        actividad.codigo_evidencia = self._new_evidence_code()
        actividad.save()
        self._save_evidence(actividad, request)
        return actividad

    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context['request']
        actividad = self.activity_form.save(commit=False)
        actividad.pk = instance.pk
        actividad.funcionario = instance.funcionario
        actividad.periodo = instance.periodo
        actividad.codigo_evidencia = instance.codigo_evidencia
        actividad.save()
        self._save_evidence(actividad, request)
        return actividad

    @staticmethod
    def _new_evidence_code():
        for _ in range(5):
            code = secrets.token_hex(6).upper()
            if not Actividad.objects.filter(codigo_evidencia=code).exists():
                return code
        raise serializers.ValidationError({'codigo_evidencia': 'No fue posible generar un código único.'})

    @staticmethod
    def _save_evidence(actividad, request):
        archivo = request.FILES.get('evidencia')
        if archivo:
            Evidencia.objects.create(
                actividad=actividad,
                archivo=archivo,
                formato=archivo.name.rsplit('.', 1)[-1].lower()[:10],
                tamanio_bytes=archivo.size,
                autor=request.user,
            )


class UsuarioPerfilSerializer(serializers.Serializer):
    id = serializers.IntegerField(source='pk')
    identificador_inst = serializers.CharField()
    nombres = serializers.CharField()
    apellidos = serializers.CharField()
    nombre_completo = serializers.SerializerMethodField()
    email = serializers.EmailField()
    roles = serializers.SerializerMethodField()
    rol_principal = serializers.SerializerMethodField()
    delegacion_id = serializers.IntegerField(allow_null=True)
    delegacion_nombre = serializers.SerializerMethodField()

    def get_nombre_completo(self, obj):
        return f'{obj.nombres} {obj.apellidos}'.strip()

    def get_roles(self, obj):
        return list(obj.roles.values_list('nombre', flat=True))

    def get_rol_principal(self, obj):
        first = obj.roles.values_list('nombre', flat=True).first()
        return first or 'Funcionario Territorial'

    def get_delegacion_nombre(self, obj):
        return obj.delegacion.nombre if obj.delegacion_id else ''


class DelegacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Delegacion
        fields = ('id', 'nombre', 'codigo', 'comuna', 'estado')


class CompromisoHistorialSerializer(serializers.ModelSerializer):
    autor_nombre = serializers.SerializerMethodField()
    estado_nuevo_label = serializers.CharField(source='get_estado_nuevo_display', read_only=True)
    fecha_formateada = serializers.SerializerMethodField()

    class Meta:
        model = CompromisoEstadoHistorial
        fields = (
            'id', 'estado_anterior', 'estado_nuevo', 'estado_nuevo_label',
            'autor_nombre', 'observacion', 'fecha', 'fecha_formateada',
        )

    def get_autor_nombre(self, obj):
        return f'{obj.autor.nombres} {obj.autor.apellidos}'.strip() if obj.autor_id else 'Sistema'

    def get_fecha_formateada(self, obj):
        return timezone.localtime(obj.fecha).strftime('%d/%m/%Y %H:%M')


class CompromisoEvidenciaSerializer(serializers.ModelSerializer):
    compromiso_folio = serializers.SerializerMethodField()
    compromiso_titulo = serializers.SerializerMethodField()
    archivo_nombre = serializers.SerializerMethodField()
    archivo_url = serializers.SerializerMethodField()
    autor_nombre = serializers.SerializerMethodField()
    fecha_formateada = serializers.SerializerMethodField()
    mover_a_revision = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = CompromisoEvidencia
        fields = (
            'id', 'compromiso', 'compromiso_folio', 'compromiso_titulo',
            'archivo', 'archivo_nombre', 'archivo_url', 'formato', 'tamanio_bytes',
            'comentario', 'ubicacion', 'estado', 'autor_nombre',
            'fecha_carga', 'fecha_formateada', 'mover_a_revision',
        )
        read_only_fields = (
            'id', 'compromiso_folio', 'compromiso_titulo', 'archivo_nombre',
            'archivo_url', 'formato', 'tamanio_bytes', 'estado', 'autor_nombre',
            'fecha_carga', 'fecha_formateada',
        )
        extra_kwargs = {
            'archivo': {'write_only': True, 'required': True},
        }

    def get_compromiso_folio(self, obj):
        year = obj.compromiso.fecha_registro.year if obj.compromiso and obj.compromiso.fecha_registro else timezone.localdate().year
        return f'SGR-{year}-{obj.compromiso_id:04d}'

    def get_compromiso_titulo(self, obj):
        obs = (obj.compromiso.observacion or '').strip()
        return obs.splitlines()[0][:90] if obs else f'Compromiso con {obj.compromiso.solicitante_display}'

    def get_archivo_nombre(self, obj):
        return PurePosixPath(obj.archivo.name).name if obj.archivo else ''

    def get_archivo_url(self, obj):
        request = self.context.get('request')
        rel = f'/api/evidencias/{obj.pk}/archivo/'
        return request.build_absolute_uri(rel) if request else rel

    def get_autor_nombre(self, obj):
        return f'{obj.autor.nombres} {obj.autor.apellidos}'.strip() if obj.autor_id else 'Sistema'

    def get_fecha_formateada(self, obj):
        return timezone.localtime(obj.fecha_carga).strftime('%d/%m/%Y %H:%M')

    def validate_archivo(self, value):
        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError('La fotografía no puede superar los 10 MB.')
        ext = PurePosixPath(value.name).suffix.lower().lstrip('.')
        if ext not in {'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'pdf'}:
            raise serializers.ValidationError('Formato no permitido. Usa JPG, PNG, WEBP o PDF.')
        return value

    @transaction.atomic
    def create(self, validated_data):
        from main.notifications import notificar_administradores

        mover_a_revision = validated_data.pop('mover_a_revision', False)
        archivo = validated_data['archivo']
        compromiso = validated_data['compromiso']
        user = self.context['request'].user

        evidencia = CompromisoEvidencia.objects.create(
            compromiso=compromiso,
            archivo=archivo,
            formato=PurePosixPath(archivo.name).suffix.lower().lstrip('.')[:10] or 'jpg',
            tamanio_bytes=archivo.size,
            comentario=(validated_data.get('comentario') or '').strip(),
            ubicacion=(validated_data.get('ubicacion') or '').strip(),
            autor=user,
        )

        if mover_a_revision and compromiso.estado not in {'revision', 'realizado'}:
            estado_anterior = compromiso.estado
            compromiso.estado = 'revision'
            compromiso.save(update_fields=['estado'])
            CompromisoEstadoHistorial.objects.create(
                compromiso=compromiso,
                estado_anterior=estado_anterior,
                estado_nuevo='revision',
                autor=user,
                observacion=f'Evidencia adjuntada desde app móvil ({PurePosixPath(archivo.name).name}).',
            )
        else:
            CompromisoEstadoHistorial.objects.create(
                compromiso=compromiso,
                estado_anterior=compromiso.estado,
                estado_nuevo=compromiso.estado,
                autor=user,
                observacion=f'Evidencia fotográfica cargada ({PurePosixPath(archivo.name).name}).',
            )

        notificar_administradores(
            user.pk,
            f'{user.nombres} {user.apellidos} adjuntó evidencia al compromiso SGR-{compromiso.pk:04d}.',
            tipo='evidencia',
        )
        return evidencia


class CompromisoSerializer(serializers.ModelSerializer):
    folio = serializers.SerializerMethodField()
    titulo = serializers.CharField(write_only=True, required=False, allow_blank=True)
    persona = serializers.PrimaryKeyRelatedField(
        queryset=PersonaUsuaria.objects.all(), write_only=True, required=False, allow_null=True,
    )
    rut_solicitante = serializers.CharField(write_only=True, required=False, allow_blank=True)
    nuevo_rut = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=12)
    nuevo_nombre = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=150)
    nuevo_telefono = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=20)
    delegacion_nombre = serializers.CharField(source='delegacion.nombre', read_only=True)
    responsable_nombre = serializers.SerializerMethodField()
    solicitante_nombre = serializers.CharField(source='solicitante_display', read_only=True)
    solicitante_rut = serializers.SerializerMethodField()
    estado_label = serializers.CharField(source='get_estado_display', read_only=True)
    esta_vencido = serializers.SerializerMethodField()
    evidencias_count = serializers.SerializerMethodField()
    evidencias = CompromisoEvidenciaSerializer(many=True, read_only=True)
    historial = CompromisoHistorialSerializer(source='historial_estados', many=True, read_only=True)

    class Meta:
        model = Compromiso
        fields = (
            'id', 'folio', 'titulo', 'delegacion', 'delegacion_nombre', 'periodo',
            'persona', 'nuevo_rut', 'nuevo_nombre', 'nuevo_telefono',
            'solicitante', 'solicitante_nombre', 'rut_solicitante', 'solicitante_rut',
            'territorio', 'area_apoyo', 'responsable', 'responsable_nombre',
            'fecha_comprometida', 'estado', 'estado_label', 'esta_vencido',
            'observacion', 'fecha_registro', 'evidencias_count', 'evidencias', 'historial',
        )
        read_only_fields = (
            'id', 'folio', 'delegacion_nombre', 'periodo', 'responsable', 'responsable_nombre',
            'solicitante_nombre', 'solicitante_rut', 'estado_label', 'esta_vencido',
            'fecha_registro', 'evidencias_count', 'evidencias', 'historial',
        )

    def validate(self, attrs):
        from admin_demo_app.validators import validate_chilean_rut

        delegation = attrs.get('delegacion') or (self.instance.delegacion if self.instance else None)
        user = self.context['request'].user
        if delegation and not is_api_admin(user) and delegation.pk not in user_delegation_ids(user):
            raise PermissionDenied('No puedes registrar compromisos en otra delegación.')

        if self.instance is None:
            persona = attrs.get('persona')
            rut = (attrs.pop('nuevo_rut', '') or attrs.pop('rut_solicitante', '') or '').strip().replace('.', '').upper()
            nombre = (attrs.pop('nuevo_nombre', '') or '').strip()
            telefono = (attrs.pop('nuevo_telefono', '') or '').strip()
            if persona:
                attrs['solicitante'] = persona.nombre.strip() or persona.referencia_anonima
            else:
                if not rut:
                    raise serializers.ValidationError({'nuevo_rut': 'Ingresa el RUT o selecciona una persona existente.'})
                try:
                    validate_chilean_rut(rut)
                except Exception as error:
                    raise serializers.ValidationError({'nuevo_rut': str(error)}) from error
                persona_existente = PersonaUsuaria.buscar_por_rut(rut)
                if persona_existente:
                    attrs['persona'] = persona_existente
                    attrs['solicitante'] = persona_existente.nombre.strip() or persona_existente.referencia_anonima
                else:
                    if not nombre:
                        raise serializers.ValidationError({'nuevo_nombre': 'Ingresa el nombre de la persona.'})
                    if not telefono:
                        raise serializers.ValidationError({'nuevo_telefono': 'Ingresa el teléfono de la persona.'})
                    attrs['rut_solicitante'] = rut
                    attrs['nuevo_nombre'] = nombre
                    attrs['nuevo_telefono'] = telefono
        return attrs

    def get_folio(self, obj):
        year = obj.fecha_registro.year if obj.fecha_registro else timezone.localdate().year
        return f'SGR-{year}-{obj.pk:04d}'

    def get_responsable_nombre(self, obj):
        return f'{obj.responsable.nombres} {obj.responsable.apellidos}'.strip() if obj.responsable_id else ''

    def get_solicitante_rut(self, obj):
        return obj.persona.rut if obj.persona_id and obj.persona.rut else ''

    def get_esta_vencido(self, obj):
        return bool(obj.estado != 'realizado' and obj.fecha_comprometida < timezone.localdate())

    def get_evidencias_count(self, obj):
        return obj.evidencias.count()

    @transaction.atomic
    def create(self, validated_data):
        from main.notifications import notificar_administradores

        titulo = (validated_data.pop('titulo', '') or '').strip()
        rut_solicitante = (validated_data.pop('rut_solicitante', '') or '').strip()
        persona = validated_data.pop('persona', None)
        nuevo_nombre = (validated_data.pop('nuevo_nombre', '') or '').strip()
        nuevo_telefono = (validated_data.pop('nuevo_telefono', '') or '').strip()
        observacion_raw = (validated_data.get('observacion') or '').strip()
        if titulo and not observacion_raw.startswith(titulo):
            validated_data['observacion'] = f'{titulo}\n{observacion_raw}'.strip() if observacion_raw else titulo

        user = self.context['request'].user
        periodo = Periodo.objects.filter(estado='abierto').order_by('-fecha_inicio').first()

        if persona is None and rut_solicitante:
            persona = PersonaUsuaria.crear_con_referencia_incremental(
                rut=rut_solicitante,
                nombre=nuevo_nombre,
                telefono=nuevo_telefono,
            )

        compromiso = Compromiso.objects.create(
            periodo=periodo,
            delegacion=validated_data['delegacion'],
            persona=persona,
            solicitante=validated_data['solicitante'].strip(),
            territorio=(validated_data.get('territorio') or validated_data['delegacion'].nombre).strip(),
            responsable=user,
            area_apoyo=(validated_data.get('area_apoyo') or '').strip() or None,
            fecha_comprometida=validated_data['fecha_comprometida'],
            estado=validated_data.get('estado', 'ingresado'),
            observacion=(validated_data.get('observacion') or '')[:500],
        )

        CompromisoEstadoHistorial.objects.create(
            compromiso=compromiso,
            estado_anterior=None,
            estado_nuevo=compromiso.estado,
            autor=user,
            observacion='Compromiso creado desde aplicación móvil SGR.',
        )

        notificar_administradores(
            user.pk,
            f'{user.nombres} {user.apellidos} creó el compromiso SGR-{compromiso.pk:04d} para {compromiso.solicitante}.',
            tipo='compromiso',
        )
        return compromiso

    @transaction.atomic
    def update(self, instance, validated_data):
        from main.notifications import notificar_administradores

        validated_data.pop('titulo', None)
        validated_data.pop('rut_solicitante', None)
        estado_anterior = instance.estado
        nuevo_estado = validated_data.get('estado', instance.estado)
        nota = (validated_data.get('observacion') or '').strip()
        user = self.context['request'].user

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if nuevo_estado != estado_anterior:
            CompromisoEstadoHistorial.objects.create(
                compromiso=instance,
                estado_anterior=estado_anterior,
                estado_nuevo=nuevo_estado,
                autor=user,
                observacion=f'Estado cambiado desde app móvil ({instance.get_estado_display()}).'
                if not nota else nota[:500],
            )
            notificar_administradores(
                user.pk,
                f'Compromiso SGR-{instance.pk:04d} pasó a {instance.get_estado_display()}.',
                tipo='compromiso',
            )
        return instance


class NotificacionSerializer(serializers.ModelSerializer):
    leida_bool = serializers.SerializerMethodField()
    hora = serializers.SerializerMethodField()

    class Meta:
        model = Notificacion
        fields = ('id', 'tipo', 'mensaje', 'url', 'creada', 'hora', 'leida', 'leida_bool')

    def get_leida_bool(self, obj):
        return obj.leida is not None

    def get_hora(self, obj):
        return timezone.localtime(obj.creada).strftime('%d/%m %H:%M')
