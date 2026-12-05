import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.storage import get_storage_subdir, resolve_storage_path
from app.database import SessionLocal
from app.models.task import Task
from app.workers.celery_app import celery_app
from app.workers.tasks.base import (
    add_task_log,
    mark_completed,
    mark_failure_or_retry,
    mark_progress,
    mark_running,
)


def _iter_import_records(payload: dict):
    """Yield records from an uploaded CSV/JSON file, inline records, or generated sample."""
    file_path = payload.get("file_path")
    if file_path:
        resolved = resolve_storage_path(file_path)
        if not resolved.exists():
            raise FileNotFoundError(f"Uploaded file not found: {file_path}")
        suffix = resolved.suffix.lower()
        if suffix == ".csv":
            with open(resolved, "r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    yield row
            return
        if suffix == ".json":
            with open(resolved, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for row in data:
                        yield row
                    return

    inline_records = payload.get("records")
    if isinstance(inline_records, list) and inline_records:
        for row in inline_records:
            yield row
        return

    # Synthetic large-scale customer dataset (demonstrates 10,000 - 100,000+ record processing)
    count = max(1, min(int(payload.get("record_count", 10000)), 250000))
    for i in range(1, count + 1):
        # Introduce occasional invalid/duplicate records to demonstrate real validation
        if i % 197 == 0:
            yield {"id": i, "email": "invalid-email", "name": f"Customer {i}", "plan": "free"}
        elif i % 251 == 0:
            yield {"id": i, "email": "customer1@example.com", "name": "Duplicate", "plan": "pro"}
        else:
            yield {
                "id": i,
                "email": f"customer{i}@example.com",
                "name": f"Customer {i}",
                "plan": "pro" if i % 3 == 0 else "starter",
            }


@celery_app.task(
    bind=True,
    name="tasks.import_data",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def import_data(self, task_id: str, payload: dict):
    """
    Chunked bulk data import & validation task (CSV, JSON, or synthetic customer records).

    Payload:
        file_path (str): Optional path inside storage/uploads
        records (list[dict]): Optional inline records
        record_count (int): Number of synthetic customer records to process (default 10000)
        chunk_size (int): Processing chunk size (default 2000)
        simulate_failure (bool): Force failure to test retries
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message="Starting chunked data import & validation",
    )

    try:
        if payload.get("simulate_failure"):
            raise RuntimeError("Simulated data import schema validation crash")

        chunk_size = max(100, min(int(payload.get("chunk_size", 2000)), 25000))
        estimated_total = int(payload.get("record_count", 10000))
        if isinstance(payload.get("records"), list):
            estimated_total = max(1, len(payload["records"]))

        seen_emails: set[str] = set()
        total_records = 0
        valid_records = 0
        invalid_records = 0
        duplicates_skipped = 0
        error_samples: list[dict] = []
        plan_breakdown: dict[str, int] = {}

        start_ts = time.perf_counter()
        chunks_processed = 0

        for idx, row in enumerate(_iter_import_records(payload), start=1):
            total_records += 1
            email = str(row.get("email", "")).strip().lower()
            if not email or "@" not in email or "." not in email.split("@")[-1]:
                invalid_records += 1
                if len(error_samples) < 10:
                    error_samples.append({"row": idx, "reason": "invalid_email", "value": email})
            elif email in seen_emails:
                duplicates_skipped += 1
            else:
                seen_emails.add(email)
                valid_records += 1
                plan = str(row.get("plan", "standard"))
                plan_breakdown[plan] = plan_breakdown.get(plan, 0) + 1

            if idx % chunk_size == 0:
                chunks_processed += 1
                pct = min(92, int((idx / max(estimated_total, idx)) * 85) + 8)
                self.update_state(
                    state="PROGRESS",
                    meta={"processed": total_records, "valid": valid_records, "percent": pct},
                )
                mark_progress(
                    SessionLocal,
                    celery_task_id,
                    task_id,
                    progress=pct,
                    message=f"Processed {total_records:,} records ({valid_records:,} valid)",
                    log_entry=(chunks_processed % 5 == 1),
                    details={"chunk": chunks_processed, "total_so_far": total_records},
                )

        exports_dir = get_storage_subdir("exports")
        summary_path: Path = exports_dir / f"{task_id}_import_summary.json"
        elapsed = round(time.perf_counter() - start_ts, 3)

        summary = {
            "status": "imported",
            "total_records": total_records,
            "valid_records": valid_records,
            "invalid_records": invalid_records,
            "duplicates_skipped": duplicates_skipped,
            "plan_breakdown": plan_breakdown,
            "error_samples": error_samples,
            "processing_time_seconds": elapsed,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        rel_path = f"exports/{summary_path.name}"
        summary["output_file"] = rel_path

        if invalid_records > 0 or duplicates_skipped > 0:
            add_task_log(
                SessionLocal,
                task_id,
                "WARNING",
                f"Validation flagged {invalid_records} invalid and {duplicates_skipped} duplicate records",
            )

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=summary,
            output_file_path=rel_path,
            message=f"Imported {valid_records:,}/{total_records:,} valid records in {elapsed}s",
        )
        return summary

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise


@celery_app.task(
    bind=True,
    name="tasks.export_data",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def export_data(self, task_id: str, payload: dict):
    """
    Export task records from PostgreSQL into a downloadable CSV or JSON file.

    Payload:
        format (str): "csv" (default) or "json"
        status_filter (str): Optional task status filter
        limit (int): Maximum rows to export (default 1000)
        simulate_failure (bool): Force failure to test retries
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message="Querying PostgreSQL for data export",
    )

    try:
        if payload.get("simulate_failure"):
            raise RuntimeError("Simulated export storage write error")

        export_format = str(payload.get("format", "csv")).lower()
        if export_format not in ("csv", "json"):
            export_format = "csv"
        status_filter = payload.get("status_filter")
        limit = max(1, min(int(payload.get("limit", 1000)), 50000))

        start_ts = time.perf_counter()
        db = SessionLocal()
        try:
            query = db.query(Task)
            if status_filter:
                query = query.filter(Task.status == status_filter)
            rows = query.order_by(Task.created_at.desc()).limit(limit).all()
            records = [
                {
                    "id": str(t.id),
                    "name": t.name,
                    "task_type": t.task_type,
                    "status": t.status,
                    "priority": t.priority,
                    "progress": t.progress,
                    "retry_count": t.retry_count,
                    "worker_id": t.worker_id or "",
                    "created_at": t.created_at.isoformat() if t.created_at else "",
                    "completed_at": t.completed_at.isoformat() if t.completed_at else "",
                }
                for t in rows
            ]
        finally:
            db.close()

        mark_progress(
            SessionLocal,
            celery_task_id,
            task_id,
            progress=60,
            message=f"Serializing {len(records)} rows to {export_format.upper()}",
        )

        exports_dir = get_storage_subdir("exports")
        out_path: Path = exports_dir / f"{task_id}.{export_format}"

        if export_format == "json":
            out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        else:
            fieldnames = [
                "id",
                "name",
                "task_type",
                "status",
                "priority",
                "progress",
                "retry_count",
                "worker_id",
                "created_at",
                "completed_at",
            ]
            with open(out_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(records)

        file_size_kb = round(out_path.stat().st_size / 1024, 2)
        elapsed = round(time.perf_counter() - start_ts, 3)
        rel_path = f"exports/{out_path.name}"

        result = {
            "status": "exported",
            "format": export_format,
            "rows_exported": len(records),
            "file_size_kb": file_size_kb,
            "output_file": rel_path,
            "processing_time_seconds": elapsed,
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=result,
            output_file_path=rel_path,
            message=f"Exported {len(records)} records to {export_format.upper()} ({file_size_kb} KB)",
        )
        return result

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise
