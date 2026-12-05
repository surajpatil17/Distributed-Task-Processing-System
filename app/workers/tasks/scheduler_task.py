"""Celery Beat periodic task that dispatches due ScheduledJob rows from PostgreSQL."""

import logging
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models.scheduled_job import ScheduledJob
from app.models.task import Task
from app.models.task_log import TaskLog
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

TASK_NAME_MAP: dict[str, str] = {
    "email": "tasks.send_email",
    "bulk_email": "tasks.process_bulk_email",
    "image_processing": "tasks.process_image",
    "report_generation": "tasks.generate_report",
    "data_import": "tasks.import_data",
    "data_export": "tasks.export_data",
}

QUEUE_MAP: dict[str, str] = {
    "email": "email_queue",
    "bulk_email": "email_queue",
    "image_processing": "image_queue",
    "report_generation": "report_queue",
    "data_import": "data_queue",
    "data_export": "data_queue",
}


@celery_app.task(name="tasks.dispatch_due_schedules")
def dispatch_due_schedules() -> dict:
    """Find active ScheduledJobs whose next_run_at <= now(UTC) and enqueue them."""
    db = SessionLocal()
    dispatched = 0
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        due_jobs = (
            db.query(ScheduledJob)
            .filter(
                ScheduledJob.is_active.is_(True),
                ScheduledJob.next_run_at <= now,
            )
            .all()
        )

        for job in due_jobs:
            celery_task_name = TASK_NAME_MAP.get(job.task_type)
            queue = QUEUE_MAP.get(job.task_type, "default")
            if not celery_task_name:
                logger.warning("Unknown task_type '%s' on ScheduledJob %s", job.task_type, job.id)
                continue

            task = Task(
                name=f"[Scheduled] {job.name}",
                task_type=job.task_type,
                priority=job.priority,
                payload=job.payload or {},
                user_id=job.user_id,
                status="queued",
                progress=0,
                progress_message="Triggered by scheduler",
            )
            db.add(task)
            db.commit()
            db.refresh(task)

            async_result = celery_app.send_task(
                celery_task_name,
                args=[str(task.id)],
                kwargs={"payload": job.payload or {}},
                queue=queue,
                priority=job.priority,
            )
            task.celery_task_id = async_result.id

            db.add(
                TaskLog(
                    task_id=task.id,
                    level="INFO",
                    message=f"Enqueued from recurring schedule '{job.name}'",
                    details={"scheduled_job_id": str(job.id), "queue": queue},
                )
            )

            job.last_run_at = now
            job.run_count = (job.run_count or 0) + 1
            job.next_run_at = now + timedelta(seconds=job.interval_seconds)
            db.commit()
            dispatched += 1

        return {"dispatched": dispatched, "checked_at": now.isoformat()}
    except Exception as exc:
        logger.error("Error dispatching due schedules: %s", exc)
        db.rollback()
        raise
    finally:
        db.close()
