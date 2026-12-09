from django.urls import path
from . import views

app_name = 'main'

urlpatterns = [
    path('', views.login_view, name='login_view'),
    path('login/', views.login_view, name='login_view'),
    path('cerrar-sesion/', views.logout_view, name='logout_view'),
    path('primer-cambio-password/', views.primer_cambio_password, name='primer_cambio_password'),
    path('notificaciones/<int:notification_id>/leer/', views.marcar_notificacion_leida, name='marcar_notificacion_leida'),
    path('notificaciones/leer-todas/', views.marcar_todas_notificaciones_leidas, name='marcar_todas_notificaciones_leidas'),
    path('tubo/estado/', views.actualizar_estado_tubo_view, name='actualizar_estado_tubo_view'),
    path('panel-rol/', views.role_dashboard_view, name='role_dashboard_view'),
    path('manual-usuario/', views.manual_usuario_view, name='manual_usuario_view'),
    path('organizaciones-comunitarias/panel/', views.organizaciones_comunitarias_dashboard_view, name='organizaciones_comunitarias_dashboard_view'),
    path('organizaciones-comunitarias/organizaciones/', views.organizaciones_jjvv_list_view, name='organizaciones_jjvv_list_view'),
    path('organizaciones-comunitarias/usuarios-directiva/buscar/', views.buscar_usuarios_directiva_view, name='buscar_usuarios_directiva_view'),
    path('organizaciones-comunitarias/usuarios-directiva/nuevo/', views.crear_usuario_directiva_view, name='crear_usuario_directiva_view'),
    path('organizaciones-comunitarias/organizaciones/nueva/', views.nueva_organizacion_jjvv_view, name='nueva_organizacion_jjvv_view'),
    path('organizaciones-comunitarias/organizaciones/<int:organizacion_id>/editar/', views.editar_organizacion_jjvv_view, name='editar_organizacion_jjvv_view'),
    path('organizaciones-comunitarias/organizaciones/<int:organizacion_id>/eliminar/', views.eliminar_organizacion_jjvv_view, name='eliminar_organizacion_jjvv_view'),
    path('recuperar-password/', views.recuperar_password, name='recuperar_password'),
    path('validar-codigo/', views.validar_codigo, name='validar_codigo'),
    path('reenviar-codigo/', views.reenviar_codigo, name='reenviar_codigo'),
    path('nueva-password/', views.nueva_password, name='nueva_password'),
]

