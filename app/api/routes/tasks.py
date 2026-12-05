import json
import uuid
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.exceptions import TaskAlreadyCompletedError, TaskNotFoundError
from app.core.security import get_current_user_optional
from app.core.storage import get_storage_subdir, resolve_storage_path
from app.database import get_db
from app.models.user import User
from app.schemas.task import (
    TaskCreate,
    TaskListResponse,
    TaskLogResponse,
    TaskResponse,
    TaskStats,
    TaskStatus,
    TaskType,
)
from app.services.task_service import TaskService

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])

UPLOAD_ALLOWED_EXTENSIONS = {".csv", ".json", ".png", ".jpg", ".jpeg", ".webp"}


@router.post(
    "/",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new task",
    description="Submit a new task for background processing. The task is persisted "
    "in PostgreSQL and dispatched to a Celery worker via Redis.",
)
def create_task(
    task_data: TaskCreate,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    return service.create_task(
        task_data, user_id=current_user.id if current_user else None
    )


@router.post(
    "/upload",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file and queue background processing",
    description="Upload a CSV/JSON file for data_import or an image file for image_processing.",
)
async def upload_and_create_task(
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    task_type: Optional[TaskType] = Form(default=None),
    priority: int = Form(default=5, ge=0, le=9),
    operations: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    filename = file.filename or "upload"
    suffix = Path(filename).suffix.lower()
    if suffix not in UPLOAD_ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(UPLOAD_ALLOWED_EXTENSIONS))}",
        )

    inferred_type = task_type
    if inferred_type is None:
        inferred_type = (
            TaskType.DATA_IMPORT
            if suffix in {".csv", ".json"}
            else TaskType.IMAGE_PROCESSING
        )

    uploads_dir = get_storage_subdir("uploads")
    stored_name = f"{uuid.uuid4()}{suffix}"
    dest = uploads_dir / stored_name
    content = await file.read()
    dest.write_bytes(content)

    payload: dict = {
        "file_path": f"uploads/{stored_name}",
        "original_filename": filename,
        "file_size_bytes": len(content),
    }
    if inferred_type == TaskType.IMAGE_PROCESSING:
        if operations:
            try:
                parsed_ops = json.loads(operations)
                payload["operations"] = (
                    parsed_ops if isinstance(parsed_ops, list) else [str(parsed_ops)]
                )
            except json.JSONDecodeError:
                payload["operations"] = [
                    op.strip() for op in operations.split(",") if op.strip()
                ]
        else:
            payload["operations"] = ["resize", "compress"]

    task_data = TaskCreate(
        name=name or f"Process {filename}",
        task_type=inferred_type,
        priority=priority,
        payload=payload,
    )
    service = TaskService(db)
    return service.create_task(
        task_data, user_id=current_user.id if current_user else None
    )


@router.get(
    "/",
    response_model=TaskListResponse,
    summary="List tasks",
    description="Retrieve a paginated list of tasks with optional filtering by status, type, and name.",
)
def list_tasks(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    status_filter: Optional[TaskStatus] = Query(
        None, alias="status", description="Filter by task status"
    ),
    task_type: Optional[TaskType] = Query(None, description="Filter by task type"),
    search: Optional[str] = Query(None, description="Filter by task name"),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    return service.list_tasks(
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        task_type_filter=task_type,
        search=search,
    )


@router.get(
    "/stats",
    response_model=TaskStats,
    summary="Get task statistics",
    description="Aggregate counts of tasks grouped by status and by type.",
)
def get_task_stats(
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    return service.get_task_stats()


@router.get(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Get task details",
    description="Retrieve full details of a single task by its ID.",
)
def get_task(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    try:
        return service.get_task(task_id)
    except TaskNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )


@router.get(
    "/{task_id}/logs",
    response_model=list[TaskLogResponse],
    summary="Get task execution logs",
    description="Retrieve chronological worker execution logs stored in PostgreSQL.",
)
def get_task_logs(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    try:
        return service.get_task_logs(task_id)
    except TaskNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )


@router.get(
    "/{task_id}/download",
    summary="Download generated task output file",
    description="Download PDF reports, processed images, or exported CSV/JSON files produced by a task.",
)
def download_task_output(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    try:
        task = service.get_task_record(task_id)
    except TaskNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )

    if not task.output_file_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This task has no downloadable output file",
        )

    try:
        resolved = resolve_storage_path(task.output_file_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid file path")

    if not resolved.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Output file not found on storage",
        )

    return FileResponse(path=str(resolved), filename=resolved.name)


@router.post(
    "/{task_id}/cancel",
    response_model=TaskResponse,
    summary="Cancel a task",
    description="Revoke a running or queued task. Completed tasks cannot be cancelled.",
)
def cancel_task(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    try:
        return service.cancel_task(task_id)
    except TaskNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )
    except TaskAlreadyCompletedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task {task_id} is already completed and cannot be cancelled",
        )


@router.post(
    "/{task_id}/retry",
    response_model=TaskResponse,
    summary="Retry a failed task",
    description="Re-dispatch a failed or completed task for another attempt.",
)
def retry_task(
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    service = TaskService(db)
    try:
        return service.retry_task(task_id)
    except TaskNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
