from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.task import TaskType


class ScheduledJobCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    task_type: TaskType
    priority: int = Field(default=5, ge=0, le=9)
    payload: dict[str, Any] = Field(default_factory=dict)
    interval_seconds: int = Field(
        default=3600, ge=10, le=2592000, description="Run interval in seconds (10s to 30 days)"
    )
    is_active: bool = True


class ScheduledJobUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    priority: Optional[int] = Field(default=None, ge=0, le=9)
    payload: Optional[dict[str, Any]] = None
    interval_seconds: Optional[int] = Field(default=None, ge=10, le=2592000)
    is_active: Optional[bool] = None


class ScheduledJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    task_type: TaskType
    priority: int
    payload: dict[str, Any]
    interval_seconds: int
    is_active: bool
    last_run_at: Optional[datetime] = None
    next_run_at: datetime
    run_count: int
    user_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime
