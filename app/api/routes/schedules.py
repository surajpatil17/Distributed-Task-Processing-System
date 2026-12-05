from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user_optional
from app.database import get_db
from app.models.scheduled_job import ScheduledJob
from app.models.user import User
from app.schemas.schedule import (
    ScheduledJobCreate,
    ScheduledJobResponse,
    ScheduledJobUpdate,
)
from app.schemas.task import TaskCreate, TaskResponse, TaskType
from app.services.task_service import TaskService

router = APIRouter(prefix="/api/v1/schedules", tags=["schedules"])


@router.post(
    "/",
    response_model=ScheduledJobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a recurring scheduled job",
)
def create_schedule(
    data: ScheduledJobCreate,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    job = ScheduledJob(
        name=data.name,
        task_type=data.task_type.value,
        priority=data.priority,
        payload=data.payload,
        interval_seconds=data.interval_seconds,
        is_active=data.is_active,
        next_run_at=now + timedelta(seconds=data.interval_seconds),
        user_id=current_user.id if current_user else None,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return ScheduledJobResponse.model_validate(job)


@router.get(
    "/",
    response_model=list[ScheduledJobResponse],
    summary="List all recurring scheduled jobs",
)
def list_schedules(
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    jobs = db.query(ScheduledJob).order_by(ScheduledJob.created_at.desc()).all()
    return [ScheduledJobResponse.model_validate(j) for j in jobs]


@router.patch(
    "/{job_id}",
    response_model=ScheduledJobResponse,
    summary="Update or pause/resume a scheduled job",
)
def update_schedule(
    job_id: UUID,
    patch: ScheduledJobUpdate,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    job = db.query(ScheduledJob).filter(ScheduledJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scheduled job {job_id} not found",
        )

    for field, value in patch.model_dump(exclude_unset=True).items():
        setattr(job, field, value)

    if patch.interval_seconds is not None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        job.next_run_at = now + timedelta(seconds=patch.interval_seconds)

    db.commit()
    db.refresh(job)
    return ScheduledJobResponse.model_validate(job)


@router.post(
    "/{job_id}/trigger",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Trigger a scheduled job immediately",
)
def trigger_schedule_now(
    job_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    job = db.query(ScheduledJob).filter(ScheduledJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scheduled job {job_id} not found",
        )

    service = TaskService(db)
    task = service.create_task(
        TaskCreate(
            name=f"[Scheduled] {job.name}",
            task_type=TaskType(job.task_type),
            priority=job.priority,
            payload=job.payload or {},
        ),
        user_id=current_user.id if current_user else job.user_id,
    )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    job.last_run_at = now
    job.run_count = (job.run_count or 0) + 1
    job.next_run_at = now + timedelta(seconds=job.interval_seconds)
    db.commit()

    return task


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a scheduled job",
)
def delete_schedule(
    job_id: UUID,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    job = db.query(ScheduledJob).filter(ScheduledJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scheduled job {job_id} not found",
        )
    db.delete(job)
    db.commit()
