# ClipFlow AI

Estudio web privado de clips en español. La Fase 1 procesa archivos MP4 con un worker independiente y conserva el historial de cada tarea.

## Funciones disponibles

- Inicio de sesión de un administrador y navegación adaptable a móvil, tablet y escritorio.
- Clasificación de enlaces de YouTube, Twitch, Kick, TikTok y Facebook. Los enlaces de videos concretos de YouTube se pueden abrir con su reproductor integrado y visualizar por tramos.
- Subida y vista previa de MP4. Detección automática de momentos por audio y movimiento, con transcripción opcional de Faster-Whisper, puntuación estimada y umbral configurable. También puedes recortar desde un segundo elegido.
- Exportación de 15, 30, 45 o 60 segundos en 9:16, 16:9 o 1:1. El formato predeterminado es vertical y de 30 segundos.
- Video original con fondo desenfocado o recorte centrado. Salida H.264, audio AAC si existe una pista de audio y MP4 de inicio rápido. La configuración define si se permite 1080p.
- Cola persistida en PostgreSQL, etapas reales, historial, reproducción, descarga y métricas de actividad registradas. El entorno local puede usar `SERVE_MEDIA_THROUGH_API=true` para servir los clips con la sesión del estudio cuando S3 solo es accesible desde la API.
- Almacenamiento privado S3. El origen se retira al terminar el trabajo, y el MP4 exportado expira tras el período configurado. Celery Beat recupera trabajos en cola y limpia archivos de tareas terminales.
- **Videos automáticos** elige un tema al abrir la sección, narra en español y exporta una historia vertical con ilustraciones animadas y subtítulos por tramo. Las ilustraciones cambian según el tema y se animan junto con la narración. Genera un episodio al día por instalación y usa la API de Wikipedia para buscar temas.

El análisis semántico avanzado, los subtítulos, los diseños con regiones, la importación directa de enlaces, el monitoreo, OAuth y la publicación están planificados en [PLAN.md](PLAN.md).

## Probar con Docker Compose

Configura credenciales de desarrollo en el archivo local y arranca el proyecto con Docker y Compose v2.

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
```

Abre `http://localhost:3000/dashboard` e inicia sesión con `ADMIN_PASSWORD`. PostgreSQL y el almacenamiento S3 local de SeaweedFS usan volúmenes de Compose. Solo el frontend y el puerto S3 se enlazan a loopback. Para sustituir `POSTGRES_PASSWORD`, usa una contraseña apta para URLs o codifica sus caracteres reservados en `DATABASE_URL`.

Para habilitar **Videos automáticos** en Compose, pon `INSTALL_STORIES=true` en `.env` antes de construir. La imagen del worker incluye la voz Piper al compilar. En Render agrega `INSTALL_STORIES=true` al worker y `STORIES_ENABLED=true` a la API, y vuelve a desplegar ambos. Para cambiar el día de corte, configura `STORY_TIMEZONE` en la API.

Para una primera prueba puedes generar un MP4 sintético de 40 segundos y subirlo desde el panel.

```bash
ffmpeg -f lavfi -i testsrc2=size=640x360:rate=24 -f lavfi -i sine=frequency=440 -t 40 -c:v libx264 -c:a aac prueba.mp4
```

## GitHub

El repositorio incluye la rama `main` y un workflow de GitHub Actions. Crea un repositorio privado vacío en tu cuenta y conecta el entorno de Codex a ese repositorio. Desde una sesión con acceso de escritura ejecuta:

```bash
git remote add origin https://github.com/TU_USUARIO/clipflow-ai.git
git push -u origin main
```

Si el código llegó como ZIP, descomprímelo e inicializa Git antes de ejecutar los comandos anteriores con `git init -b main`, `git add .` y `git commit -m "Implementar Fase 1 de ClipFlow AI"`. Desde iPhone puedes subir la carpeta descomprimida usando la terminal web de un Codespace. Configura secretos en Render o en un archivo local ignorado por Git.

## Render

Sigue la [guía de despliegue en Render](docs/render.md) para preparar el bucket, elegir Blueprint y obtener la URL HTTPS de Safari.

## Pruebas

```bash
python -m pip install -r backend/requirements-test.txt
python -m pytest backend/tests
docker compose --env-file .env.example config --quiet
cd frontend
npm ci
npm run build
npm run typecheck
```

El conjunto de backend necesita FFmpeg y FFprobe en el PATH. Verifica autenticación, permisos de acción, enlaces, validación de MP4, migración, dos plantillas, renderizado, almacenamiento y caducidad. Usa dobles de Redis y S3 en las pruebas automáticas del backend.

## Componentes

| Directorio | Responsable |
| --- | --- |
| `frontend` | Next.js, TypeScript, Tailwind CSS, componentes estilo shadcn/ui con Radix y Lucide y proxy HTTP del mismo origen |
| `backend` | FastAPI, validación, sesión, consultas y migraciones Alembic |
| `workers` | Celery, FFprobe, render FFmpeg, recuperación y limpieza |
| `infra` | Imágenes del backend y configuración de producción |
| `docs` | Despliegue y alcance de los conectores |
