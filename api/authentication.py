from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.settings import api_settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension

from admin_demo_app.models import Usuario


class UsuarioJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        try:
            user_id = validated_token[api_settings.USER_ID_CLAIM]
            user = Usuario.objects.prefetch_related('roles').get(pk=user_id, estado='activo')
        except (KeyError, Usuario.DoesNotExist, TypeError, ValueError) as error:
            raise InvalidToken('El token no corresponde a un usuario activo.') from error
        if user.debe_cambiar_password:
            raise AuthenticationFailed('Debe cambiar su contraseña antes de usar la API.')
        return user


class UsuarioJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = 'api.authentication.UsuarioJWTAuthentication'
    name = 'BearerAuth'

    def get_security_definition(self, auto_schema):
        return {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'}