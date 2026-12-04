import logging
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import or_, select, update

from backend.clipflow.config import settings
from backend.clipflow.db import PROCESSING_STATES, Job, Session, now
from backend.clipflow.queue import celery
from backend.clipflow.storage import storage

from .highlights import find_highlights
from .media import MediaError, inspect_video, render_clip
from .story_topics import choose_story
from .story_video import generate_story_video

logger = logging.getLogger(__name__)
cfg = settings()
def transition(id, **values):
    with Session.begin() as db:
        db.execute(update(Job).where(Job.id == id).values(**values))


def discard_input(job):
    try:
        storage().delete_object(Bucket=cfg.s3_bucket, Key=job.input_key)
        transition(job.id, input_bytes=0)
    except Exception:
        logger.exception("Input cleanup deferred for job %s", job.id)


def save_clip(job, source, target, video, *, start, key):
    transition(job.id, status="rendering")
    render_clip(
        source, target, video=video, start=start, duration=job.duration, aspect=job.aspect,
        resolution=job.resolution, template=job.template, threads=cfg.ffmpeg_threads,
    )
    size = store_output(job, target, key)
    target.unlink()
    return size


def store_output(job, target, key):
    transition(job.id, status="saving")
    size = target.stat().st_size
    storage().upload_file(str(target), cfg.s3_bucket, key, ExtraArgs={"ContentType": "video/mp4"})
    return size


def render_job(job, source, target):
    video = inspect_video(source, cfg.max_source_seconds, cfg.max_source_pixels)
    if job.mode == "manual":
        size = save_clip(job, source, target, video, start=job.start, key=job.output_key)
        return {"status": "ready", "output_bytes": size}

    transition(job.id, status="analyzing")
    highlights = find_highlights(
        source, video, duration=job.duration, limit=job.max_clips, min_score=job.min_score,
        threads=cfg.ffmpeg_threads, whisper_model=cfg.whisper_model,
    )
    if not highlights:
        return {"status": "no_matches"}

    clips = []
    output_bytes = 0
    for number, highlight in enumerate(highlights, start=1):
        output_bytes += save_clip(job, source, target, video, start=highlight.start, key=job.clip_key(number))
        clips.append({"number": number, "start": highlight.start, "score": highlight.score})
    return {"status": "ready", "output_bytes": output_bytes, "clips": clips}


def render_daily_story(job, folder, target):
    transition(job.id, status="analyzing")
    with Session() as db:
        recently_used = set(db.scalars(select(Job.title).where(Job.mode == "story", Job.status == "ready")
                                       .order_by(Job.created_at.desc()).limit(30)))
    story = choose_story(job.story_day, recently_used)
    transition(job.id, status="rendering", title=story.title, story_source=story.source)
    duration = generate_story_video(story, folder, target, cfg.story_voice, cfg.ffmpeg_threads)
    size = store_output(job, target, job.output_key)
    return {"status": "ready", "duration": duration, "output_bytes": size}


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
            if job.mode == "story":
                result = render_daily_story(job, Path(folder), target)
            else:
                storage().download_file(cfg.s3_bucket, job.input_key, str(source))
                result = render_job(job, source, target)
        transition(id, **result, finished_at=now())
    except (MediaError, SoftTimeLimitExceeded) as exc:
        message = str(exc) if isinstance(exc, MediaError) else "Se alcanzó el límite de tiempo de procesamiento."
        transition(id, status="failed", error=message, finished_at=now())
    except Exception:
        logger.exception("Render failed for job %s", id)
        transition(id, status="failed", error="No se pudo procesar o guardar el video.", finished_at=now())
    if job.input_bytes:
        discard_input(job)


@celery.task(name="clipflow.recover")
def recover():
    # A lease exceeds the hard task time limit. Interrupted renders become terminal
    # so repeated worker crashes cannot re-encode the same file indefinitely.
    with Session.begin() as db:
        db.execute(update(Job).where(Job.status.in_(PROCESSING_STATES),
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
            Job.status.in_(("ready", "failed", "no_matches")),
            or_(Job.input_bytes > 0, (Job.deleted_at.is_(None)) &
                or_(Job.status != "ready", Job.finished_at <= now() - timedelta(hours=cfg.retention_hours))),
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
            if job.mode == "automatic":
                keys = [job.clip_key(number) for number in range(1, job.max_clips + 1)]
            else:
                keys = [job.output_key]
            for key in keys:
                storage().delete_object(Bucket=cfg.s3_bucket, Key=key)
            transition(job.id, deleted_at=now(), input_bytes=0)
            logger.info("Temporary media deleted for job %s", job.id)
        except Exception:
            logger.exception("Output cleanup deferred for job %s", job.id)
