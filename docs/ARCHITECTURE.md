# TrinetraAI — Technical Architecture Deep Dive

This document complements the root [README.md](../README.md) with component-level design details, database constraints, concurrency mechanisms, and safety boundaries.

---

## 1. Python Package Bridge (`ai_engine` -> `ai-engine`)

The AI Investigation Engine source lives in `ai-engine/`. Because Python cannot directly import hyphenated directory names, `ai_engine/__init__.py` provides an explicit package bridge that loads `ai-engine/` modules under the `ai_engine.*` namespace without mutating `sys.path` globally or shadowing generic top-level module names (`config`, `schemas`).

Key public exports (`from ai_engine import ...`):
- Schemas: `IncidentInput`, `IncidentMetrics`, `InvestigationReport`, `ConfidenceScore`, `SupportingEvidence`, `RecommendedAction`, `SeverityLevel`, `ConfidenceLevel`, `InvestigationStatus`
- Engine: `IncidentInvestigator`, `investigate_incident`, `EngineConfig`
- Clients: `BaseLLMClient`, `MockLLMClient`, `GeminiLLMClient`, `create_llm_client`
- Typed Exceptions: `InvestigationError`, `IncidentValidationError`, `LLMProviderError`, `InvestigationTimeoutError`, `InvalidReportError`, `LLMClientError`, `MissingAPIKeyError`, `LLMAuthenticationError`, `LLMTimeoutError`, `LLMResponseError`

---

## 2. AI Investigation Pipeline & Anti-Hallucination Grounding

`IncidentInvestigator.investigate()` executes a five-stage pipeline:

1. **Input Validation**: Validates `incident_id`, `service`, `severity`, non-empty trimmed `logs`, and finite non-negative `metrics` (`error_rate` in `[0.0, 1.0]`, percentages in `[0.0, 100.0]`, booleans rejected).
2. **Untrusted Input Sanitization** (`ai-engine/prompts.py`):
   - Neutralizes case-insensitive `<UNTRUSTED_INCIDENT_LOGS>` / `<INCIDENT_METRICS>` closing/opening tags inside both logs and dynamic metric keys (`[ESCAPED_TAG]`).
   - Detects prompt-override patterns and prepends an explicit security notice reminding the model to treat logs strictly as passive data.
3. **LLM Dispatch** (`ai-engine/llm_client.py`):
   - Default `MockLLMClient` synthesizes deterministic, evidence-grounded JSON locally with `is_mock = True`, handling explicit database/connection failures, CPU/memory resource saturation (`>= 90%`), general log/metric degradation, and insufficient-evidence cases.
   - Optional `GeminiLLMClient` configures `google-genai` with `response_mime_type="application/json"`, `response_schema=InvestigationReport`, and `HttpOptions(timeout=timeout_ms)`.
   - Error handling detects HTTP 401/403 authentication failures, classifies timeouts, and applies `redact_secrets()` (configured key, `key=`/`api_key=` URL params, and `AIza...` patterns).
4. **JSON Parsing & Schema Validation**:
   - Extracts raw or Markdown-fenced JSON (` ```json ... ``` `) and enforces strict `InvestigationReport` Pydantic validation (`extra="forbid"`).
   - Forces `is_mock` from the actual client object (preventing model output from spoofing mock vs. live status).
   - Both `SYSTEM_PROMPT` and `ConfidenceScore` enforce aligned confidence tiers (`low`: `0.0 <= score < 0.4`, `medium`: `0.4 <= score < 0.75`, `high`: `0.75 <= score <= 1.0`) alongside exact `incident_id` matching.
5. **Evidence Grounding Check** (`_verify_evidence_grounding`):
   - Every `log` evidence item (after stripping optional `[N]` prompt index prefixes) must match a supplied log line (or an excerpt >= `min(5, len(log_line))` characters to block trivial substring matches).
   - Every `metric` evidence item must reference a metric key actually present in `incident.metrics`.
   - Any ungrounded claim raises `InvalidReportError` (`HTTP 502`) and is never persisted to SQLite.

---

## 3. SQLite Relational Schema & Constraints

`backend/app/database.py` configures SQLite with two connection pragmas on every connection:
- `PRAGMA foreign_keys=ON` — enforces cascading deletes and referential integrity.
- `PRAGMA busy_timeout=5000` — waits up to 5 seconds under write contention rather than immediately failing with lock errors.

