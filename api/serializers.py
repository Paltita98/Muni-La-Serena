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
from admin_demo_app.models import (
    Actividad, CatalogoTipo, Evidencia, ItemMedicion, Periodo, PersonaUsuaria,
    RevokedRefreshToken,
)
from funcionario_demo_app.forms import ActividadForm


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