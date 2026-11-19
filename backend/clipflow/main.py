import asyncio
import logging
from datetime import timedelta
from tempfile import TemporaryFile
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select, text
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .config import auth_settings, settings
from .db import Job, Session, now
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
            "max_source_seconds": cfg.max_source_seconds, "max_resolution": cfg.max_resolution}


@app.post("/api/sources/check", dependencies=write_required)
def check_source(body: SourceRequest):
    try:
        return identify(body.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def reserve(options):
    with Session.begin() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("select pg_advisory_xact_lock(37254485)"))
        active = db.scalar(select(func.count()).select_from(Job).where(
            Job.status.in_(["uploading", "queued", "validating", "rendering", "saving"])))
        recent = db.scalar(select(func.count()).select_from(Job).where(Job.created_at >= now() - timedelta(days=1)))
        if active >= cfg.max_active_jobs or recent >= cfg.max_daily_jobs:
            raise HTTPException(429, "Se alcanzó el límite de procesamiento. Vuelve a intentarlo más tarde.")
        if options.resolution > cfg.max_resolution or options.start >= cfg.max_source_seconds:
            raise HTTPException(422, "La resolución o el inicio supera el límite de esta instalación.")
        job = Job(status="uploading", **options.model_dump(exclude={"authorized"}))
        db.add(job)
        db.flush()
        return job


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
    try:
        await run_in_threadpool(celery.send_task, "clipflow.render", args=[job.id])
    except Exception:
        logger.exception("Queue unavailable for job %s; scheduled recovery will retry", job.id)
    return data


@app.get("/api/jobs", dependencies=session_required)
def list_jobs(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    with Session() as db:
        jobs = db.scalars(select(Job).order_by(Job.created_at.desc(), Job.id).offset(offset).limit(limit))
        return [serialize(job) for job in jobs]


@app.get("/api/jobs/{id}", dependencies=session_required)
def get_job(id: UUID):
    with Session() as db:
        job = db.get(Job, str(id))
        if job is None:
            raise HTTPException(404, "Tarea no encontrada.")
        return serialize(job)


@app.get("/api/jobs/{id}/media", dependencies=session_required)
def get_media(id: UUID, download: bool = False):
    with Session() as db:
        job = db.get(Job, str(id))
        if not job or job.status != "ready" or job.deleted_at or not job.output_bytes:
            raise HTTPException(404, "El archivo temporal ya no está disponible.")
        params = {"Bucket": cfg.s3_bucket, "Key": job.output_key}
        if download:
            params["ResponseContentDisposition"] = f'attachment; filename="clipflow-{job.id}.mp4"'
        url = signing_storage().generate_presigned_url("get_object", Params=params, ExpiresIn=300)
        return {"url": url}


@app.get("/api/stats", dependencies=session_required)
def stats():
    with Session() as db:
        counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
        output = case((Job.deleted_at.is_(None), Job.output_bytes), else_=0)
        size = db.scalar(select(func.sum(Job.input_bytes + output))) or 0
        completed = db.execute(select(Job.started_at, Job.finished_at).where(
            Job.status == "ready", Job.started_at.is_not(None), Job.finished_at.is_not(None))).all()
    average = round(sum((end - start).total_seconds() for start, end in completed) / len(completed), 1) if completed else None
    return {"generated": counts.get("ready", 0), "failed": counts.get("failed", 0),
            "active": sum(counts.get(state, 0) for state in ("uploading", "queued", "validating", "rendering", "saving")),
            "storage_bytes": size, "average_seconds": average,
            "streamers": 0, "live": 0, "published": 0,
            "by_platform": {"Facebook": 0, "Instagram": 0, "YouTube": 0}}
