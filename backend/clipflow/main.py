import asyncio
import logging
import re
from datetime import timedelta
from tempfile import TemporaryFile
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from botocore.exceptions import ClientError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select, text
from sqlalchemy.exc import IntegrityError
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .config import auth_settings, settings
from .db import ACTIVE_STATES, Job, Session, now
from .queue import celery
from .security import COOKIE, SESSION_SECONDS, require_action, require_session, signer, verify_password
from .sources import SourceRequest, identify
from .storage import signing_storage, storage

logger = logging.getLogger(__name__)
cfg = settings()
auth_settings()
app = FastAPI(title="ClipFlow AI", docs_url=None, redoc_url=None, openapi_url=None)
if cfg.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in cfg.cors_origins.split(",")],
        allow_credentials=True, allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-ClipFlow-Action"],
    )

session_required = [Depends(require_session)]
write_required = [Depends(require_session), Depends(require_action)]


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ClipOptions(BaseModel):
    authorized: bool
    title: str = Field(min_length=1, max_length=180)
    start: float = Field(default=0, ge=0, allow_inf_nan=False)
    duration: int = 30
    aspect: Literal["9:16", "16:9", "1:1"] = "9:16"
    resolution: int = 720
    template: Literal["original", "center"] = "original"
    mode: Literal["manual", "automatic"] = "manual"
    max_clips: int = Field(default=3, ge=1, le=20)
    min_score: int = Field(default=55, ge=1, le=100)

    @field_validator("duration")
    @classmethod
    def duration_supported(cls, value):
        if value not in (15, 30, 45, 60):
            raise ValueError("La duración debe ser de 15, 30, 45 o 60 segundos.")
        return value

    @field_validator("resolution")
    @classmethod
    def resolution_supported(cls, value):
        if value not in (720, 1080):
            raise ValueError("La resolución debe ser de 720p o 1080p.")
        return value


def serialize(job):
    return {key: getattr(job, key) for key in (
        "id", "title", "status", "start", "duration", "aspect", "resolution", "template",
        "mode", "clips", "max_clips", "min_score",
        "story_source",
        "input_bytes", "output_bytes", "error", "created_at", "started_at", "finished_at", "deleted_at",
    )}


@app.get("/healthz")
def health():
    try:
        with Session() as db:
            db.execute(select(Job.id).limit(1))
    except Exception:
        raise HTTPException(503, "Base de datos no disponible.") from None
    return {"status": "ok"}


@app.post("/api/login", dependencies=[Depends(require_action)])
def login(body: Login, response: Response):
    verify_password(body.password)
    response.set_cookie(COOKIE, signer().dumps("admin"), max_age=SESSION_SECONDS,
                        secure=cfg.cookie_secure, httponly=True, samesite="lax")
    return {"authenticated": True}


@app.post("/api/logout", dependencies=[Depends(require_action)])
def logout(response: Response):
    response.delete_cookie(COOKIE, secure=cfg.cookie_secure, httponly=True, samesite="lax")
    return {"authenticated": False}


@app.get("/api/session", dependencies=session_required)
def session():
    return {"authenticated": True, "max_upload_mb": cfg.max_upload_mb,
            "max_source_seconds": cfg.max_source_seconds, "max_resolution": cfg.max_resolution,
            "max_auto_clips": cfg.max_auto_clips, "stories_enabled": cfg.stories_enabled}


