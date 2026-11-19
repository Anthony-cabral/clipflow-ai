import logging
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import or_, select, update

from backend.clipflow.config import settings
from backend.clipflow.db import Job, Session, now
from backend.clipflow.queue import celery
from backend.clipflow.storage import storage

from .media import MediaError, render_clip

logger = logging.getLogger(__name__)
cfg = settings()
RUNNING = ("validating", "rendering", "saving")


def transition(id, **values):
    with Session.begin() as db:
        db.execute(update(Job).where(Job.id == id).values(**values))


def discard_input(job):
    try:
        storage().delete_object(Bucket=cfg.s3_bucket, Key=job.input_key)
        transition(job.id, input_bytes=0)
    except Exception:
        logger.exception("Input cleanup deferred for job %s", job.id)


@celery.task(name="clipflow.render")
def render(id):
    with Session.begin() as db:
        claimed = db.execute(update(Job).where(Job.id == id, Job.status == "queued").values(
            status="validating", started_at=now(), finished_at=None, error=None))
        if not claimed.rowcount:
            return
        job = db.get(Job, id)

    try:
        with TemporaryDirectory(prefix="clipflow-") as folder:
            source, target = Path(folder) / "source.mp4", Path(folder) / "clip.mp4"
            storage().download_file(cfg.s3_bucket, job.input_key, str(source))
            render_clip(
                source, target, start=job.start, duration=job.duration, aspect=job.aspect,
                resolution=job.resolution, template=job.template, threads=cfg.ffmpeg_threads,
                max_duration=cfg.max_source_seconds, max_pixels=cfg.max_source_pixels,
                on_validated=lambda: transition(id, status="rendering"),
            )
            transition(id, status="saving")
            size = target.stat().st_size
            storage().upload_file(str(target), cfg.s3_bucket, job.output_key, ExtraArgs={"ContentType": "video/mp4"})
        transition(id, status="ready", output_bytes=size, finished_at=now())
    except (MediaError, SoftTimeLimitExceeded) as exc:
        message = str(exc) if isinstance(exc, MediaError) else "Se alcanzó el límite de tiempo de procesamiento."
        transition(id, status="failed", error=message, finished_at=now())
    except Exception:
        logger.exception("Render failed for job %s", id)
        transition(id, status="failed", error="No se pudo procesar o guardar el clip.", finished_at=now())
    discard_input(job)


@celery.task(name="clipflow.recover")
def recover():
    # A lease exceeds the hard task time limit. Interrupted renders become terminal
    # so repeated worker crashes cannot re-encode the same file indefinitely.
    with Session.begin() as db:
        db.execute(update(Job).where(Job.status.in_(RUNNING),
                                     Job.started_at < now() - timedelta(minutes=12)).values(
            status="failed", finished_at=now(), error="El worker se interrumpió durante el procesamiento."))
        db.execute(update(Job).where(Job.status == "uploading",
                                     Job.created_at < now() - timedelta(minutes=30)).values(
            status="failed", finished_at=now(), error="La subida se interrumpió."))
        queued = db.scalars(select(Job.id).where(Job.status == "queued").order_by(Job.created_at).limit(100)).all()
    for id in queued:
        render.delay(id)


@celery.task(name="clipflow.cleanup")
def cleanup():
    with Session() as db:
        jobs = db.scalars(select(Job).where(
            Job.status.in_(("ready", "failed")),
            or_(Job.input_bytes > 0, (Job.deleted_at.is_(None)) &
                or_(Job.status == "failed", Job.finished_at <= now() - timedelta(hours=cfg.retention_hours))),
        ).order_by(Job.finished_at).limit(100)).all()
    cutoff = now() - timedelta(hours=cfg.retention_hours)
    for job in jobs:
        if job.input_bytes:
            discard_input(job)
        if job.deleted_at or not job.finished_at:
            continue
        if job.status == "ready" and job.finished_at.replace(tzinfo=cutoff.tzinfo) > cutoff:
            continue
        try:
            # Delete potential orphaned uploads or outputs from interrupted tasks.
            storage().delete_object(Bucket=cfg.s3_bucket, Key=job.input_key)
            storage().delete_object(Bucket=cfg.s3_bucket, Key=job.output_key)
            transition(job.id, deleted_at=now(), input_bytes=0)
            logger.info("Temporary media deleted for job %s", job.id)
        except Exception:
            logger.exception("Output cleanup deferred for job %s", job.id)
