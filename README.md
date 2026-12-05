# Distributed Task Processing System

A production-grade background job processing system built with **Python**, **FastAPI**, **Celery**, **Redis**, **PostgreSQL**, and **React**. Supports bulk email campaigns, real PDF report generation, Pillow image processing, bulk CSV/JSON data import & export, recurring scheduled jobs, JWT authentication, exponential-backoff retries, and real-time monitoring via WebSocket and REST APIs — all orchestrated with Docker Compose.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Client / React Monitoring Dashboard                  │
│                (React :3000 · REST API · WebSocket · Flower)            │
└──────────────────┬──────────────────────────────────┬───────────────────┘
                   │ HTTP / WS                        │ HTTP :5555
                   ▼                                  ▼
┌──────────────────────────────┐           ┌──────────────────┐
│        FastAPI Server        │           │   Flower Monitor │
│  (Auth · Upload · REST · WS) │           │   (Celery UI)    │
│            :8000             │           └────────┬─────────┘
└──────────────┬───────────────┘                    │
               │                                    │
               ▼                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        Redis (Message Broker)                           │
│                              :6379                                      │
│  ┌────────────┐ ┌────────────┐ ┌─────────────┐ ┌───────────┐ ┌───────┐ │
│  │email_queue │ │image_queue │ │report_queue │ │data_queue │ │default│ │
│  └─────┬──────┘ └─────┬──────┘ └──────┬──────┘ └─────┬─────┘ └───┬───┘ │
└────────┼──────────────┼───────────────┼──────────────┼───────────┼─────┘
         ▼              ▼               ▼              ▼           ▼
   ┌──────────┐   ┌──────────┐    ┌──────────┐   ┌──────────┐ ┌────────┐
   │  Email   │   │  Image   │    │  Report  │   │   Data   │ │Default │
   │  Worker  │   │  Worker  │    │  Worker  │   │  Worker  │ │+ Beat  │
   └────┬─────┘   └────┬─────┘    └────┬─────┘   └────┬─────┘ └───┬────┘
        │              │               │              │           │
        └──────────────┴───────────────┴──────────────┴───────────┘
                                       │
                                       ▼
                        ┌─────────────────────────────┐
                        │         PostgreSQL          │
                        │ (Users · Tasks · Logs ·     │
                        │  Results · Scheduled Jobs)  │
                        │            :5432            │
                        └─────────────────────────────┘
```

---

## Supported Features

- **Background Job Processing** — Submit tasks via REST API or React dashboard; processed asynchronously by specialized Celery workers
- **Bulk Email & Single Email** — Batch processing (`bulk_email`) with progress tracking and optional real SMTP delivery (`email`)
- **PDF Report Generation** — Generates downloadable multi-section PDF reports with ReportLab (`report_generation`)
- **Image Processing** — Real Pillow operations (`resize`, `thumbnail`, `grayscale`, `filter`, `blur`, `rotate`, `compress`) with downloadable outputs (`image_processing`)
- **Data Import & Export** — Chunked validation of uploaded CSV/JSON files or large synthetic customer datasets (`data_import`), plus CSV/JSON export (`data_export`)
- **Scheduled Jobs** — One-off delayed execution (`scheduled_at`) and recurring interval jobs managed in PostgreSQL + Celery Beat
- **Retry & Failure Handling** — Exponential backoff with jitter (`max_retries=3`, `max_backoff=600s`) and manual retry endpoint
- **PostgreSQL Execution Logs & Results** — Authoritative storage of users, task states, progress %, results, and chronological `task_logs`
- **Real-Time Monitoring** — WebSocket `/ws/monitor`, worker health inspection `/api/v1/workers/`, queue depths, React dashboard, and Flower UI
- **JWT Authentication** — Register/Login endpoints (`/api/v1/auth/*`); optional by default (`REQUIRE_AUTH=false`) or strictly enforced (`REQUIRE_AUTH=true`)

---

## Quick Start (Docker Compose)

### 1. Configure environment

```bash
cp .env.example .env
```

### 2. Start all services

```bash
docker compose up --build
```

This starts PostgreSQL, Redis, FastAPI (`:8000`), 5 Celery workers (`default`, `email`, `image`, `report`, `data`), Celery Beat, Flower (`:5555`), and the React Dashboard (`:3000`).

### 3. Access the services

| Service         | URL                                 |
|-----------------|-------------------------------------|
| React Dashboard | http://localhost:3000               |
| API Docs        | http://localhost:8000/docs          |
| ReDoc           | http://localhost:8000/redoc         |
| Flower Monitor  | http://localhost:5555               |
| Health Check    | http://localhost:8000/api/v1/health |
| WebSocket       | ws://localhost:8000/ws/monitor      |

---

## API Reference

### Auth

| Method | Endpoint                | Description                        |
|--------|-------------------------|------------------------------------|
| POST   | `/api/v1/auth/register` | Register a new user & get JWT      |
| POST   | `/api/v1/auth/login`    | Login & get JWT access token       |
| GET    | `/api/v1/auth/me`       | Current authenticated user profile |

### Tasks

| Method | Endpoint                         | Description                              |
|--------|----------------------------------|------------------------------------------|
| POST   | `/api/v1/tasks/`                 | Create and enqueue a background task     |
| POST   | `/api/v1/tasks/upload`           | Upload CSV/JSON/image & enqueue task     |
| GET    | `/api/v1/tasks/`                 | List tasks (paginated & filterable)      |
| GET    | `/api/v1/tasks/stats`            | Task statistics by status & type         |
| GET    | `/api/v1/tasks/{task_id}`        | Get task details & progress              |
| GET    | `/api/v1/tasks/{task_id}/logs`   | Get PostgreSQL task execution logs       |
| GET    | `/api/v1/tasks/{task_id}/download` | Download generated PDF/image/CSV/JSON  |
| POST   | `/api/v1/tasks/{task_id}/cancel` | Cancel a queued/running task             |
| POST   | `/api/v1/tasks/{task_id}/retry`  | Retry a failed/completed task            |

### Scheduled Jobs

| Method | Endpoint                               | Description                        |
|--------|----------------------------------------|------------------------------------|
| POST   | `/api/v1/schedules/`                   | Create a recurring scheduled job   |
| GET    | `/api/v1/schedules/`                   | List recurring scheduled jobs      |
| PATCH  | `/api/v1/schedules/{job_id}`           | Update or pause/resume a schedule  |
| POST   | `/api/v1/schedules/{job_id}/trigger`   | Trigger a scheduled job immediately |
| DELETE | `/api/v1/schedules/{job_id}`           | Delete a scheduled job             |

### Workers & Health

| Method | Endpoint                 | Description                              |
|--------|--------------------------|------------------------------------------|
| GET    | `/api/v1/workers/`       | Active worker statistics & concurrency   |
| GET    | `/api/v1/workers/queues` | Redis queue depths                       |
| GET    | `/api/v1/health`         | Service health check (API, DB, Redis, Celery) |

---

## Testing

```bash
pip install -r requirements.txt
pytest tests/ -v
```
