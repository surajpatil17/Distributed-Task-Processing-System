"""
Test configuration and fixtures.

Uses a local SQLite test database with column type overrides for
PostgreSQL-specific types (UUID, JSON). Mocks Celery interactions
so API tests run without Redis or a message broker.
"""

import json
import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import String, Text, TypeDecorator, create_engine, event
from sqlalchemy.dialects.postgresql import JSON as PG_JSON, UUID as PG_UUID
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.models import ScheduledJob, Task, TaskLog, User  # noqa: F401


class SQLiteUUID(TypeDecorator):
    """Store UUIDs as 36-char strings in SQLite."""

    impl = String(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            return str(value)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            return uuid.UUID(str(value))
        return value


class SQLiteJSON(TypeDecorator):
    """Store JSON as text in SQLite."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            return json.dumps(value)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            return json.loads(value)
        return value


SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///./test.db"

engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _make_celery_mock():
    """Return a mock that behaves like celery_app for send_task / control."""
    mock = MagicMock()

    def _send_task(*args, **kwargs):
        res = MagicMock()
        res.id = str(uuid.uuid4())
        return res

    mock.send_task.side_effect = _send_task
    mock.control.revoke.return_value = None

    inspector = MagicMock()
    inspector.active.return_value = {}
    inspector.registered.return_value = {}
    inspector.reserved.return_value = {}
    inspector.stats.return_value = {}
    inspector.ping.return_value = {}
    mock.control.inspect.return_value = inspector

    return mock


@pytest.fixture(scope="session", autouse=True)
def _patch_column_types(tmp_path_factory):
    """
    Swap PostgreSQL UUID/JSON column types for SQLite-compatible ones across
    all registered ORM models, and isolate storage_dir for tests.
    """
    test_storage = tmp_path_factory.mktemp("test_storage")
    get_settings().storage_dir = str(test_storage)

    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, PG_UUID):
                col.type = SQLiteUUID()
            elif isinstance(col.type, PG_JSON):
                col.type = SQLiteJSON()

            if col.server_default is not None:
                sd_text = (
                    str(col.server_default.arg)
                    if hasattr(col.server_default, "arg")
                    else ""
                )
                if "gen_random_uuid" in sd_text:
                    col.server_default = None
                    if col.default is None:
                        col.default = uuid.uuid4


@pytest.fixture(autouse=True)
def db_session(_patch_column_types):
    """Provide a clean database for each test."""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    """FastAPI TestClient with the DB dependency overridden and Celery mocked."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    celery_mock = _make_celery_mock()

    from app.main import app

    app.dependency_overrides[get_db] = _override_get_db

    def _test_init_db():
        Base.metadata.create_all(bind=engine)

    with patch("app.main.init_db", side_effect=_test_init_db), patch(
        "app.services.task_service.celery_app", celery_mock
    ), patch("app.workers.tasks.scheduler_task.celery_app", celery_mock):
        with TestClient(app) as tc:
            yield tc

    app.dependency_overrides.clear()


@pytest.fixture()
def email_task_data():
    return {
        "name": "Send welcome email",
        "task_type": "email",
        "priority": 7,
        "payload": {
            "to": "user@example.com",
            "subject": "Welcome!",
            "body": "Thank you for signing up.",
        },
    }


@pytest.fixture()
def image_task_data():
    return {
        "name": "Process product photo",
        "task_type": "image_processing",
        "priority": 5,
        "payload": {
            "image_url": "https://example.com/photo.jpg",
            "operations": ["resize", "compress"],
        },
    }


@pytest.fixture()
def report_task_data():
    return {
        "name": "Monthly sales report",
        "task_type": "report_generation",
        "priority": 3,
        "payload": {
            "report_type": "sales",
            "date_range": {"start": "2024-01-01", "end": "2024-01-31"},
            "filters": {"region": "EMEA"},
        },
    }
