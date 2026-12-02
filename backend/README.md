# TrinetraAI — FastAPI Backend

> **Hack Days 2026 | Challenge B3 — The AI On-Call Engineer**
> Modular FastAPI Backend, Persistent SQLite Incident Management, Synthetic Monitoring Pipeline, AI Investigation Persistence, and Human-in-the-Loop Audit History

---

## 1. Backend Architecture

The backend lives in `backend/` as a standalone, modular FastAPI application that coordinates SQLite incident persistence, controlled synthetic telemetry monitoring, AI investigation orchestration via `ai_engine`, and append-only human review auditing:

```text
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                          # FastAPI app factory (create_app), lifespan, CORS, Swagger
│   ├── config.py                        # Environment-driven BackendConfig & DetectionRuleConfig
│   ├── database.py                      # SQLAlchemy 2.x SQLite engine & session lifecycle
│   ├── dependencies.py                  # FastAPI request-scoped DB & service dependencies
│   ├── runtime_diagnostics.py           # Shutdown signal diagnostics & process inspection helpers
│   ├── models/
│   │   ├── __init__.py
│   │   ├── incident.py                  # IncidentORM (SQLite) + Pydantic schemas, enums & partial index
│   │   ├── investigation.py             # InvestigationReportORM + persisted investigation response schemas
│   │   └── human_review.py              # HumanReviewDecisionORM + advisory review schemas
│   ├── monitoring/
│   │   ├── __init__.py
│   │   └── metrics.py                   # Controlled synthetic telemetry collector & detection rules
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── health.py                    # GET /health and GET /api/v1/health
│   │   ├── incidents.py                 # Incident CRUD, status PATCH, AI investigation & human review routes
│   │   └── monitoring.py                # Synthetic metrics, service health, and simulation routes
│   └── services/
│       ├── __init__.py
│       ├── incident_service.py          # SQLite CRUD + active condition deduplication & conflict checks
│       ├── monitoring_service.py        # Telemetry collection + atomic non-duplicate incident creation
│       ├── ai_investigation_service.py  # `ai_engine` bridge, concurrency guard & report persistence
│       └── human_review_service.py      # Append-only advisory human review audit trail service
├── tests/
│   ├── __init__.py
│   ├── conftest.py                      # Isolated temporary SQLite database & TestClient fixtures
│   ├── test_health.py                   # Startup, Swagger UI, CORS, and health route tests
│   ├── test_human_reviews.py            # Advisory review validation, ownership & concurrency tests
│   ├── test_incidents.py                # Incident CRUD, metric validation, reopen conflict & persistence tests
│   ├── test_investigations.py           # AI investigation execution, persistence, error mapping & lock tests
│   ├── test_monitoring.py               # Synthetic metrics, detection rules, simulation & deduplication tests
│   └── test_server_lifecycle.py         # Persistent runner PID matching, health readiness & stop tests
├── requirements.txt                     # Backend Python dependencies
├── run_server.py                        # Persistent out-of-job Windows server launcher & health monitor
├── server.ps1                           # PowerShell wrapper around `run_server.py`
└── README.md                            # Backend documentation
```

---

## 2. Installation (Windows PowerShell)

From the repository root, using the shared project virtual environment (`.venv`):

```powershell
# Create the virtual environment if it does not exist yet
python -m venv .venv

# Install AI engine and backend dependencies into .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
```

---

## 3. How to Run the FastAPI Server (Windows PowerShell)

### Recommended: Persistent Out-of-Job Launcher (`backend\run_server.py`)

This launcher runs via `.venv\Scripts\python.exe` (never blocked by Windows PowerShell `ExecutionPolicy`) and starts the backend on Windows using native **`Win32_Process.Create`** (CIM/WMI) with hidden window startup (`ShowWindow=0`) and in-process log redirection to `backend\logs\`. Because the server runs outside the caller's terminal Job Object, it survives even when your terminal/IDE wraps commands in a `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` Job Object. It verifies sustained survival before reporting `STARTED`, checks all 3 status invariants (`PID Exists`, `Process Match`, and `/health` returning HTTP `200` with `status == "healthy"` and `database == "connected"`), prevents duplicate processes and port conflicts, and supports graceful ASGI shutdown:

```powershell
# Start the backend persistently on http://127.0.0.1:8000
.\.venv\Scripts\python.exe backend\run_server.py start

