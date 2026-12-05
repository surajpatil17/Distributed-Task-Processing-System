"""
API endpoint tests covering tasks, logs, file uploads/downloads, auth, schedules, and health.
"""

import uuid
from unittest.mock import MagicMock, patch


# ── Root & Health ───────────────────────────────────────────────────


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "name" in data
    assert "version" in data
    assert data["docs"] == "/docs"


def test_health_endpoint(client):
    """Health check should report individual service statuses."""
    mock_redis = MagicMock()
    mock_redis.ping.return_value = True

    mock_inspector = MagicMock()
    mock_inspector.ping.return_value = {"worker@host": {"ok": "pong"}}

    with patch("app.api.routes.health.redis.Redis.from_url", return_value=mock_redis), patch(
        "app.api.routes.health.celery_app"
    ) as mock_celery:
        mock_celery.control.inspect.return_value = mock_inspector
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "services" in data


# ── Auth ────────────────────────────────────────────────────────────


def test_register_login_and_me(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "operator1",
            "email": "operator1@example.com",
            "password": "secretpassword",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    assert reg.json()["user"]["username"] == "operator1"

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "operator1@example.com"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "operator1", "password": "secretpassword"},
    )
    assert login.status_code == 200
    assert "access_token" in login.json()


def test_auth_me_requires_token(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


# ── Task CRUD & Logs ────────────────────────────────────────────────


def test_create_email_task(client, email_task_data):
    response = client.post("/api/v1/tasks/", json=email_task_data)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Send welcome email"
    assert data["task_type"] == "email"
    assert data["status"] == "queued"
    assert data["priority"] == 7
    assert data["payload"]["to"] == "user@example.com"
    uuid.UUID(data["id"])

    # Initial creation log should exist in PostgreSQL
    logs_resp = client.get(f"/api/v1/tasks/{data['id']}/logs")
    assert logs_resp.status_code == 200
    logs = logs_resp.json()
    assert len(logs) == 1
    assert logs[0]["level"] == "INFO"


def test_create_bulk_email_and_data_tasks(client):
    bulk_resp = client.post(
        "/api/v1/tasks/",
        json={
            "name": "Newsletter blast",
            "task_type": "bulk_email",
            "payload": {"recipient_count": 200, "subject": "Hello"},
        },
    )
    assert bulk_resp.status_code == 201
    assert bulk_resp.json()["task_type"] == "bulk_email"

    import_resp = client.post(
        "/api/v1/tasks/",
        json={
            "name": "Import 10k customers",
            "task_type": "data_import",
            "payload": {"record_count": 10000},
        },
    )
    assert import_resp.status_code == 201
    assert import_resp.json()["task_type"] == "data_import"

    export_resp = client.post(
        "/api/v1/tasks/",
        json={
            "name": "Export tasks CSV",
            "task_type": "data_export",
            "payload": {"format": "csv"},
        },
    )
    assert export_resp.status_code == 201
    assert export_resp.json()["task_type"] == "data_export"


def test_upload_csv_for_data_import(client):
    csv_bytes = b"id,email,name,plan\n1,alice@example.com,Alice,pro\n2,bob@example.com,Bob,free\n"
    resp = client.post(
        "/api/v1/tasks/upload",
        files={"file": ("customers.csv", csv_bytes, "text/csv")},
        data={"name": "Upload customer CSV", "priority": "8"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["task_type"] == "data_import"
    assert data["priority"] == 8
    assert data["payload"]["original_filename"] == "customers.csv"


def test_create_image_task(client, image_task_data):
    response = client.post("/api/v1/tasks/", json=image_task_data)
    assert response.status_code == 201
    data = response.json()
    assert data["task_type"] == "image_processing"
    assert data["payload"]["operations"] == ["resize", "compress"]


def test_create_report_task(client, report_task_data):
    response = client.post("/api/v1/tasks/", json=report_task_data)
    assert response.status_code == 201
    data = response.json()
    assert data["task_type"] == "report_generation"
    assert data["payload"]["report_type"] == "sales"


def test_create_task_invalid_type(client):
    response = client.post(
        "/api/v1/tasks/",
        json={
            "name": "Bad task",
            "task_type": "nonexistent",
            "payload": {},
        },
    )
    assert response.status_code == 422


def test_list_tasks(client, email_task_data, image_task_data):
    client.post("/api/v1/tasks/", json=email_task_data)
    client.post("/api/v1/tasks/", json=image_task_data)

    response = client.get("/api/v1/tasks/")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert len(data["tasks"]) == 2
    assert data["page"] == 1
    assert data["page_size"] == 20


def test_list_tasks_with_status_filter(client, email_task_data, image_task_data):
    client.post("/api/v1/tasks/", json=email_task_data)
    client.post("/api/v1/tasks/", json=image_task_data)

    response = client.get("/api/v1/tasks/", params={"status": "queued"})
    assert response.status_code == 200
    assert response.json()["total"] == 2

    response = client.get("/api/v1/tasks/", params={"status": "completed"})
    assert response.status_code == 200
    assert response.json()["total"] == 0


def test_list_tasks_with_type_filter(client, email_task_data, image_task_data):
    client.post("/api/v1/tasks/", json=email_task_data)
    client.post("/api/v1/tasks/", json=image_task_data)

    response = client.get("/api/v1/tasks/", params={"task_type": "email"})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["tasks"][0]["task_type"] == "email"


def test_get_task(client, email_task_data):
    create_resp = client.post("/api/v1/tasks/", json=email_task_data)
    task_id = create_resp.json()["id"]

    response = client.get(f"/api/v1/tasks/{task_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == task_id
    assert data["name"] == "Send welcome email"


def test_get_nonexistent_task(client):
    fake_id = str(uuid.uuid4())
    response = client.get(f"/api/v1/tasks/{fake_id}")
    assert response.status_code == 404


def test_get_task_stats(client, email_task_data, image_task_data, report_task_data):
    client.post("/api/v1/tasks/", json=email_task_data)
    client.post("/api/v1/tasks/", json=image_task_data)
    client.post("/api/v1/tasks/", json=report_task_data)

    response = client.get("/api/v1/tasks/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 3
    assert data["by_status"].get("queued") == 3
    assert data["by_type"].get("email") == 1
    assert data["by_type"].get("image_processing") == 1
    assert data["by_type"].get("report_generation") == 1


# ── Cancel & Retry ──────────────────────────────────────────────────


def test_cancel_task(client, email_task_data):
    create_resp = client.post("/api/v1/tasks/", json=email_task_data)
    task_id = create_resp.json()["id"]

    response = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "failed"
    assert data["error_message"] == "Cancelled by user"


def test_retry_task(client, email_task_data):
    create_resp = client.post("/api/v1/tasks/", json=email_task_data)
    task_id = create_resp.json()["id"]
    client.post(f"/api/v1/tasks/{task_id}/cancel")

    response = client.post(f"/api/v1/tasks/{task_id}/retry")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "queued"
    assert data["error_message"] is None
    assert data["retry_count"] == 0


def test_retry_queued_task_returns_conflict(client, email_task_data):
    create_resp = client.post("/api/v1/tasks/", json=email_task_data)
    task_id = create_resp.json()["id"]

    response = client.post(f"/api/v1/tasks/{task_id}/retry")
    assert response.status_code == 409


def test_cancel_nonexistent_task(client):
    fake_id = str(uuid.uuid4())
    response = client.post(f"/api/v1/tasks/{fake_id}/cancel")
    assert response.status_code == 404


def test_retry_nonexistent_task(client):
    fake_id = str(uuid.uuid4())
    response = client.post(f"/api/v1/tasks/{fake_id}/retry")
    assert response.status_code == 404


# ── Recurring Schedules ─────────────────────────────────────────────


def test_schedule_crud_and_trigger(client):
    create_resp = client.post(
        "/api/v1/schedules/",
        json={
            "name": "Nightly PDF Report",
            "task_type": "report_generation",
            "interval_seconds": 3600,
            "payload": {"report_type": "sales"},
        },
    )
    assert create_resp.status_code == 201
    job_id = create_resp.json()["id"]

    list_resp = client.get("/api/v1/schedules/")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    trig_resp = client.post(f"/api/v1/schedules/{job_id}/trigger")
    assert trig_resp.status_code == 201
    assert trig_resp.json()["name"] == "[Scheduled] Nightly PDF Report"

    pause_resp = client.patch(
        f"/api/v1/schedules/{job_id}",
        json={"is_active": False},
    )
    assert pause_resp.status_code == 200
    assert pause_resp.json()["is_active"] is False

    del_resp = client.delete(f"/api/v1/schedules/{job_id}")
    assert del_resp.status_code == 204
