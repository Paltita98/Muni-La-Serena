Proyecto SGR - Sistema de Gestión de Resultados
Este es mi proyecto para la evaluación de la universidad (INACAP). Es el diseño de un sistema web para ayudar a las delegaciones municipales a organizar las actividades de los funcionarios y los compromisos con los vecinos.

## API REST

La API usa JWT sobre los usuarios y roles existentes en el sistema. Los endpoints de negocio requieren `Authorization: Bearer <access_token>`. Los funcionarios solo consultan y modifican sus propias actividades; los perfiles administradores pueden operar los mantenedores y acceder a todos los campos de actividad. La respuesta operacional omite RUT, teléfono y nombre de contacto.

### Rutas

| Recurso | Ruta | Acceso |
| --- | --- | --- |
| Obtener access y refresh token | `POST /api/token/` | Público con credenciales válidas |
| Renovar access token | `POST /api/token/refresh/` | Público con refresh token |
| Tipos de atención (mantenedor) | `/api/catalogos-atencion/` | GET autenticado; POST, PUT, PATCH y DELETE administrador |
| Ítems de medición (mantenedor) | `/api/items-medicion/` | GET autenticado; POST, PUT, PATCH y DELETE administrador |
| Actividades (transacción) | `/api/actividades/` | JWT; funcionario limitado a sus registros, administrador con acceso completo |
| Swagger UI | `/api/docs/` | Documentación OpenAPI con Authorize |
| Esquema OpenAPI | `/api/schema/` | OpenAPI 3 |

Las colecciones usan `GET` y `POST`; los registros individuales usan `GET`, `PUT`, `PATCH` y `DELETE`. Un registro relacionado que no se pueda borrar devuelve `409 Conflict`. Los errores de validación devuelven JSON con `message`, `errors` y `status`.

### Ejecución local

Instala las dependencias con `pip install -r requirements.txt`, configura las variables de base de datos del `.env`, aplica migraciones y levanta Django:

```powershell
python manage.py migrate
python manage.py runserver
```

Las pruebas específicas de la API pueden ejecutarse con `python manage.py test api --settings=config.test_settings`; esa configuración usa SQLite en memoria y no modifica la base configurada para la aplicación.

Solicita un token usando el correo institucional o identificador institucional:

```json
{
	"username": "funcionario@muni.cl",
	"password": "contraseña"
}
```

La respuesta contiene `access` (15 minutos) y `refresh` (1 día). Envía el access token en Swagger mediante **Authorize** o en el encabezado Bearer. Para renovar, envía `{"refresh":"<refresh_token>"}` a `/api/token/refresh/`.

El registro `POST /api/actividades/` requiere `fecha_actividad`, `item`, `accion` y `descripcion`. Puede incluir `contacto_persona` o `nuevo_rut`, `nuevo_nombre` y `nuevo_telefono`; esos datos se aceptan para procesar la operación, pero no se devuelven al perfil funcionario. La imagen `evidencia` puede enviarse como `multipart/form-data` y se valida con el mismo campo de imagen del formulario web.

### Despliegue EC2

En la instancia Ubuntu, instala Python, dependencias de compilación de `mysqlclient` y el cliente MySQL; clona el proyecto, configura `.env` con secretos fuera del repositorio, instala `requirements.txt`, ejecuta `migrate` y `collectstatic`, y sirve Django detrás de Nginx y Gunicorn. El grupo de seguridad debe permitir SSH solo desde la IP administrativa y HTTP/HTTPS según el sitio. No uses `DEBUG=True` ni publiques `.env`.

La revisión debe mostrar la instancia activa, acceso SSH, entorno virtual, proceso de aplicación, base de datos, la web existente, `/api/docs/`, obtención/renovación JWT y llamadas protegidas con perfiles funcionario y administrador. Estas instrucciones no crean la instancia ni sustituyen las capturas requeridas.

¿Qué tiene este repositorio?
Diseño web (HTML): Son las pantallas del sistema (mockups). Tienen el diseño visual de cómo se vería la página para el perfil del Funcionario y del Administrador.

¿Cómo ver las pantallas?
No necesitas instalar ningún programa especial ni levantar servidores. Solo haz lo siguiente:

Descarga los archivos a tu computador.

Abre la carpeta donde se guardaron, un ejemplo es funcionario_demo, 
entramos y abrimos el templates, ahi encontraremos los archivos HTML. 

Haz doble clic en el archivo funcionario_demo.html o en admin_demo.html.

Se abrirá automáticamente en tu navegador de internet para poder ver el diseño.
