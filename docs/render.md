# Desplegar ClipFlow AI en Render

## Preparación

1. Sube el repositorio a GitHub y en Render concede acceso a ese repositorio.
2. Crea un bucket S3 privado en AWS, Cloudflare R2 u otro proveedor compatible con S3 Signature V4. Obtén una credencial para leer, escribir y eliminar objetos de ese bucket. La lectura mediante URL firmada debe ser accesible por HTTPS desde Safari. Los objetos temporales usan `inputs/` y `clips/`.
3. En el [panel de Render](https://dashboard.render.com/) elige **New → Blueprint** y selecciona el repositorio y la rama `main`.
4. Selecciona `render.yaml` para el modo económico o `infra/render.production.yaml` para el modo de producción. Revisa los servicios y costos antes de aplicar. Las dos configuraciones usan nombres diferentes.
5. Completa los valores solicitados. El bucket, endpoint y región deben coincidir entre API y worker. Puedes usar credenciales independientes para el mismo bucket.
6. Espera que el frontend, la API y el worker estén operativos. Abre el servicio web en Render, copia su URL pública HTTPS y agrega `/dashboard`. Si Render asigna el subdominio sin sufijo, la URL económica será `https://clipflow-ai.onrender.com/dashboard`. Usa la URL real mostrada por el panel de tu servicio.
7. Ingresa con `ADMIN_PASSWORD`. En **Crear clips** sube un MP4 autorizado de al menos 15 segundos, selecciona 15 segundos y verifica que la etapa llegue a **Completado**. Descarga el MP4 desde la página de la tarea.

## Variables

| Variable | Configuración |
| --- | --- |
| `ADMIN_PASSWORD` | Contraseña de la instancia. Elige una de 12 caracteres o más. |
| `APP_SECRET` | La genera Render automáticamente. Cambiarla invalida las sesiones activas. |
| `S3_BUCKET` | Nombre de tu bucket privado. |
| `S3_ENDPOINT_URL` | HTTPS y sin el nombre del bucket. Para AWS usa el endpoint regional, como `https://s3.us-east-1.amazonaws.com`. Para R2 usa `https://ID_DE_CUENTA.r2.cloudflarestorage.com`. |
| `S3_REGION` | Región del bucket. En R2 usa `auto`. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Credenciales de la API S3, configuradas en el API y el worker. |
| `DATABASE_URL`, `REDIS_URL`, `API_INTERNAL_URL` | Los Blueprints los enlazan a los servicios privados correspondientes. |
| `COOKIE_SECURE`, `CORS_ORIGINS` | Cookie segura por defecto. CORS queda vacío en el flujo web porque Next.js usa un proxy del mismo origen. Si añades un consumidor autorizado, configura sus orígenes explícitos. |
| `MAX_UPLOAD_MB`, `MAX_SOURCE_SECONDS`, `MAX_SOURCE_PIXELS`, `MAX_RESOLUTION` | Límites del archivo, duración de origen, píxeles e imagen exportada. Si cambias la duración máxima, sincronízala en la API y el worker. |
| `MAX_ACTIVE_JOBS`, `MAX_DAILY_JOBS`, `FFMPEG_THREADS` | Límites de trabajos simultáneos, trabajos en 24 horas y CPU del render. |
| `RETENTION_HOURS` | El worker conserva el MP4 final durante 24 h por defecto. Limpieza cada 15 min. |
| `S3_PUBLIC_ENDPOINT_URL` | Opcional cuando el cliente y el worker necesitan endpoints distintos. Se usa para firmar las URL de reproducción y descarga. |

La API usa `/healthz` en la red privada y el frontend expone `/healthz` por HTTPS. El modo económico migra PostgreSQL al iniciar la API. Producción usa `preDeployCommand`. Los contenedores se construyen con `npm ci` o `pip install` y arrancan con Node, Uvicorn o Celery según el servicio.

## Modos y costos

| Servicio | Económico | Producción de Fase 1 |
| --- | --- | --- |
| Frontend | Web gratuito, puede dormir por inactividad | Web de pago |
| FastAPI | Servicio privado de pago, 0.5 CPU y 512 MB | Servicio privado de pago |
| Worker FFmpeg | Un worker de pago con Beat integrado, 720p, 32 MB, origen de hasta 180 s y 2.1 MP por fotograma | Dos workers de pago y un scheduler de pago separado, hasta 1080p, 96 MB y 600 s |
| PostgreSQL | Gratuito y con caducidad de 30 días | Plan de pago |
| Key Value compatible con Redis | Gratuito y sin persistencia | Plan de pago |
| Bucket privado | Proveedor externo, según sus precios y tráfico | Proveedor externo, según sus precios y tráfico |

El frontend gratis puede enviar tráfico a servicios privados de pago en la misma región. Tras un arranque en frío, espera que el servicio web responda antes de hacer la primera carga. Si reinicia el Redis gratuito, las tareas en cola siguen registradas en PostgreSQL y Beat las vuelve a enviar cuando regresa el servicio. Comprueba el importe por región y plan en la pantalla del Blueprint. [Instancias gratuitas de Render](https://render.com/docs/free) · [Especificación de Blueprint](https://render.com/docs/blueprint-spec)

Cuando el análisis de IA requiera más capacidad, añade workers externos con acceso privado a PostgreSQL, Redis y S3. El procesamiento actual corre en CPU y las configuraciones incluidas no aprovisionan GPU ni monitoreo en directo.

## Diagnóstico

- **El frontend no contacta con la API.** Comprueba que ambos servicios comparten región, que la API escucha en su puerto enlazado y que Alembic terminó correctamente.
- **La tarea sigue en cola.** Revisa los logs del worker, su conexión Redis y que Beat esté activo en una sola instancia.
- **La carga o la descarga falla.** Confirma las credenciales S3, el endpoint, la región y el acceso HTTPS a las URL firmadas. Las URL caducan en cinco minutos.
- **El clip falla durante el recorte.** Prueba un MP4 menor, elige 15 segundos y comprueba que el rango cabe dentro de la duración de origen.
