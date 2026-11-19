# Plan de ClipFlow AI

## Arquitectura

Next.js sirve la interfaz y un proxy del mismo origen para FastAPI. PostgreSQL guarda sesiones indirectamente mediante un token firmado de la instancia, tareas y tiempos de ejecución. Redis notifica a Celery. Los MP4 pasan por almacenamiento privado compatible con S3. Un worker independiente valida con FFprobe y convierte con FFmpeg. Su directorio local se usa únicamente como espacio de trabajo temporal.

## Fases

1. Entregar un flujo verificable en Render y Docker Compose. Autenticación de administrador, dashboard con datos persistidos, clasificación de enlaces sin descargas, subida MP4, recorte manual, presets de encuadre, descarga y progreso por etapas. Integraciones y automatizaciones muestran su disponibilidad real.
2. Incorporar Faster-Whisper, señales de audio y video, ranking semántico configurable, deduplicación y subtítulos.
3. Agregar OpenCV, encuadre inteligente, regiones de cámara y gameplay, vista previa y editor de subtítulos.
4. Incorporar metadatos oficiales y fuentes autorizadas por proveedor. Modelar disponibilidad en vivo y acceso por separado.
5. Añadir OAuth, cifrado de tokens, cola de publicaciones, confirmaciones remotas, revisión manual y reglas por destino.
6. Agregar monitoreo continuo, retención ligada al estado de cada destino, métricas de costo, concurrencia escalable y workers externos.

## Dependencias externas

- Fase 1 usa PostgreSQL, Redis, FFmpeg/FFprobe y un bucket S3 privado. Render requiere capacidad para un worker continuo. Compose incluye un servidor compatible con S3.
- Fases 2 y 3 requieren pesos del modelo y capacidad CPU o GPU según volumen.
- Fases 4 y 5 requieren credenciales, permisos, cuotas y posiblemente revisión de apps de cada plataforma.
- El modo de prueba usa un worker de concurrencia uno, archivos y duraciones limitados y exportaciones básicas. Producción incrementa capacidad y conserva el mismo contrato entre API y cola.
