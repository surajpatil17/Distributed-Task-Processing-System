"""
WebSocket endpoint for real-time task monitoring.

Clients connect and receive live updates about:
- Task status & progress changes (created, started, progress, completed, failed)
- Worker heartbeats and availability
- Queue depth metrics
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Set
from uuid import UUID

# pyrefly: ignore[missing-import]
import redis
# pyrefly: ignore[missing-import]
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
# pyrefly: ignore[missing-import]
from sqlalchemy import func

from app.config import get_settings
from app.database import SessionLocal
from app.models.task import Task
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
router = APIRouter()

MONITORED_QUEUES = ["default", "email_queue", "image_queue", "report_queue", "data_queue"]


class ConnectionManager:
    """Manages active WebSocket connections and broadcasts updates."""

    def __init__(self):
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(
            "WebSocket client connected. Total: %d", len(self.active_connections)
        )

    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)
        logger.info(
            "WebSocket client disconnected. Total: %d", len(self.active_connections)
        )

    async def broadcast(self, message: dict):
        """Send a message to all connected clients."""
        dead_connections = set()
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                dead_connections.add(connection)
        self.active_connections -= dead_connections


manager = ConnectionManager()


class UUIDEncoder(json.JSONEncoder):
    """JSON encoder that handles UUID and datetime objects."""

    def default(self, obj):
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


def _get_queue_lengths() -> dict:
    """Get current length of each task queue from Redis."""
    settings = get_settings()
    try:
        r = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
        return {q: r.llen(q) for q in MONITORED_QUEUES}
    except Exception:
        return {q: 0 for q in MONITORED_QUEUES}


def _get_task_counts() -> dict:
    """Get task counts grouped by status."""
    db = SessionLocal()
    try:
        rows = (
            db.query(Task.status, func.count(Task.id))
            .group_by(Task.status)
            .all()
        )
        return {status: count for status, count in rows}
    finally:
        db.close()


def _get_recent_tasks(limit: int = 15) -> list:
    """Get the most recently updated tasks."""
    db = SessionLocal()
    try:
        tasks = (
            db.query(Task)
            .order_by(Task.updated_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": str(t.id),
                "name": t.name,
                "task_type": t.task_type,
                "status": t.status,
                "priority": t.priority,
                "progress": t.progress,
                "progress_message": t.progress_message,
                "output_file_path": t.output_file_path,
                "retry_count": t.retry_count,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "started_at": t.started_at.isoformat() if t.started_at else None,
                "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                "worker_id": t.worker_id,
            }
            for t in tasks
        ]
    finally:
        db.close()


def _get_worker_info() -> dict:
    """Get active worker information from Celery."""
    try:
        inspect = celery_app.control.inspect(timeout=1.5)
        active = inspect.active() or {}
        stats = inspect.stats() or {}
        return {
            "workers": list(active.keys()),
            "worker_count": len(active),
            "active_tasks": sum(len(tasks) for tasks in active.values()),
            "stats": {
                worker: {
                    "total_tasks": sum((info.get("total") or {}).values()),
                    "pool": info.get("pool", {}).get("implementation", "unknown"),
                    "concurrency": info.get("pool", {}).get(
                        "max-concurrency", "unknown"
                    ),
                }
                for worker, info in stats.items()
            },
        }
    except Exception as e:
        logger.warning("Failed to get worker info: %s", e)
        return {"workers": [], "worker_count": 0, "active_tasks": 0, "stats": {}}


async def monitor_loop(websocket: WebSocket):
    """
    Continuously send monitoring data to the connected WebSocket client.
    Sends updates every 2 seconds with current system state.
    """
    while True:
        try:
            data = {
                "type": "monitoring_update",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "queues": _get_queue_lengths(),
                "task_counts": _get_task_counts(),
                "recent_tasks": _get_recent_tasks(),
                "workers": _get_worker_info(),
            }
            await websocket.send_text(json.dumps(data, cls=UUIDEncoder))
            await asyncio.sleep(2)
        except WebSocketDisconnect:
            break
        except Exception as e:
            logger.error("Monitor loop error: %s", e)
            await asyncio.sleep(5)


@router.websocket("/ws/monitor")
async def websocket_monitor(websocket: WebSocket):
    """
    WebSocket endpoint for real-time task monitoring.
    Updates are sent every 2 seconds.
    """
    await manager.connect(websocket)
    monitor_task = asyncio.create_task(monitor_loop(websocket))
    try:
        while True:
            try:
                message = await websocket.receive_text()
                data = json.loads(message)

                if data.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif data.get("type") == "get_task":
                    task_id = data.get("task_id")
                    if task_id:
                        db = SessionLocal()
                        try:
                            task = db.query(Task).filter(Task.id == task_id).first()
                            if task:
                                await websocket.send_text(
                                    json.dumps(
                                        {
                                            "type": "task_detail",
                                            "task": {
                                                "id": str(task.id),
                                                "name": task.name,
                                                "task_type": task.task_type,
                                                "status": task.status,
                                                "progress": task.progress,
                                                "progress_message": task.progress_message,
                                                "payload": task.payload,
                                                "result": task.result,
                                                "error_message": task.error_message,
                                                "output_file_path": task.output_file_path,
                                                "retry_count": task.retry_count,
                                                "worker_id": task.worker_id,
                                            },
                                        },
                                        cls=UUIDEncoder,
                                    )
                                )
                        finally:
                            db.close()
            except WebSocketDisconnect:
                break
            except json.JSONDecodeError:
                await websocket.send_json(
                    {"type": "error", "message": "Invalid JSON"}
                )
    finally:
        monitor_task.cancel()
        manager.disconnect(websocket)
