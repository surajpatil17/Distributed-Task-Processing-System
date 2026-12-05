from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import TaskAlreadyCompletedError, TaskNotFoundError
from app.models.task import Task
from app.models.task_log import TaskLog
from app.schemas.task import (
    TaskCreate,
    TaskListResponse,
    TaskLogResponse,
    TaskResponse,
    TaskStats,
    TaskStatus,
    TaskType,
)
from app.workers.celery_app import celery_app

# Maps task type enum values -> Celery registered task names
TASK_NAME_MAP: dict[str, str] = {
    "email": "tasks.send_email",
    "bulk_email": "tasks.process_bulk_email",
    "image_processing": "tasks.process_image",
    "report_generation": "tasks.generate_report",
    "data_import": "tasks.import_data",
    "data_export": "tasks.export_data",
}

# Maps task type enum values -> Celery queue names
QUEUE_MAP: dict[str, str] = {
    "email": "email_queue",
    "bulk_email": "email_queue",
    "image_processing": "image_queue",
    "report_generation": "report_queue",
    "data_import": "data_queue",
    "data_export": "data_queue",
}


class TaskService:
    """Business-logic layer that sits between the API routes and the ORM / Celery."""

    def __init__(self, db: Session):
        self.db = db

    # ── Create ───────────────────────────────────────────────────────

    def create_task(
        self, task_data: TaskCreate, user_id: Optional[UUID] = None
    ) -> TaskResponse:
        """Persist a new task in PostgreSQL and dispatch it to a Celery worker."""
        scheduled_at = task_data.scheduled_at
        if scheduled_at is not None and scheduled_at.tzinfo is not None:
            scheduled_at_db = scheduled_at.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            scheduled_at_db = scheduled_at

        task = Task(
            name=task_data.name,
            task_type=task_data.task_type.value,
            priority=task_data.priority,
            payload=task_data.payload,
            scheduled_at=scheduled_at_db,
            user_id=user_id,
            status=TaskStatus.QUEUED.value,
            progress=0,
            progress_message=(
                f"Scheduled for {scheduled_at.isoformat()}"
                if scheduled_at
                else "Queued for worker execution"
            ),
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)

        celery_task_name = TASK_NAME_MAP[task_data.task_type.value]
        queue = QUEUE_MAP[task_data.task_type.value]

        result = celery_app.send_task(
            celery_task_name,
            args=[str(task.id)],
            kwargs={"payload": task_data.payload},
            queue=queue,
            priority=task_data.priority,
            eta=scheduled_at,
        )

        task.celery_task_id = result.id
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="INFO",
                message=f"Task created and dispatched to '{queue}'",
                details={
                    "celery_task_id": result.id,
                    "queue": queue,
                    "priority": task_data.priority,
                },
            )
        )
        self.db.commit()
        self.db.refresh(task)

        return TaskResponse.model_validate(task)

    # ── Read ─────────────────────────────────────────────────────────

    def get_task(self, task_id: UUID) -> TaskResponse:
        """Return a single task by primary key, or raise."""
        task = self.db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise TaskNotFoundError(str(task_id))
        return TaskResponse.model_validate(task)

    def get_task_record(self, task_id: UUID) -> Task:
        """Return raw SQLAlchemy Task model or raise."""
        task = self.db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise TaskNotFoundError(str(task_id))
        return task

    def get_task_logs(self, task_id: UUID) -> list[TaskLogResponse]:
        """Return execution logs for a task ordered chronologically."""
        task = self.db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise TaskNotFoundError(str(task_id))
        logs = (
            self.db.query(TaskLog)
            .filter(TaskLog.task_id == task_id)
            .order_by(TaskLog.created_at.asc())
            .all()
        )
        return [TaskLogResponse.model_validate(entry) for entry in logs]

    def list_tasks(
        self,
        page: int = 1,
        page_size: int = 20,
        status_filter: Optional[TaskStatus] = None,
        task_type_filter: Optional[TaskType] = None,
        search: Optional[str] = None,
    ) -> TaskListResponse:
        """Paginated, optionally filtered task listing."""
        query = self.db.query(Task)

        if status_filter is not None:
            query = query.filter(Task.status == status_filter.value)
        if task_type_filter is not None:
            query = query.filter(Task.task_type == task_type_filter.value)
        if search:
            query = query.filter(Task.name.ilike(f"%{search.strip()}%"))

        total = query.count()
        tasks = (
            query.order_by(Task.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return TaskListResponse(
            tasks=[TaskResponse.model_validate(t) for t in tasks],
            total=total,
            page=page,
            page_size=page_size,
        )

    # ── Cancel ───────────────────────────────────────────────────────

    def cancel_task(self, task_id: UUID) -> TaskResponse:
        """Revoke a Celery task and mark it as cancelled/failed in PostgreSQL."""
        task = self.db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise TaskNotFoundError(str(task_id))

        if task.status == TaskStatus.COMPLETED.value:
            raise TaskAlreadyCompletedError(str(task_id))

        if task.celery_task_id:
            celery_app.control.revoke(task.celery_task_id, terminate=True)

        task.status = TaskStatus.FAILED.value
        task.error_message = "Cancelled by user"
        task.progress_message = "Cancelled by user"
        task.completed_at = datetime.now(timezone.utc)
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="WARNING",
                message="Task cancelled by user",
            )
        )
        self.db.commit()
        self.db.refresh(task)

        return TaskResponse.model_validate(task)

    # ── Retry ────────────────────────────────────────────────────────

    def retry_task(self, task_id: UUID) -> TaskResponse:
        """Re-dispatch a failed or completed task to Celery."""
        task = self.db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise TaskNotFoundError(str(task_id))

        if task.status not in (TaskStatus.FAILED.value, TaskStatus.COMPLETED.value):
            raise ValueError(
                f"Only failed or completed tasks can be retried. Current status: {task.status}"
            )

        task.status = TaskStatus.QUEUED.value
        task.error_message = None
        task.result = None
        task.started_at = None
        task.completed_at = None
        task.retry_count = 0
        task.progress = 0
        task.progress_message = "Re-queued for manual retry"

        celery_task_name = TASK_NAME_MAP[task.task_type]
        queue = QUEUE_MAP[task.task_type]

        result = celery_app.send_task(
            celery_task_name,
            args=[str(task.id)],
            kwargs={"payload": task.payload},
            queue=queue,
            priority=task.priority,
        )

        task.celery_task_id = result.id
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="INFO",
                message=f"Task manually retried and dispatched to '{queue}'",
                details={"celery_task_id": result.id},
            )
        )
        self.db.commit()
        self.db.refresh(task)

        return TaskResponse.model_validate(task)

    # ── Stats ────────────────────────────────────────────────────────

    def get_task_stats(self) -> TaskStats:
        """Aggregate task counts by status and by type."""
        total = self.db.query(func.count(Task.id)).scalar() or 0

        by_status_rows = (
            self.db.query(Task.status, func.count(Task.id))
            .group_by(Task.status)
            .all()
        )
        by_status = {s: count for s, count in by_status_rows}

        by_type_rows = (
            self.db.query(Task.task_type, func.count(Task.id))
            .group_by(Task.task_type)
            .all()
        )
        by_type = {t: count for t, count in by_type_rows}

        return TaskStats(total=total, by_status=by_status, by_type=by_type)

    # ── Worker introspection ─────────────────────────────────────────

    @staticmethod
    def get_worker_stats() -> dict:
        """Query Celery for live worker health and statistics."""
        try:
            inspect = celery_app.control.inspect(timeout=2.0)
            active = inspect.active() or {}
            registered = inspect.registered() or {}
            reserved = inspect.reserved() or {}
            stats = inspect.stats() or {}
            ping = inspect.ping() or {}
        except Exception:
            return {"worker_count": 0, "workers": []}

        workers = []
        for worker_name in sorted(
            set(active) | set(registered) | set(stats) | set(ping)
        ):
            worker_stats = stats.get(worker_name, {})
            total_map = worker_stats.get("total", {})
            total_processed = sum(total_map.values()) if isinstance(total_map, dict) else 0
            workers.append(
                {
                    "name": worker_name,
                    "status": "online" if worker_name in ping or worker_name in stats else "unknown",
                    "active_tasks": len(active.get(worker_name, [])),
                    "registered_tasks": registered.get(worker_name, []),
                    "reserved_tasks": len(reserved.get(worker_name, [])),
                    "total_processed": total_processed,
                    "pool": worker_stats.get("pool", {}),
                    "stats": worker_stats,
                }
            )

        return {
            "worker_count": len(workers),
            "workers": workers,
        }
