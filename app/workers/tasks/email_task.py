import random
import smtplib
import time
from datetime import datetime, timezone
from email.message import EmailMessage

from app.config import get_settings
from app.database import SessionLocal
from app.workers.celery_app import celery_app
from app.workers.tasks.base import (
    add_task_log,
    mark_completed,
    mark_failure_or_retry,
    mark_progress,
    mark_running,
)


def _send_via_smtp(to: str, subject: str, body: str) -> None:
    """Send an email via SMTP when SMTP_HOST is configured."""
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


@celery_app.task(
    bind=True,
    name="tasks.send_email",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def send_email(self, task_id: str, payload: dict):
    """
    Email sending task (supports real SMTP if configured, otherwise simulated).

    Payload:
        to (str): Recipient email address
        subject (str): Email subject line
        body (str): Email body content
        simulate_failure (bool): Force an error to test retry behavior
        allow_random_failure (bool): Optional 10% simulated failure (default True for demo)
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname
    settings = get_settings()

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message=f"Preparing email to {payload.get('to', 'user@example.com')}",
    )

    try:
        to = payload.get("to", "user@example.com")
        subject = payload.get("subject", "No Subject")
        body = payload.get("body", "")
        simulate_failure = bool(payload.get("simulate_failure", False))
        allow_random_failure = bool(payload.get("allow_random_failure", True))

        processing_time = random.uniform(0.8, 2.0)
        time.sleep(processing_time)

        if simulate_failure or (allow_random_failure and random.random() < 0.1):
            raise RuntimeError(f"SMTP connection failed while sending to {to}")

        delivery_mode = "smtp" if settings.smtp_host else "simulated"
        if settings.smtp_host:
            _send_via_smtp(to, subject, body)

        result = {
            "status": "sent",
            "to": to,
            "subject": subject,
            "delivery_mode": delivery_mode,
            "processing_time_seconds": round(processing_time, 2),
            "message_id": f"msg-{random.randint(100000, 999999)}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=result,
            message=f"Email delivered to {to} ({delivery_mode})",
        )
        return result

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise


@celery_app.task(
    bind=True,
    name="tasks.process_bulk_email",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def process_bulk_email(self, task_id: str, payload: dict):
    """
    Bulk email campaign processor with batching and PostgreSQL progress updates.

    Payload:
        recipients (list[str]): Explicit list of recipient email addresses
        recipient_count (int): Generate N synthetic recipients if list omitted
        subject (str): Campaign subject line
        body (str): Campaign message template
        batch_size (int): Recipients per batch (default 50)
        simulate_failure (bool): Force failure to demonstrate retries
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message="Initializing bulk email campaign",
    )

    try:
        if payload.get("simulate_failure"):
            raise RuntimeError("Bulk email provider rate limit exceeded")

        recipients = payload.get("recipients") or []
        if not recipients:
            count = max(1, min(int(payload.get("recipient_count", 100)), 50000))
            recipients = [f"customer{i}@example.com" for i in range(1, count + 1)]

        subject = payload.get("subject", "Campaign Update")
        batch_size = max(1, min(int(payload.get("batch_size", 50)), 1000))
        total = len(recipients)
        total_batches = (total + batch_size - 1) // batch_size

        sent_count = 0
        failed_recipients: list[str] = []
        start_ts = time.perf_counter()

        for batch_idx in range(total_batches):
            start_i = batch_idx * batch_size
            batch = recipients[start_i : start_i + batch_size]

            # Simulated batch dispatch latency
            time.sleep(0.15)

            for recipient in batch:
                if "@" not in str(recipient):
                    failed_recipients.append(str(recipient))
                else:
                    sent_count += 1

            pct = int(((batch_idx + 1) / total_batches) * 90) + 5
            self.update_state(
                state="PROGRESS",
                meta={
                    "batch": batch_idx + 1,
                    "total_batches": total_batches,
                    "sent_count": sent_count,
                    "percent": pct,
                },
            )
            # Log every batch or every ~20% for large campaigns
            should_log = total_batches <= 10 or (batch_idx + 1) % max(1, total_batches // 5) == 0
            mark_progress(
                SessionLocal,
                celery_task_id,
                task_id,
                progress=pct,
                message=f"Dispatched batch {batch_idx + 1}/{total_batches} ({sent_count}/{total} sent)",
                log_entry=should_log,
                details={"batch": batch_idx + 1, "sent_count": sent_count},
            )

        elapsed = round(time.perf_counter() - start_ts, 2)
        result = {
            "status": "completed",
            "subject": subject,
            "total_recipients": total,
            "sent_count": sent_count,
            "failed_count": len(failed_recipients),
            "failed_samples": failed_recipients[:10],
            "batches_processed": total_batches,
            "processing_time_seconds": elapsed,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if failed_recipients:
            add_task_log(
                SessionLocal,
                task_id,
                "WARNING",
                f"{len(failed_recipients)} invalid email addresses skipped",
                {"samples": failed_recipients[:5]},
            )

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=result,
            message=f"Bulk campaign complete: {sent_count}/{total} emails sent",
        )
        return result

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise
