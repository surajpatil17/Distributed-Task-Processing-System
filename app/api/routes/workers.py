from typing import Optional

# pyrefly: ignore[missing-import]
import redis
# pyrefly: ignore[missing-import]
from fastapi import APIRouter, Depends
# pyrefly: ignore[missing-import]
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import get_current_user_optional
from app.database import get_db
from app.models.user import User
from app.services.task_service import TaskService

router = APIRouter(prefix="/api/v1/workers", tags=["workers"])

QUEUE_NAMES = ["default", "email_queue", "image_queue", "report_queue", "data_queue"]


@router.get(
    "/",
    summary="Get worker statistics",
    description="Inspect active Celery workers and their current state: "
    "active tasks, registered task types, and reserved tasks.",
)
def get_worker_stats(
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    return service.get_worker_stats()


@router.get(
    "/queues",
    summary="Get queue lengths",
    description="Return the number of pending messages in each task queue.",
)
def get_queue_lengths(
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    settings = get_settings()
    r = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)

    queues = {}
    for name in QUEUE_NAMES:
        try:
            queues[name] = r.llen(name)
        except Exception:
            queues[name] = -1

    return {"queues": queues}
