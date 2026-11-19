from celery import Celery

from .config import settings

celery = Celery("clipflow", broker=settings().redis_url, include=["workers.tasks"])
celery.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=480,
    task_time_limit=510,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=3,
    task_publish_retry=False,
    task_default_queue="clipflow",
    beat_schedule={
        "recover-jobs": {"task": "clipflow.recover", "schedule": 60},
        "cleanup": {"task": "clipflow.cleanup", "schedule": 900},
    },
)
