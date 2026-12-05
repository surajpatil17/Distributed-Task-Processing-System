from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TaskType(str, Enum):
    EMAIL = "email"
    BULK_EMAIL = "bulk_email"
    IMAGE_PROCESSING = "image_processing"
    REPORT_GENERATION = "report_generation"
    DATA_IMPORT = "data_import"
    DATA_EXPORT = "data_export"


class TaskStatus(str, Enum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"


# ── Request Schemas ──────────────────────────────────────────────────


class TaskCreate(BaseModel):
    name: str = Field(
        ..., min_length=1, max_length=255, description="Human-readable task name"
    )
    task_type: TaskType = Field(..., description="Type of task to execute")
    priority: int = Field(
        default=5, ge=0, le=9, description="Priority 0 (lowest) to 9 (highest)"
    )
    payload: dict[str, Any] = Field(
        default_factory=dict, description="Task-specific parameters"
    )
    scheduled_at: Optional[datetime] = Field(
        default=None, description="Schedule task for future execution (UTC)"
    )


class TaskStatusUpdate(BaseModel):
    status: TaskStatus


# ── Response Schemas ─────────────────────────────────────────────────


class TaskLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    level: str
    message: str
    details: Optional[dict[str, Any]] = None
    created_at: datetime


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    task_type: TaskType
    status: TaskStatus
    priority: int
    user_id: Optional[UUID] = None
    payload: dict[str, Any]
    result: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    progress: int = 0
    progress_message: Optional[str] = None
    output_file_path: Optional[str] = None
    retry_count: int
    max_retries: int
    celery_task_id: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    worker_id: Optional[str] = None


class TaskListResponse(BaseModel):
    tasks: list[TaskResponse]
    total: int
    page: int
    page_size: int


class TaskStats(BaseModel):
    total: int
    by_status: dict[str, int] = Field(
        default_factory=dict, description="Task count per status"
    )
    by_type: dict[str, int] = Field(
        default_factory=dict, description="Task count per task type"
    )
