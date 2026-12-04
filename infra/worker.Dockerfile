FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt && useradd --create-home clipflow
ARG INSTALL_WHISPER=false
COPY backend/requirements-whisper.txt backend/requirements-whisper.txt
RUN if [ "$INSTALL_WHISPER" = "true" ]; then pip install --no-cache-dir -r backend/requirements-whisper.txt; fi
COPY --chown=clipflow:clipflow backend backend
COPY --chown=clipflow:clipflow workers workers
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
ARG INSTALL_STORIES=false
COPY backend/requirements-stories.txt backend/requirements-stories.txt
RUN if [ "$INSTALL_STORIES" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
      && rm -rf /var/lib/apt/lists/* \
      && pip install --no-cache-dir -r backend/requirements-stories.txt \
      && mkdir -p /opt/clipflow-voice \
      && python -m piper.download_voices --download-dir /opt/clipflow-voice es_ES-davefx-medium \
      && chown -R clipflow:clipflow /opt/clipflow-voice; \
    fi
RUN mkdir /schedule && chown clipflow:clipflow /schedule
USER clipflow
CMD ["celery", "-A", "backend.clipflow.queue:celery", "worker", "--loglevel=INFO", "--concurrency=1", "-B", "--schedule=/schedule/celerybeat-schedule"]
