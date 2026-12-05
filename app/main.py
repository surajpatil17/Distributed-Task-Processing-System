"""
Distributed Task Processing System

A production-grade background job processing system built with
FastAPI, Celery, Redis, and PostgreSQL. Supports multiple task types,
horizontal worker scaling, retry with exponential backoff, recurring
schedules, JWT authentication, and real-time monitoring via WebSocket and REST APIs.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import auth, health, schedules, tasks, workers
from app.api.websocket import router as ws_router
from app.config import get_settings
from app.core.exceptions import (
    InvalidTaskTypeError,
    TaskAlreadyCompletedError,
    TaskNotFoundError,
)
from app.database import init_db

logger = logging.getLogger(__name__)
settings = get_settings()

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    logger.info("Starting Distributed Task Processing System...")
    init_db()
    logger.info("Database tables initialized.")
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title=settings.app_name,
    description=(
        "A distributed background job processing system with multiple workers, "
        "task scheduling, retry handling, file upload/export, and real-time monitoring."
    ),
    version=settings.api_version,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(tasks.router)
app.include_router(schedules.router)
app.include_router(workers.router)
app.include_router(ws_router)


# Exception handlers
@app.exception_handler(TaskNotFoundError)
async def task_not_found_handler(request: Request, exc: TaskNotFoundError):
    return JSONResponse(
        status_code=404,
        content={"detail": f"Task not found: {exc.task_id}"},
    )


@app.exception_handler(TaskAlreadyCompletedError)
async def task_completed_handler(request: Request, exc: TaskAlreadyCompletedError):
    return JSONResponse(
        status_code=409,
        content={"detail": "Task has already completed and cannot be modified."},
    )


@app.exception_handler(InvalidTaskTypeError)
async def invalid_task_type_handler(request: Request, exc: InvalidTaskTypeError):
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc)},
    )


@app.get("/", tags=["root"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": settings.app_name,
        "version": settings.api_version,
        "docs": "/docs",
        "health": "/api/v1/health",
        "auth": "/api/v1/auth",
        "tasks": "/api/v1/tasks",
        "schedules": "/api/v1/schedules",
        "workers": "/api/v1/workers",
        "websocket": "ws://localhost:8000/ws/monitor",
    }
