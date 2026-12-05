"""Shared PostgreSQL persistence and logging helpers for Celery workers."""

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from uuid import UUID

from app.models.task import Task
from app.models.task_log import TaskLog

logger = logging.getLogger(__name__)


def _parse_uuid(value: Optional[str]) -> Optional[UUID]:
    if not value:
        return None
    try:
        return UUID(str(value))
    except (ValueError, TypeError):
        return None


def update_task_record(
    session_factory: Callable,
    celery_task_id: Optional[str],
    task_id: Optional[str] = None,
    **kwargs: Any,
) -> None:
    """Update a Task row in PostgreSQL, matching by celery_task_id or task_id."""
    db = session_factory()
    try:
        task = None
        if celery_task_id:
            task = (
                db.query(Task)
                .filter(Task.celery_task_id == celery_task_id)
                .first()
            )
        if task is None and task_id:
            parsed = _parse_uuid(task_id)
            if parsed is not None:
                task = db.query(Task).filter(Task.id == parsed).first()

        if task is not None:
            for key, value in kwargs.items():
                setattr(task, key, value)
            db.commit()
    except Exception as exc:
        logger.warning("Failed to update task record in DB: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def add_task_log(
    session_factory: Callable,
    task_id: Optional[str],
    level: str,
    message: str,
    details: Optional[dict[str, Any]] = None,
) -> None:
    """Persist a structured execution log entry for a task in PostgreSQL."""
    parsed_id = _parse_uuid(task_id)
    if parsed_id is None:
        return

    db = session_factory()
    try:
        log_entry = TaskLog(
            task_id=parsed_id,
            level=level.upper(),
            message=message,
            details=details,
        )
        db.add(log_entry)
        db.commit()
    except Exception as exc:
        logger.warning("Failed to write task log to DB: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def mark_running(
    session_factory: Callable,
    celery_task_id: Optional[str],
    task_id: str,
    worker_id: Optional[str],
    message: str = "Task started by worker",
) -> None:
    update_task_record(
        session_factory,
        celery_task_id,
        task_id=task_id,
        status="running",
        started_at=datetime.now(timezone.utc),
        worker_id=worker_id,
        progress=5,
        progress_message=message,
    )
    add_task_log(
        session_factory,
        task_id,
        "INFO",
        message,
        {"worker_id": worker_id, "celery_task_id": celery_task_id},
    )


def mark_progress(
    session_factory: Callable,
    celery_task_id: Optional[str],
    task_id: str,
    progress: int,
    message: str,
    log_entry: bool = True,
    details: Optional[dict[str, Any]] = None,
) -> None:
    clamped = max(0, min(100, int(progress)))
    update_task_record(
        session_factory,
        celery_task_id,
        task_id=task_id,
        progress=clamped,
        progress_message=message,
    )
    if log_entry:
        add_task_log(session_factory, task_id, "INFO", message, details)


def mark_completed(
    session_factory: Callable,
    celery_task_id: Optional[str],
    task_id: str,
    result: dict[str, Any],
    output_file_path: Optional[str] = None,
    message: str = "Task completed successfully",
) -> None:
    fields: dict[str, Any] = {
        "status": "completed",
        "result": result,
        "progress": 100,
        "progress_message": message,
        "completed_at": datetime.now(timezone.utc),
        "error_message": None,
    }
    if output_file_path is not None:
        fields["output_file_path"] = output_file_path

    update_task_record(
        session_factory,
        celery_task_id,
        task_id=task_id,
        **fields,
    )
    add_task_log(
        session_factory,
        task_id,
        "INFO",
        message,
        {"output_file_path": output_file_path} if output_file_path else None,
    )


def mark_failure_or_retry(
    session_factory: Callable,
    celery_task_id: Optional[str],
    task_id: str,
    exc: Exception,
    retry_count: int,
    max_retries: int,
) -> None:
    will_retry = retry_count < max_retries
    status = "retrying" if will_retry else "failed"
    update_task_record(
        session_factory,
        celery_task_id,
        task_id=task_id,
        status=status,
        error_message=str(exc),
        retry_count=retry_count,
        progress_message=f"{'Retrying' if will_retry else 'Failed'}: {exc}",
    )
    add_task_log(
        session_factory,
        task_id,
        "WARNING" if will_retry else "ERROR",
        f"Attempt {retry_count + 1} failed: {exc}",
        {"retry_count": retry_count, "max_retries": max_retries, "will_retry": will_retry},
    )
