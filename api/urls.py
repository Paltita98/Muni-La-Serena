from django.urls import include, path
from rest_framework.routers import DefaultRouter
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from .views import (
    ActividadViewSet,
    ApiTokenRefreshView,
    CatalogoTipoViewSet,
    CompromisoViewSet,
    DelegacionViewSet,
    EvidenciaMovilViewSet,
    ItemMedicionViewSet,
    MeView,
    NotificacionViewSet,
    TokenObtainView,
)


app_name = 'api'

router = DefaultRouter()
router.register('catalogos-atencion', CatalogoTipoViewSet, basename='catalogo-atencion')
router.register('items-medicion', ItemMedicionViewSet, basename='item-medicion')
router.register('actividades', ActividadViewSet, basename='actividad')
router.register('delegaciones', DelegacionViewSet, basename='delegacion')
router.register('compromisos', CompromisoViewSet, basename='compromiso')
router.register('evidencias', EvidenciaMovilViewSet, basename='evidencia')
router.register('notificaciones', NotificacionViewSet, basename='notificacion')

urlpatterns = [
    path('token/', TokenObtainView.as_view(), name='token_obtain_pair'),
    path('token/refresh/', ApiTokenRefreshView.as_view(), name='token_refresh'),
    path('me/', MeView.as_view(), name='me'),
    path('schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='api:schema'), name='swagger-ui'),
    path('', include(router.urls)),
]
