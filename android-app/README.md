# SGR Móvil

Aplicación Android nativa en Kotlin y Jetpack Compose para los roles Funcionario y Delegado.

## Abrir en Android Studio

Abre la carpeta `android-app/` como proyecto. Android Studio debe tener JDK 17 y Android SDK 35. Deja que Gradle sincronice las dependencias.

Por defecto, la app apunta a `http://54.163.217.0/`. Para usar un Django local desde el emulador, cambia la propiedad a `http://10.0.2.2:8000/`. Para configurar otro servidor, crea `android-app/gradle.properties` con:

```properties
SGR_API_BASE_URL=https://tu-dominio/
```

La IP compartida actualmente usa HTTP sin cifrado. Úsala solo para pruebas con una cuenta de prueba; no envíes credenciales reales. La compilación `debug` permite HTTP; `release` lo bloquea. Para producción, publica la API por HTTPS y configura `SGR_API_BASE_URL` con esa URL.

## Funciones

- Inicio de sesión JWT y selección de experiencia a partir de los roles del perfil.
- Funcionario: inicio con período/actividades, listado de actividades, compromisos con creación, perfil y cierre de sesión.
- Login con identidad visual municipal y recuperación web de contraseña.
- Recarga manual de datos y bandeja de notificaciones con contador y acción para marcarlas como leídas.
- Actividades pendientes o en corrección: abrir detalle, capturar foto con la cámara o elegir imagen de galería; la app optimiza la imagen antes de subirla como evidencia.
- Delegado: resumen TUBO de su delegación, revisión de evidencias con aprobación/devolución y perfil.
- Renovación automática del access token usando el refresh token rotatorio.

## API móvil requerida

Además de `/api/token/`, `/api/token/refresh/`, `/api/me/`, `/api/actividades/`, `/api/compromisos/` y `/api/delegaciones/`, esta app usa:

- `GET /api/movil/personas/?q=...` para buscar personas mientras se escribe en el formulario de compromisos.
- `GET /api/periodo-actual/`
- `GET /api/movil/tubo/`
- `GET /api/movil/verificaciones/`
- `POST /api/movil/verificaciones/{evidencia_id}/`
