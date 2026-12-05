"""
Unit tests for Celery task functions.

These tests call the task functions directly (not via Celery broker)
with the database session and sleep mocked out, verifying real PDF,
Pillow image, bulk email, and CSV/JSON import/export processing.
"""

import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.core.storage import resolve_storage_path


def _make_mock_self(task_name="tasks.send_email"):
    """Create a mock Celery task self object."""
    mock_self = MagicMock()
    mock_self.request.id = str(uuid.uuid4())
    mock_self.request.hostname = "worker-test@host"
    mock_self.request.retries = 0
    mock_self.max_retries = 3
    mock_self.name = task_name
    mock_self.update_state = MagicMock()
    mock_self.retry = MagicMock(side_effect=Exception("MaxRetriesExceeded"))
    return mock_self


def _make_mock_session():
    """Create a mock DB session for task updates."""
    mock_session = MagicMock()
    mock_task = MagicMock()
    mock_task.retry_count = 0
    mock_session.query.return_value.filter.return_value.first.return_value = mock_task
    mock_session.query.return_value.order_by.return_value.limit.return_value.all.return_value = []
    return mock_session


class TestEmailTask:
    """Tests for single and bulk email tasks."""

    @patch("app.workers.tasks.email_task.SessionLocal")
    @patch("app.workers.tasks.email_task.time.sleep")
    @patch("app.workers.tasks.email_task.random.random", return_value=0.5)
    def test_email_task_success(self, mock_random, mock_sleep, mock_session_cls):
        from app.workers.tasks.email_task import send_email

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.send_email")

        task_id = str(uuid.uuid4())
        payload = {
            "to": "test@example.com",
            "subject": "Test",
            "body": "Hello",
        }

        result = send_email.__wrapped__.__func__(mock_self, task_id, payload)

        assert result["status"] == "sent"
        assert result["to"] == "test@example.com"
        assert "message_id" in result
        mock_sleep.assert_called_once()

    @patch("app.workers.tasks.email_task.SessionLocal")
    @patch("app.workers.tasks.email_task.time.sleep")
    @patch("app.workers.tasks.email_task.random.random", return_value=0.05)
    def test_email_task_failure_triggers_retry(self, mock_random, mock_sleep, mock_session_cls):
        from app.workers.tasks.email_task import send_email

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.send_email")

        task_id = str(uuid.uuid4())
        payload = {"to": "test@example.com", "subject": "Test", "body": "Hi"}

        try:
            send_email.__wrapped__.__func__(mock_self, task_id, payload)
            assert False, "Expected RuntimeError to be raised"
        except RuntimeError:
            pass

    @patch("app.workers.tasks.email_task.SessionLocal")
    @patch("app.workers.tasks.email_task.time.sleep")
    def test_bulk_email_task_success(self, mock_sleep, mock_session_cls):
        from app.workers.tasks.email_task import process_bulk_email

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.process_bulk_email")

        task_id = str(uuid.uuid4())
        payload = {
            "recipients": ["a@example.com", "b@example.com", "bad-email"],
            "batch_size": 2,
            "subject": "Bulk Test",
        }

        result = process_bulk_email.__wrapped__.__func__(mock_self, task_id, payload)
        assert result["total_recipients"] == 3
        assert result["sent_count"] == 2
        assert result["failed_count"] == 1
        assert result["batches_processed"] == 2


class TestImageTask:
    """Tests for the Pillow-backed image processing task."""

    @patch("app.workers.tasks.image_task.SessionLocal")
    @patch("app.workers.tasks.image_task.time.sleep")
    def test_image_task_success(self, mock_sleep, mock_session_cls):
        from app.workers.tasks.image_task import process_image

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.process_image")

        task_id = str(uuid.uuid4())
        payload = {
            "image_url": "https://example.com/photo.jpg",
            "operations": ["resize", "grayscale", "compress"],
            "width": 640,
            "height": 360,
        }

        result = process_image.__wrapped__.__func__(mock_self, task_id, payload)

        assert result["status"] == "processed"
        assert result["output_dimensions"] == "640x360"
        assert result["output_format"] == "jpeg"
        out_path: Path = resolve_storage_path(result["output_file"])
        assert out_path.exists()
        assert out_path.stat().st_size > 0


class TestReportTask:
    """Tests for the ReportLab PDF generation task."""

    @patch("app.workers.tasks.report_task.SessionLocal")
    @patch("app.workers.tasks.report_task.time.sleep")
    def test_report_task_success(self, mock_sleep, mock_session_cls):
        from app.workers.tasks.report_task import generate_report

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.generate_report")

        task_id = str(uuid.uuid4())
        payload = {
            "report_type": "sales",
            "date_range": {"start": "2026-01-01", "end": "2026-01-31"},
            "filters": {"region": "EMEA"},
        }

        result = generate_report.__wrapped__.__func__(mock_self, task_id, payload)

        assert result["status"] == "generated"
        assert result["file_format"] == "pdf"
        out_path: Path = resolve_storage_path(result["output_file"])
        assert out_path.exists()
        assert out_path.read_bytes().startswith(b"%PDF")
        mock_self.update_state.assert_called()


class TestDataTasks:
    """Tests for bulk data import and export tasks."""

    @patch("app.workers.tasks.data_task.SessionLocal")
    def test_data_import_synthetic_scale(self, mock_session_cls):
        from app.workers.tasks.data_task import import_data

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.import_data")

        task_id = str(uuid.uuid4())
        result = import_data.__wrapped__.__func__(
            mock_self,
            task_id,
            {"record_count": 1000, "chunk_size": 250},
        )

        assert result["status"] == "imported"
        assert result["total_records"] == 1000
        assert result["valid_records"] > 950
        assert result["invalid_records"] > 0
        assert resolve_storage_path(result["output_file"]).exists()

    @patch("app.workers.tasks.data_task.SessionLocal")
    def test_data_export_csv(self, mock_session_cls):
        from app.workers.tasks.data_task import export_data

        mock_session_cls.return_value = _make_mock_session()
        mock_self = _make_mock_self("tasks.export_data")

        task_id = str(uuid.uuid4())
        result = export_data.__wrapped__.__func__(mock_self, task_id, {"format": "csv", "limit": 10})

        assert result["status"] == "exported"
        assert result["format"] == "csv"
        out_path = resolve_storage_path(result["output_file"])
        assert out_path.exists()
        assert "id,name,task_type,status" in out_path.read_text(encoding="utf-8")
