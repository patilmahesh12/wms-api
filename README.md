# Warehouse Management System (WMS) - API

Django REST Framework backend for the Warehouse Management System.

## Runtime & Requirements

- **Python**: 3.13
- **Framework**: Django 5.2.x, Django REST Framework
- **Supported Databases**: SQLite (local evaluation/development), PostgreSQL (hosted production)

---

## Getting Started

### 1. Environment Setup

Create and activate a Python 3.13 virtual environment:

```bash
# Windows
py -3.13 -m venv .venv
.\.venv\Scripts\activate

# macOS / Linux
python3.13 -m venv .venv
source .venv/bin/activate
```

Install pinned dependencies:

```bash
pip install -r requirements.txt
```

### 2. Configuration (.env)

Copy `.env.example` to `.env` and adjust values as needed:

```bash
cp .env.example .env
```

### 3. Database Migrations

Apply database schema migrations:

```bash
python manage.py migrate --noinput
```

### 4. Seed Demo Data

Seed 25 warehouse locations (A1-E5), shuttle status, sample pallets in storage locations, 7-day deterministic occupancy history, and demo accounts:

```bash
python manage.py seed_demo
```

> **Note**: Demo users are created/updated based on the `EVAL_*` environment variables. If a user's password environment variable is missing, that user is skipped with a clear warning without halting the rest of the seeding process. Seeding is completely idempotent and safe to run multiple times.

### 5. Start Development Server

Run the local server:

```bash
python manage.py runserver 127.0.0.1:8000 --noreload
```

---

## Health Check Endpoint

- **Endpoint**: `GET /health/`
- **Authentication**: None
- **Response**: `200 OK`
  ```json
  {"status": "ok"}
  ```

---

## Environment Variables

| Variable | Description | Default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Secret key for Django cryptographic signing | Fallback key for dev/eval |
| `DJANGO_DEBUG` | Enable/disable debug mode (`True` / `False`) | `True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated list of allowed hostnames | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated list of allowed CORS origins (or `*`) | `http://localhost:3000,http://127.0.0.1:3000,...` |
| `SQLITE_PATH` | File path for local SQLite database | `db.sqlite3` (in project root) |
| `DATABASE_URL` | PostgreSQL connection URL (e.g. `postgres://...`) | *None* (uses `SQLITE_PATH` if unset) |
| `EVAL_ADMIN_USERNAME` | Username for demo admin account | `demo_admin` |
| `EVAL_ADMIN_PASSWORD` | Password for demo admin account | *None* (skipped if unset) |
| `EVAL_AUDITOR_USERNAME` | Username for demo auditor account | `demo_auditor` |
| `EVAL_AUDITOR_PASSWORD` | Password for demo auditor account | *None* (skipped if unset) |
| `EVAL_TECHNICIAN_USERNAME` | Username for demo technician account | `demo_technician` |
| `EVAL_TECHNICIAN_PASSWORD` | Password for demo technician account | *None* (skipped if unset) |