@app.post("/api/sources/check", dependencies=write_required)
def check_source(body: SourceRequest):
    try:
        return identify(body.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def lock_queue(db):
    if db.bind.dialect.name == "postgresql":
        db.execute(text("select pg_advisory_xact_lock(37254485)"))


def check_queue_limits(db):
    active = db.scalar(select(func.count()).select_from(Job).where(Job.status.in_(ACTIVE_STATES)))
    recent = db.scalar(select(func.count()).select_from(Job).where(Job.created_at >= now() - timedelta(days=1)))
    if active >= cfg.max_active_jobs or recent >= cfg.max_daily_jobs:
        raise HTTPException(429, "Se alcanzó el límite de procesamiento. Vuelve a intentarlo más tarde.")


def reserve(options):
    with Session.begin() as db:
        lock_queue(db)
        check_queue_limits(db)
        if options.resolution > cfg.max_resolution or options.start >= cfg.max_source_seconds:
            raise HTTPException(422, "La resolución o el inicio supera el límite de esta instalación.")
        if options.mode == "automatic" and options.max_clips > cfg.max_auto_clips:
            raise HTTPException(422, f"Puedes generar hasta {cfg.max_auto_clips} clips por video.")
        job = Job(status="uploading", **options.model_dump(exclude={"authorized"}))
        db.add(job)
        db.flush()
        return job


def enqueue(id):
    try:
        celery.send_task("clipflow.render", args=[id])
    except Exception:
        logger.exception("Queue unavailable for job %s; scheduled recovery will retry", id)


@app.post("/api/stories/today", status_code=202, dependencies=write_required)
def today_story():
    if not cfg.stories_enabled:
        raise HTTPException(503, "El generador de historias no está habilitado en esta instalación.")
    day = now().astimezone(ZoneInfo(cfg.story_timezone)).date().isoformat()
    lookup = select(Job).where(Job.story_day == day)
    try:
        with Session.begin() as db:
            lock_queue(db)
            if existing := db.scalar(lookup):
                return serialize(existing)
            check_queue_limits(db)
            job = Job(title="Video automático", status="queued", mode="story", story_day=day,
                      start=0, duration=0, aspect="9:16", resolution=720, template="original")
            db.add(job)
            db.flush()
    except IntegrityError:
        with Session() as db:
            if existing := db.scalar(lookup):
                return serialize(existing)
        raise
    enqueue(job.id)
    return serialize(job)


def record_upload(id, size=0, error=None):
    with Session.begin() as db:
        job = db.get(Job, id)
        job.input_bytes = size
        job.status = "failed" if error else "queued"
        job.error = error
        job.finished_at = now() if error else None
        return serialize(job)


@app.post("/api/jobs", status_code=202, dependencies=write_required)
async def create_job(request: Request, options: ClipOptions = Query()):
    if not options.authorized:
        raise HTTPException(422, "Confirma que tienes permiso para procesar el video.")
    limit = cfg.max_upload_mb * 1024**2
    if request.headers.get("content-type", "").split(";")[0].lower() != "video/mp4":
        raise HTTPException(415, "Sube un archivo MP4.")
    declared = request.headers.get("content-length")
    if declared and (not declared.isdecimal() or int(declared) > limit):
        raise HTTPException(413, f"El límite es de {cfg.max_upload_mb} MB.")
    job = await run_in_threadpool(reserve, options)
    size = 0
    try:
        with TemporaryFile() as media:
            async with asyncio.timeout(180):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"El límite es de {cfg.max_upload_mb} MB.")
                    await run_in_threadpool(media.write, chunk)
            media.seek(0)
            header = media.read(12)
            if len(header) < 12 or header[4:8] != b"ftyp":
                raise HTTPException(422, "El archivo no tiene una cabecera MP4 compatible.")
            media.seek(0)
            await run_in_threadpool(storage().put_object, Bucket=cfg.s3_bucket, Key=job.input_key,
                                    Body=media, ContentLength=size, ContentType="video/mp4")
    except (HTTPException, ClientDisconnect, TimeoutError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "La carga se interrumpió."
        await run_in_threadpool(record_upload, job.id, error=detail)
        raise HTTPException(exc.status_code if isinstance(exc, HTTPException) else 408, detail) from None
    except Exception:
        logger.exception("Storage upload failed for job %s", job.id)
        detail = "El almacenamiento temporal no está disponible."
        await run_in_threadpool(record_upload, job.id, error=detail)
        raise HTTPException(503, detail) from None

    data = await run_in_threadpool(record_upload, job.id, size)
    await run_in_threadpool(enqueue, job.id)
    return data


@app.get("/api/jobs", dependencies=session_required)
def list_jobs(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    with Session() as db:
        jobs = db.scalars(select(Job).where(Job.mode != "story")
                          .order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit))
        return [serialize(job) for job in jobs]


@app.get("/api/jobs/{id}", dependencies=session_required)
def get_job(id: UUID):
    with Session() as db:
        job = db.get(Job, str(id))
        if job is None:
            raise HTTPException(404, "Tarea no encontrada.")
        return serialize(job)


def media_key(id, clip):
    with Session() as db:
        job = db.get(Job, str(id))
        if not job or job.status != "ready" or job.deleted_at or not job.output_bytes:
            raise HTTPException(404, "El archivo temporal ya no está disponible.")
        if job.mode == "automatic" and any(entry["number"] == clip for entry in job.clips):
            return job.clip_key(clip), f"clipflow-{job.id}-{clip}.mp4"
        if job.mode in ("manual", "story") and clip == 1:
            return job.output_key, f"clipflow-{job.id}.mp4"
        raise HTTPException(404, "Clip no encontrado.")


@app.get("/api/jobs/{id}/media", dependencies=session_required)
def get_media(id: UUID, download: bool = False, clip: int = Query(1, ge=1, le=20)):
    key, filename = media_key(id, clip)
    if cfg.serve_media_through_api:
        return {"url": f"/api/jobs/{id}/file?clip={clip}&download={str(download).lower()}"}
    params = {"Bucket": cfg.s3_bucket, "Key": key}
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    url = signing_storage().generate_presigned_url("get_object", Params=params, ExpiresIn=300)
    return {"url": url}


@app.get("/api/jobs/{id}/file", dependencies=session_required)
def stream_media(id: UUID, request: Request, download: bool = False, clip: int = Query(1, ge=1, le=20)):
    if not cfg.serve_media_through_api:
        raise HTTPException(404, "Ruta de reproducción no disponible.")
    key, filename = media_key(id, clip)
    params = {"Bucket": cfg.s3_bucket, "Key": key}
    requested_range = request.headers.get("range")
    if requested_range:
        if not re.fullmatch(r"bytes=(?:[0-9]{1,18}-[0-9]{0,18}|-[0-9]{1,18})", requested_range):
            raise HTTPException(416, "Rango de reproducción no válido.")
        params["Range"] = requested_range
    try:
        item = storage().get_object(**params)
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code in ("NoSuchKey", "404"):
            raise HTTPException(404, "El archivo temporal ya no está disponible.") from None
        if code == "InvalidRange":
            raise HTTPException(416, "Rango de reproducción no válido.") from None
        logger.exception("Media stream unavailable for job %s", id)
        raise HTTPException(503, "El almacenamiento temporal no está disponible.") from None
    body = item["Body"]
    headers = {"Content-Length": str(item["ContentLength"]), "Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    if "ContentRange" in item:
        headers["Content-Range"] = item["ContentRange"]
    return StreamingResponse(body.iter_chunks(chunk_size=256 * 1024), media_type="video/mp4",
                             status_code=206 if "ContentRange" in item else 200, headers=headers,
                             background=BackgroundTask(body.close))


@app.get("/api/stats", dependencies=session_required)
def stats():
    with Session() as db:
        counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
        output = case((Job.deleted_at.is_(None), Job.output_bytes), else_=0)
        size = db.scalar(select(func.sum(Job.input_bytes + output))) or 0
        clip_count = case((Job.mode == "automatic", func.json_array_length(Job.clips)), else_=1)
        generated = db.scalar(select(func.sum(clip_count)).where(Job.status == "ready", Job.mode != "story")) or 0
        completed = db.execute(select(Job.started_at, Job.finished_at).where(
            Job.status == "ready", Job.started_at.is_not(None), Job.finished_at.is_not(None))).all()
    average = round(sum((end - start).total_seconds() for start, end in completed) / len(completed), 1) if completed else None
    return {"generated": generated, "failed": counts.get("failed", 0),
            "active": sum(counts.get(state, 0) for state in ACTIVE_STATES),
            "storage_bytes": size, "average_seconds": average,
            "streamers": 0, "live": 0, "published": 0,
            "by_platform": {"Facebook": 0, "Instagram": 0, "YouTube": 0}}
