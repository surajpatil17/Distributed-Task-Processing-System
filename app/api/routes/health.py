# pyrefly: ignore[missing-import]
from fastapi import APIRouter, Depends
# pyrefly: ignore[missing-import]
from sqlalchemy.orm import Session
# pyrefly: ignore[missing-import]
from sqlalchemy import text
# pyrefly: ignore[missing-import]
import redis

from app.database import get_db
from app.config import get_settings
from app.workers.celery_app import celery_app

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get(
    "/health",
    summary="Health check",
    description="Check connectivity to the API, database, Redis, and Celery. "
    "Returns 'healthy' when all services are reachable, 'degraded' otherwise.",
)
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    services = {}

    # API — always up if we got here
    services["api"] = {"status": "healthy"}

    # Database
    try:
        db.execute(text("SELECT 1"))
        services["database"] = {"status": "healthy"}
    except Exception as exc:
        services["database"] = {"status": "unhealthy", "error": str(exc)}

    # Redis
    try:
        r = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
        r.ping()
        services["redis"] = {"status": "healthy"}
    except Exception as exc:
        services["redis"] = {"status": "unhealthy", "error": str(exc)}

    # Celery
    try:
        inspect = celery_app.control.inspect(timeout=2.0)
        ping_result = inspect.ping()
        if ping_result:
            worker_count = len(ping_result)
            services["celery"] = {
                "status": "healthy",
                "workers": worker_count,
            }
        else:
            services["celery"] = {
                "status": "unhealthy",
                "error": "No workers responded to ping",
            }
    except Exception as exc:
        services["celery"] = {"status": "unhealthy", "error": str(exc)}

    overall = (
        "healthy"
        if all(s["status"] == "healthy" for s in services.values())
        else "degraded"
    )

    return {"status": overall, "services": services}
