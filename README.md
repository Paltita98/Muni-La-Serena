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

La respuesta contiene `access` (15 minutos) y `refresh` (1 día). Envía el access token en Swagger mediante **Authorize** o en el encabezado Bearer. Para renovar, envía `{"refresh":"<refresh_token>"}` a `/api/token/refresh/`; la renovación invalida el refresh anterior. La revocación persistente usa la migración `0021_revokedrefreshtoken`.

El registro `POST /api/actividades/` requiere `fecha_actividad`, `item`, `accion` y `descripcion`. Puede incluir `contacto_persona` o `nuevo_rut`, `nuevo_nombre` y `nuevo_telefono`; esos datos se aceptan para procesar la operación, pero no se devuelven al perfil funcionario. La imagen `evidencia` puede enviarse como `multipart/form-data` y se valida con el mismo campo de imagen del formulario web.

### Despliegue EC2

La instancia demostrada usa Amazon Linux y el usuario `ec2-user`. Desde la raíz del repositorio, instala dependencias del sistema (`python3.11`, `python3.11-devel`, `gcc`, `pkgconfig`, `mariadb-connector-c-devel`, `git` y `nginx`), actualiza el entorno virtual con `pip install -r requirements.txt`, ejecuta migraciones y `collectstatic`, y utiliza los ejemplos versionados en `deploy/systemd/` y `deploy/nginx/`. La secuencia de instalación y actualización está descrita abajo.

```bash
sudo dnf install -y python3.11 python3.11-devel gcc pkgconfig mariadb-connector-c-devel git nginx
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate --noinput
python manage.py collectstatic --noinput
sudo cp deploy/systemd/muni-la-serena.service /etc/systemd/system/
sudo cp deploy/nginx/muni-la-serena.conf /etc/nginx/conf.d/muni-la-serena.conf
sudo chmod o+x /home/ec2-user
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable --now muni-la-serena nginx
sudo systemctl restart muni-la-serena nginx
```

Antes de reiniciar, configura `.env` fuera de Git con `SECRET_KEY`, credenciales de base de datos y `ALLOWED_HOSTS` igual a la IP/dominio de la instancia; protege el archivo con `chmod 600 .env`. El ejemplo Nginx usa la IP publicada actualmente, `54.163.217.0`, y no expone `/media/`. Si cambia la IP o se usa un dominio, actualiza `server_name` y `ALLOWED_HOSTS`. El grupo de seguridad debe permitir SSH solo desde la IP administrativa y HTTP/HTTPS según el servicio. Para activar `SECURE_SSL_REDIRECT` y HSTS primero configura TLS en Nginx.

#### Evidencias de evaluación

1. Consola AWS mostrando la instancia EC2 activa y sus reglas de seguridad.
2. Terminal SSH mostrando usuario/host y entorno virtual activo.
3. `python --version`, `pip list`, `python manage.py check` y migraciones aplicadas.
4. Proceso Gunicorn y Nginx activos (`systemctl status`) y web existente abierta.
5. `/api/docs/` en la IP o dominio EC2 y el botón **Authorize**.
6. Obtención y renovación JWT; acceso sin token rechazado y acceso con token exitoso.
7. Petición de funcionario y administrador que demuestre permisos distintos y campos sensibles omitidos para funcionario.
8. Ejemplos JSON de `201`, `400`, `401`, `403` y `404` desde Swagger.

La revisión de seguridad apoyada por IA y sus pruebas están documentadas en [`docs/REVISION_SEGURIDAD_IA.md`](docs/REVISION_SEGURIDAD_IA.md). Las pruebas automatizadas API corren con `python manage.py test api --settings=config.test_settings`.

¿Qué tiene este repositorio?
Diseño web (HTML): Son las pantallas del sistema (mockups). Tienen el diseño visual de cómo se vería la página para el perfil del Funcionario y del Administrador.

¿Cómo ver las pantallas?
No necesitas instalar ningún programa especial ni levantar servidores. Solo haz lo siguiente:

Descarga los archivos a tu computador.

Abre la carpeta donde se guardaron, un ejemplo es funcionario_demo, 
entramos y abrimos el templates, ahi encontraremos los archivos HTML. 

Haz doble clic en el archivo funcionario_demo.html o en admin_demo.html.

Se abrirá automáticamente en tu navegador de internet para poder ver el diseño. 

Hpñaaa