# Check live PID, port, and /health status
.\.venv\Scripts\python.exe backend\run_server.py status

# View recent server logs
.\.venv\Scripts\python.exe backend\run_server.py logs

# Stop the backend gracefully (runs ASGI lifespan shutdown & disposes SQLite)
.\.venv\Scripts\python.exe backend\run_server.py stop

# Restart the backend cleanly
.\.venv\Scripts\python.exe backend\run_server.py restart
```

### Alternative: Foreground Terminal Launch (with Shutdown Signal Diagnostics)

If you run in a foreground PowerShell window, normal `Ctrl+C` shuts the server down cleanly and built-in signal diagnostics log the exact signal name, number, PID, PPID, and parent process name (`WARNING: Shutdown signal received: ...`):

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Or:

```powershell
.\.venv\Scripts\python.exe backend\run_server.py serve --host 127.0.0.1 --port 8000
```

For auto-reload during development, scope reload watching to `backend\app` so SQLite writes in `backend\data` never trigger spurious reloads:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend\app
```

Once started:
- **Root Health Check**: `http://127.0.0.1:8000/health`
- **Versioned Health Check**: `http://127.0.0.1:8000/api/v1/health`
- **Interactive Swagger UI**: `http://127.0.0.1:8000/docs`
- **ReDoc API Reference**: `http://127.0.0.1:8000/redoc`

---

## 4. SQLite Database Location & Configuration

- **Default SQLite File**: `backend/data/oncall_backend.db` (relative to repository root; automatically created on startup and excluded from Git via `.gitignore`).
- **Environment Overrides** (optional via `.env` or shell variables):
  - `BACKEND_DATABASE_URL`: Custom SQLAlchemy URL (defaults to `sqlite:///.../backend/data/oncall_backend.db`).
  - `BACKEND_CORS_ORIGINS`: Comma-separated allowed frontend origins (defaults to `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173`).
  - `DETECT_ERROR_RATE_THRESHOLD`: Error rate threshold (`0.0`–`1.0`, default `0.10`).
  - `DETECT_RESPONSE_TIME_MS_THRESHOLD`: Latency threshold in ms (default `1500.0`).
  - `DETECT_CPU_THRESHOLD`: CPU percentage threshold (default `90.0`).
  - `DETECT_MEMORY_THRESHOLD`: Memory percentage threshold (default `90.0`).

---

## 5. API Endpoints

| Method | Path | Status Codes | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | `200` | Root service health, SQLite status, and `ai_engine_ready` flag. |
| `GET` | `/api/v1/health` | `200` | Versioned health check endpoint. |
| `GET` | `/api/v1/incidents` | `200`, `422`, `500` | List incidents (newest-first). Optional filters: `service`, `status`, `severity`. |
| `GET` | `/api/v1/incidents/{incident_id}` | `200`, `404`, `422`, `500` | Retrieve a single incident by ID. |
| `POST` | `/api/v1/incidents` | `201`, `409`, `422`, `500` | Create a new incident record in SQLite (validates trimmed metric keys, finite bounds, and CPU/memory `0–100`). |
| `PATCH` | `/api/v1/incidents/{incident_id}/status` | `200`, `404`, `409`, `422`, `500` | Update incident status (`detected`, `investigating`, `resolved`, `dismissed`); returns `409` if reopening conflicts with an already-active incident for the same `condition_key`. |
| `POST` | `/api/v1/incidents/{incident_id}/investigate` | `200`, `404`, `409`, `422`, `500`, `502`, `503`, `504` | Run the Python `ai_engine` investigator off the event loop (`asyncio.to_thread`), persist the validated report in SQLite (`investigation_reports`), and return it. Rejects concurrent runs for the same incident with `409`. |
| `GET` | `/api/v1/incidents/{incident_id}/investigation` | `200`, `404`, `422`, `500` | Retrieve the persisted AI investigation report for an incident (`404` if incident or report does not exist). |
| `POST` | `/api/v1/incidents/{incident_id}/investigation/reviews` | `201`, `404`, `422`, `500` | Append an immutable human `approved` or `rejected` decision for one recommendation into SQLite (`human_review_decisions`). Advisory only — never executes remediation. |
| `GET` | `/api/v1/incidents/{incident_id}/investigation/reviews` | `200`, `404`, `422`, `500` | Retrieve the complete append-only human review audit history and latest effective decision per recommendation. |
| `GET` | `/api/v1/incidents/{incident_id}/investigation/reviews/{review_id}` | `200`, `404`, `422`, `500` | Retrieve a specific human review decision after enforcing strict incident ownership. |
| `GET` | `/api/v1/monitoring/metrics` | `200` | Collect synthetic service telemetry (`is_synthetic: true`) and evaluate detection rules. |
| `GET` | `/api/v1/monitoring/services` | `200` | Get health status and `active_incident_count` for all monitored services. |
| `POST` | `/api/v1/monitoring/simulate` | `200`, `422` | Inject synthetic degradation into a controlled test service (`auth-service`, `payment-api`, `order-worker`) for local testing/demos; rejects empty or whitespace-only `recent_logs` (`422`). |

