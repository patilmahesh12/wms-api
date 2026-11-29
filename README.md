# Warehouse Management System (WMS) - API

Django REST Framework backend for the Warehouse Management System.

## Runtime & Stack

- **Python**: 3.13 (verified on Python 3.13.17)
- **Framework**: Django 5.2.x (LTS), Django REST Framework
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

Copy `.env.example` to `.env` and configure settings:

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

> **Seeding Behavior**:
> - Demo accounts are populated from the `EVAL_*` environment variables. If a user's password environment variable is missing, that user is skipped with a clear warning without halting the rest of the seeding process.
> - Seeding is completely idempotent: sample pallets are only created if no pallet with that pallet number exists in any status (`in_stock` or `removed`), preventing resurrection of unloaded pallets.

### 5. Record End-of-Day Occupancy Snapshot

Computes and records today's end-of-day occupancy snapshot into the database:

```bash
python manage.py record_snapshot
```

### 6. Start Development Server

Run the development server using the standard evaluation command:

```bash
python manage.py runserver 127.0.0.1:8000 --noreload
```

### 7. Run Automated Tests

Execute the comprehensive automated test suite (46 tests):

```bash
python manage.py test
```

---

## API Endpoints

All API endpoints except `/health/` and `/api/auth/login/` require Token Authentication via the `Authorization: Token <token>` header.

| Method | Path | Roles Allowed | Success Code | Description |
| --- | --- | --- | --- | --- |
| `GET` | `/health/` | Unauthenticated | `200 OK` | Service health check returning `{"status": "ok"}` |
| `POST` | `/api/auth/login/` | Unauthenticated | `200 OK` | Authenticates credentials, returns API token and user info |
| `POST` | `/api/auth/logout/` | Authenticated | `200 OK` | Revokes the caller's active authentication token |
| `GET` | `/api/auth/me/` | Authenticated | `200 OK` | Returns current user ID, username, and role |
| `GET` | `/api/map/` | Authenticated | `200 OK` | All 25 floor locations with occupancy, pallet info, and counts |
| `GET` | `/api/pallets/` | Authenticated | `200 OK` | List pallets with status filter (`in_stock`, `removed`, `all`) |
| `GET` | `/api/pallets/<id>/` | Authenticated | `200 OK` | Full pallet details including location, loaded_by, unloaded_by |
| `POST` | `/api/pallets/load/` | Technician, Admin | `201 Created` | Load pallet into a storage location with shuttle transport |
| `POST` | `/api/locations/<code>/unload/` | Technician, Admin | `200 OK` | Unload pallet from storage location back to transfer point A1 |
| `GET` | `/api/shuttle/` | Authenticated | `200 OK` | Shuttle status (identifier, status, battery percentage) |
| `GET` | `/api/dashboard/` | Auditor, Admin | `200 OK` | Auditor dashboard: occupancy statistics, 7-day history, pallet inspection |
| `GET` | `/api/users/` | Admin | `200 OK` | List all users with roles and status |
| `POST` | `/api/users/` | Admin | `201 Created` | Create new user with `auditor` or `technician` role |
| `PATCH` | `/api/users/<id>/` | Admin | `200 OK` | Update user role or `is_active` status |
| `POST` | `/api/users/<id>/set-password/` | Admin | `200 OK` | Update user password and revoke active sessions |
| `DELETE` | `/api/users/<id>/` | Admin | `200 OK` | Deactivate user (`is_active=False`) and revoke active sessions |

---

## Authentication & CSRF

- The API uses Django REST Framework's **TokenAuthentication** (`rest_framework.authtoken`).
- **CSRF**: Because API requests are authenticated statelessly using bearer tokens in the `Authorization: Token <token>` header rather than browser cookies/session cookies, CSRF protection is not needed and does not block API requests.

---

## Error Response Format

All error responses across the API strictly adhere to a single consistent shape:

```json
{
  "error": {
    "code": "error_code_identifier",
    "message": "Human readable error description.",
    "fields": {}
  }
}
```

### HTTP Status Codes:
- `200 OK`: Request succeeded.
- `201 Created`: Resource successfully created.
- `400 Bad Request`: Field validation failure (invalid quantity, bad format, over-long or whitespace strings, load to A1).
- `401 Unauthorized`: Missing, invalid, or revoked token; deactivated account.
- `403 Forbidden`: Authenticated user lacks required role permissions.
- `404 Not Found`: Location, pallet, or user resource not found.
- `409 Conflict`: Business rule collision (e.g. location occupied, duplicate barcode/pallet number, empty cell on unload, admin self-demotion/deactivation, last active admin removal).
- `500 Internal Server Error`: Generic internal server error (never exposes stack traces).

---

## How the 7-Day History is Defined

The warehouse floor consists of a 5×5 grid (25 locations total). Location **A1 is the transfer point** and is strictly excluded from storage capacity. Therefore, the warehouse has **24 total storage locations**.

The 7-day occupancy history returned by `GET /api/dashboard/` represents the 7 calendar days ending today (`T-6` through `T-0`), ordered chronologically from oldest to newest:

1. **Historical Days (`T-6` through `T-1`)**:
   - The endpoint checks for an existing `OccupancySnapshot` row for that calendar date.
   - If a snapshot row exists (e.g. created by `seed_demo` or `record_snapshot`), its stored counts are used.
   - **Backfill**: If no snapshot row exists for a historical date, the system computes that day's end-of-day occupied count from `Pallet` records:
     - A pallet counts as occupied at the end of day `D` if:
       $$\text{loaded\_at} \le \text{end\_of\_day}(D) \quad\text{and}\quad (\text{unloaded\_at is null} \;\lor\; \text{unloaded\_at} > \text{end\_of\_day}(D))$$
       and the pallet is in a storage location (A1 excluded).
     - The computed occupied count and free count ($24 - \text{occupied}$) are automatically stored in `OccupancySnapshot` via `update_or_create` so that the backfill is computed only once.
2. **Current Day (`T-0`)**:
   - Today's value is **always computed live** from currently in-stock pallets in storage locations and is not read from a snapshot.
3. **Capacity Invariant**:
   - Every single day returned in the history array strictly satisfies:
     $$\text{occupied} + \text{free} = 24$$

---

## Local vs Hosted Database Differences

| Aspect | Local Development | Hosted Production |
| --- | --- | --- |
| **Engine** | SQLite 3 | PostgreSQL 15+ |
| **Configuration** | `SQLITE_PATH` (defaults to `db.sqlite3`) | `DATABASE_URL` parsed via `dj-database-url` |
| **Partial Unique Constraints** | Supported natively via SQLite partial indexes | Supported natively via PostgreSQL partial indexes |
| **Row Locking (`select_for_update`)** | Handled via SQLite table-level locks | Handled via PostgreSQL row-level locks |
| **Connection Pooling** | Single file connection | Persistent pool via `conn_max_age=600` |

---

## Environment Variables

| Variable | Description | Default |
| --- | --- | --- |
| `DJANGO_DEBUG` | Enable debug mode (`True` / `False`) | `False` |
| `DJANGO_SECRET_KEY` | Secret key for cryptographic signing (required when `DEBUG=False`) | Fallback key when `DEBUG=True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated list of allowed hostnames | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated list of allowed CORS origins (or `*`) | *(Empty list)* |
| `BEHIND_PROXY` | Set `True` when behind reverse proxy terminating HTTPS (`X-Forwarded-Proto`) | `False` |
| `LOGIN_THROTTLE_RATE` | Rate limit for `/api/auth/login/` attempts per IP | `120/min` |
| `SQLITE_PATH` | File path for local SQLite database | `db.sqlite3` |
| `DATABASE_URL` | PostgreSQL connection URL (e.g. `postgres://...`) | *None* (uses `SQLITE_PATH`) |
| `EVAL_ADMIN_USERNAME` | Username for demo admin account | `demo_admin` |
| `EVAL_ADMIN_PASSWORD` | Password for demo admin account | *None* (skipped if unset) |
| `EVAL_AUDITOR_USERNAME` | Username for demo auditor account | `demo_auditor` |
| `EVAL_AUDITOR_PASSWORD` | Password for demo auditor account | *None* (skipped if unset) |
| `EVAL_TECHNICIAN_USERNAME` | Username for demo technician account | `demo_technician` |
| `EVAL_TECHNICIAN_PASSWORD` | Password for demo technician account | *None* (skipped if unset) |

---

## Design Decisions

1. **Transient Transfer Point (A1)**:
   - A1 serves exclusively as an entry/exit transfer point. Pallets cannot be loaded into A1 for storage (returns `400 Bad Request`). When a pallet is unloaded from a storage location, it is immediately transferred to A1 and marked as `removed` from stock.
2. **Concurrency & Partial Unique Constraints**:
   - To guarantee race-condition safety, `POST /api/pallets/load/` and `POST /api/locations/<code>/unload/` execute inside `transaction.atomic()` using `select_for_update()` to lock the location row.
   - Partial unique constraints (`unique_in_stock_pallet_per_location`, `unique_in_stock_pallet_number`, `unique_in_stock_barcode`) enforce at the database layer that at most one `in_stock` pallet can occupy any location, and that barcodes and pallet numbers are unique among active stock.
   - Any constraint collision is intercepted and mapped to a clean `409 Conflict` error.
3. **Auditability & History Retention**:
   - Unloaded pallets retain their database row with `status='removed'`, retaining `loaded_at`, `loaded_by`, `unloaded_at`, `unloaded_by`, and the historical `location` code.
   - Every load and unload operation atomically writes an immutable `StockEvent` audit entry.
4. **Admin Self-Protection Rules**:
   - An administrator cannot demote their own role or deactivate their own account.
   - The last active administrator in the system cannot be deactivated or demoted by any admin.
5. **Session Invalidation**:
   - Deactivating a user or resetting their password immediately purges their active authentication tokens, terminating any open sessions.
6. **Bounded API Responses**:
   - Endpoints returning lists (`/api/pallets/`, `/api/dashboard/`) are bounded or support pagination (`limit`/`offset`) to prevent unbounded memory consumption.
