# Revisión de seguridad asistida por IA

## Alcance

Se utilizó IA como apoyo para revisar la autenticación, permisos por rol, exposición de datos personales, validación de entradas, errores y despliegue de la API. Las recomendaciones se contrastaron con el modelo `Usuario`, los formularios existentes y los endpoints implementados; este registro no reemplaza una auditoría de seguridad independiente.

## Recomendaciones aplicadas

| Riesgo revisado | Medida aplicada | Cómo comprobarlo |
| --- | --- | --- |
| Credenciales sin validar o usuario inactivo | El token se emite solo para usuarios activos con contraseña hasheada válida y rol asignado. | `POST /api/token/` con credenciales inválidas debe responder `401`. |
| Tokens de larga duración o reutilizados | Access token de 15 minutos; refresh de 1 día con rotación y revocación del token anterior ligada al `Usuario` municipal. | Renovar una vez funciona; reutilizar el refresh anterior responde `401`. |
| Acceso horizontal a actividades ajenas | El queryset de funcionario se limita a sus registros; solo el dueño puede cambiar actividades pendientes/en corrección. | Probar GET/DELETE de otro usuario y DELETE de actividad validada; deben denegarse. |
| Privilegios excesivos en catálogos | Lectura requiere autenticación y operaciones de escritura requieren rol administrador. | POST como funcionario devuelve `403`; POST como administrador devuelve `201`. |
| Exposición de datos personales | El serializer operacional no devuelve RUT, teléfono ni nombre del contacto; administración usa serializer separado. | Comparar respuesta de actividad para ambos perfiles en Swagger. |
| Datos malformados y archivos no válidos | Se reutilizan los ModelForms del proyecto y su validación de RUT, relaciones, cargo, organización y evidencia de imagen. | Enviar una entrada inválida y confirmar `400` con errores por campo. |
| Detalles internos en excepciones | Los errores API se normalizan como JSON; errores inesperados no incluyen trazas al cliente y se registran en el servidor. | Provocar un error de validación y revisar el JSON, no la traza interna. |
| Fuerza bruta anónima | Django REST Framework limita solicitudes anónimas de endpoints API a 30 por hora. | Configuración `DEFAULT_THROTTLE_RATES` en `config/settings.py`. |
| Hosts y transporte | Hosts se limitan con `ALLOWED_HOSTS`; redirección/cookies seguras y HSTS se activan al configurar HTTPS en el proxy. | Mantener HTTPS habilitado en el balanceador/Nginx y ajustar variables de entorno. |
| Acceso directo a evidencia | La configuración Nginx de ejemplo no publica `/media/`; la vista de previsualización verifica propietario/rol. | Solicitar una ruta `/media/...` directamente y confirmar `404`; probar la vista autorizada. |

## Configuración de producción

En `.env` configura `ALLOWED_HOSTS` con la IP o dominio real separado por comas. No subas `.env` al repositorio. Cuando Nginx termine TLS y reenvíe `X-Forwarded-Proto: https`, configura `SECURE_SSL_REDIRECT=True` y `SECURE_HSTS_SECONDS=31536000`. No actives HSTS ni redirección SSL mientras el sitio solo esté disponible por HTTP.

La tabla de revocación se crea con la migración `0021_revokedrefreshtoken`; ejecuta `python manage.py migrate` después de actualizar el repositorio.