---

## 6. How Synthetic Monitoring & Incident Detection Work

1. **Controlled Synthetic Telemetry**: `SyntheticMonitoringCollector` simulates operational metrics (`error_rate`, `response_time_ms`, `cpu_usage_percent`, `memory_usage_percent`), `recent_logs`, and `health_status` (`healthy`, `degraded`, `unavailable`) for three controlled services (`auth-service`, `payment-api`, `order-worker`). Every response explicitly sets `"is_synthetic": true` and `"data_source": "synthetic_controlled_testbed"`.
2. **Detection Rules**:
   - **`service_unavailable`**: Triggers a `critical` incident when `health_status == "unavailable"`.
   - **`elevated_error_rate`**: Triggers a `high` incident when `error_rate >= 0.10` (`critical` if `>= 0.50`).
   - **`high_response_time`**: Triggers a `medium` incident when `response_time_ms >= 1500ms` (`high` if `>= 3000ms`).
   - **`resource_saturation`**: Triggers a `medium` incident when CPU or memory usage reaches `>= 90%`.
3. **Deduplication Across Monitoring Cycles**:
   - Each triggered rule generates a deterministic `condition_key` (`<service>:<rule_name>`, e.g., `payment-api:elevated_error_rate`).
   - SQLite enforces uniqueness of active conditions via partial unique index `uq_incidents_active_condition_key` (`WHERE condition_key IS NOT NULL AND status IN ('detected', 'investigating')`), and `MonitoringService` performs atomic `INSERT ... ON CONFLICT DO NOTHING` inserts.
   - If an active incident exists, duplicate creation is suppressed across concurrent and sequential monitoring cycles. Once an engineer marks the incident `resolved` or `dismissed`, future recurrences create a fresh incident; attempting to reopen an older resolved/dismissed incident while a newer one is active for the same `condition_key` cleanly returns `HTTP 409 Conflict`.

---

## 7. AI Investigation Engine Integration (Milestone 3 — Implemented)

`backend/app/services/ai_investigation_service.py` defines `AIInvestigationBridge` and `InvestigationService`, which import `from ai_engine import IncidentInput, InvestigationReport, investigate_incident` and map `IncidentResponse` objects into `ai_engine.IncidentInput`:

1. `POST /api/v1/incidents/{incident_id}/investigate` loads the incident from SQLite, prevents overlapping duplicate runs for the same `incident_id` (`HTTP 409 Conflict`), executes `await asyncio.to_thread(investigate_incident, ...)` off FastAPI's event loop, validates the structured `InvestigationReport`, persists it atomically into the SQLite `investigation_reports` table (foreign key to `incidents.incident_id`, incrementing `attempt_count` on re-run), transitions `detected` incidents to `investigating`, and returns the persisted report.
2. `GET /api/v1/incidents/{incident_id}/investigation` retrieves the saved report from SQLite or returns `HTTP 404 Not Found` if no report exists.
3. Creating an incident (`POST /api/v1/incidents` or monitoring detection) still **does not** auto-run AI investigations and **never** executes automatic remediation. Mock mode remains the default unless explicitly configured via `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`.

---

## 8. Running Automated Tests (Windows PowerShell)

```powershell
# Run only the backend test suite
.\.venv\Scripts\python.exe -m pytest backend\tests -v

# Run only the AI Investigation Engine test suite
.\.venv\Scripts\python.exe -m pytest tests -v
```
