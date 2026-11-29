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

> **Note**: Demo users are created/updated based on the `EVAL_*` environment variables. If a user's password environment variable is missing, that user is skipped with a clear warning without halting the rest of the seeding process. Seeding is completely idempotent: sample pallets are only created if no pallet with that pallet number exists in any status, preventing resurrection of unloaded pallets.

### 5. Start Development Server

Run the local server:

```bash
python manage.py runserver 127.0.0.1:8000 --noreload
```

### 6. Record End-of-Day Occupancy Snapshot

Stores today's live end-of-day OccupancySnapshot (computed from storage locations occupied by in-stock pallets, A1 excluded):

```bash
python manage.py record_snapshot
```

---

## Authentication & Authorization

All API endpoints except `/health/` and `/api/auth/login/` require token authentication via the `Authorization: Token <token>` header.

### User Roles & Permissions

| Role | Permissions |
| --- | --- |
| **Admin** | Full system access: User administration, auditor dashboard, stock load/unload, warehouse map, shuttle status. |
| **Auditor** | Read-only access: Auditor dashboard, warehouse map, pallet details, shuttle status. |
| **Technician** | Operational access: Pallet load and unload operations, warehouse map, pallet details, shuttle status. |

---

## API Endpoints

### Health Check
- `GET /health/` — Unauthenticated health check returning `{"status": "ok"}`.

### Authentication
- `POST /api/auth/login/` — Request body `{"username": "...", "password": "..."}`. Returns `{"token": "...", "user": {"id": ..., "username": "...", "role": "..."}}`. Throttled to 20/min per IP.
- `POST /api/auth/logout/` — Revokes caller's authentication token.
- `GET /api/auth/me/` — Returns the authenticated user's ID, username, and role.

### Warehouse Operations
- `GET /api/map/` — Returns all 25 locations with occupancy status and pallet summary, along with storage counts `{occupied, free, total_storage}`.
- `GET /api/pallets/` — Lists pallets. Supports `?status=in_stock` (default), `?status=removed`, and `?status=all`.
- `GET /api/pallets/<id>/` — Full pallet details including location, loaded_by, and unloaded_by.
- `POST /api/pallets/load/` — Load pallet into a storage location (Technician or Admin). Body: `{"pallet_number": "...", "barcode": "...", "item_name": "...", "quantity": 100, "destination": "B2"}`.
- `POST /api/locations/<code>/unload/` — Unload pallet from location back to transfer point A1 (Technician or Admin).
- `GET /api/shuttle/` — Returns shuttle identifier, status, and battery percentage.
- `GET /api/dashboard/` — Auditor dashboard (Auditor or Admin) returning current occupancy statistics, 7-day occupancy history (6 historical days + today computed live), in-stock pallet list, total units, oldest pallet age, and 10 most recent stock events.

### User Administration (Admin Only)
- `GET /api/users/` — List all users.
- `POST /api/users/` — Create a new user with `auditor` or `technician` role.
- `PATCH /api/users/<id>/` — Update user's role (`auditor`/`technician`) or `is_active` status. Admins cannot demote or deactivate themselves or the last active admin.
- `POST /api/users/<id>/set-password/` — Set new password and revoke target user's active tokens.
- `DELETE /api/users/<id>/` — Deactivates user (`is_active=False`) and revokes their active tokens.

---

## Error Response Format

All errors across the API follow a single consistent shape:

```json
{
  "error": {
    "code": "error_code",
    "message": "Human readable error description",
    "fields": {}
  }
}
```

Standard HTTP status codes:
- `400`: Validation failure or bad request
- `401`: Missing, invalid, or deactivated credentials
- `403`: Insufficient role permissions
- `404`: Resource not found
- `409`: Business rule conflict (e.g. occupied cell, empty cell on unload, duplicate barcode, self-demotion)
- `500`: Unexpected internal server error (never leaks stack traces)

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
