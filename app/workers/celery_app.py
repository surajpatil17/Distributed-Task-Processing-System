from celery import Celery
from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "distributed_tasks",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Task tracking
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,

    # Result backend (Redis cache; PostgreSQL is authoritative)
    result_expires=3600,  # 1 hour

    # Task routes — each task family gets its own dedicated queue
    task_routes={
        "tasks.send_email": {"queue": "email_queue"},
        "tasks.process_bulk_email": {"queue": "email_queue"},
        "tasks.process_image": {"queue": "image_queue"},
        "tasks.generate_report": {"queue": "report_queue"},
        "tasks.import_data": {"queue": "data_queue"},
        "tasks.export_data": {"queue": "data_queue"},
        "tasks.dispatch_due_schedules": {"queue": "default"},
    },

    # Default retry policy
    task_default_retry_delay=10,
    task_annotations={
        "*": {
            "max_retries": 3,
            "retry_backoff": True,
            "retry_backoff_max": 600,
        }
    },

    # Worker telemetry
    worker_send_task_events=True,
    task_send_sent_event=True,

    # Celery Beat periodic scheduler checks PostgreSQL ScheduledJob table every 30s
    beat_schedule={
        "dispatch-due-scheduled-jobs": {
            "task": "tasks.dispatch_due_schedules",
            "schedule": 30.0,
        },
    },
)

# Auto-discover tasks in app.workers.tasks
celery_app.autodiscover_tasks(["app.workers.tasks"])