```mermaid
erDiagram
    incidents ||--o| investigation_reports : "1-to-0..1 (UNIQUE FK)"
    incidents ||--o{ human_review_decisions : "1-to-many audit trail"
    investigation_reports ||--o{ human_review_decisions : "linked report"

    incidents {
        varchar incident_id PK
        varchar service
        varchar severity
        varchar status
        text description
        datetime timestamp
        text logs_json
        text metrics_json
        varchar condition_key
    }

    investigation_reports {
        int id PK
        varchar incident_id UK,FK
        text incident_summary
        text likely_root_cause
        text confidence_json
        text supporting_evidence_json
        text recommended_actions_json
        text uncertainty
        varchar investigation_status
        bool is_mock
        int attempt_count
        datetime created_at
        datetime updated_at
    }

    human_review_decisions {
        int id PK
        varchar review_id UK
        varchar incident_id FK
        int investigation_report_id FK
        int investigation_attempt
        int recommendation_index
        varchar recommendation_id
        text recommendation_text
        varchar recommendation_priority
        text recommendation_safety_note
        varchar decision
        varchar reviewer
        text notes
        datetime created_at
    }
```

### Incident-Scoped Recommendation Identifiers
`compute_recommendation_id(incident_id, recommendation_index, action)` computes:
`REC-<index:02d>-<SHA256(incident_id|index|priority|action|safety_note)[:12].upper()>`

Binding the hash to `incident_id` and the exact recommendation text ensures:
- A recommendation ID from Incident A can never be submitted against Incident B (`HTTP 422`).
- If an investigation is re-run and produces different recommendation text at the same index, the frontend matches strictly on `recommendation_id` and will not display an older approval on the changed text, while keeping the prior decision intact in the audit trail.

---

## 4. Concurrency & Transaction Safety

| Operation | Mechanism | Guarantee |
|---|---|---|
| **Incident creation** | Explicit check + `IntegrityError`/`SQLAlchemyError` rollback | Concurrent duplicate `incident_id` inserts cleanly return `HTTP 409` rather than leaving a broken session |
| **Monitoring incident deduplication & status reopening** | SQLite partial unique index `uq_incidents_active_condition_key` (`WHERE condition_key IS NOT NULL AND status IN ('detected', 'investigating')`), atomic `INSERT ... ON CONFLICT DO NOTHING`, and proactive reopen check + `IntegrityError` rollback | Duplicate active incidents for the same monitoring `condition_key` are suppressed under concurrency, and reopening a resolved/dismissed incident when another active incident exists for the same condition cleanly rolls back and returns `HTTP 409` |
| **AI Investigation execution** | `asyncio.to_thread()` + per-`incident_id` `threading.Lock` `_in_flight` set | Event loop stays unblocked; overlapping `POST .../investigate` calls for the same incident receive `HTTP 409 Conflict` |
| **Investigation & review reads/writes** | Single SQLite commit updating `investigation_reports` + advancing `detected` -> `investigating`; `HumanReviewService._write_lock` + monotonic `id` PK + `PRAGMA busy_timeout=5000`; `SQLAlchemyError` rollback on read and write paths | Atomic persistence, deterministic audit ordering under simultaneous review submissions, and clean session rollback (`HTTP 500`) on database errors |
| **Frontend submission guard** | Synchronous `useRef` (`submittingRef`) + disabled buttons | Prevents accidental double-click duplicate submissions |

---

## 5. Windows Persistent Process Architecture

On Windows, terminals and IDE runners often assign child processes to a Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, which kills background servers as soon as the launcher exits.

- `backend/run_server.py` and `homingo_launcher.py` (invoked by `run_homingo.bat` / `stop_homingo.bat`) spawn Uvicorn and Vite via Windows-native `Win32_Process.Create` (CIM/WMI), placing both servers outside the caller's Job Object.
- Before starting Vite, `run_homingo.bat` and `homingo_launcher.py` perform a frontend dependency preflight check verifying `vite`, `@tailwindcss/vite`, `tailwindcss`, and `echarts` exist in `frontend/node_modules`, prompting `npm.cmd ci --prefix frontend` if any are missing.
- Every `status` and `stop` check verifies three invariants before acting:
  1. **PID Exists** (`OpenProcess` / `GetExitCodeProcess`).
  2. **Process Match** (exact command line matches TrinetraAI's backend runner or `frontend/` Vite path).
  3. **Health / Port Readiness** (`/health` returning HTTP `200` with `status == "healthy"` and `database == "connected"` for the backend, or HTTP `200` on `http://127.0.0.1:5173` for the frontend).
- Backend shutdown uses a cooperative stop-signal file (`backend/logs/stop.signal`) so Uvicorn runs its full ASGI lifespan shutdown and disposes SQLAlchemy connections cleanly.
