FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt && useradd --create-home clipflow
COPY --chown=clipflow:clipflow backend backend
COPY --chown=clipflow:clipflow workers workers
COPY --chmod=755 infra/start-api.sh /usr/local/bin/start-api
USER clipflow
CMD ["start-api"]
