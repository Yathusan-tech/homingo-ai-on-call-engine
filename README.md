<p>
  <img src="logo.png" alt="TrinetraAI Logo" width="120" />
</p>

# TrinetraAI
### AI-Powered Incident Investigation and Human-in-the-Loop Response Platform

**From noisy incident signals to evidence-backed understanding and accountable human decisions.**

TrinetraAI is a full-stack incident management, AI investigation, and human-review platform that helps software and on-call engineers diagnose operational failures faster without surrendering control to unsafe automation. It consolidates service telemetry and incident records, runs evidence-grounded root-cause analysis with explicit confidence and uncertainty reporting, and enforces an advisory human-in-the-loop review gate backed by an immutable SQLite audit trail.

---

## Table of Contents

- [Challenge Context](#challenge-context)
- [The Problem](#the-problem)
- [Our Solution](#our-solution)
- [How TrinetraAI Works](#how-trinetraai-works)
- [Key Features](#key-features)
- [Safety and Trust](#safety-and-trust)
- [Technology Stack](#technology-stack)
- [Project Architecture](#project-architecture)
- [End-to-End Demonstration](#end-to-end-demonstration)
- [Installation and Setup](#installation-and-setup)
- [One-Click Usage (Windows)](#one-click-usage-windows)
- [AI Provider Configuration](#ai-provider-configuration)
- [API Documentation](#api-documentation)
- [Testing](#testing)
- [Team Contributions](#team-contributions)
- [Limitations and Future Improvements](#limitations-and-future-improvements)
- [Supporting Documentation](#supporting-documentation)
- [Closing Statement](#closing-statement)

---

## Challenge Context

- **Event**: Hack Days 2026
- **Challenge**: Challenge B3 — *The AI On-Call Engineer*

Modern reliability teams need AI assistance that reduces mean time to understand an outage while remaining transparent, verifiable, and safe. TrinetraAI addresses Challenge B3 by separating **automated diagnosis** from **human decision-making**: the system detects anomalous service conditions, generates structured investigations strictly grounded in supplied logs and metrics, and records explicit engineer approvals or rejections for every recommended action without ever running unapproved remediation.

*(Repository note: Windows launcher scripts and runtime metadata retain their original `run_homingo.bat`, `stop_homingo.bat`, `homingo_launcher.py`, and `.homingo-runtime/` filenames for compatibility.)*

---

## The Problem

When a software service degrades or fails, responding effectively is difficult for both technical and operational reasons:

1. **Fragmented signals**: Application logs, latency metrics, error rates, CPU/memory telemetry, and service health indicators are scattered across tools, slowing down initial triage.
2. **Time-consuming root-cause analysis**: Correlating multiple failure symptoms under pressure takes valuable minutes while users experience downtime.
3. **Lack of verifiable evidence**: Generic AI summaries that do not cite specific logs or metrics are hard for on-call engineers to trust during an active incident.
4. **Overconfident outputs**: Systems that hide uncertainty or omit alternative hypotheses can send responders down the wrong debugging path.
5. **Risk of unsafe automation**: Automatically restarting databases, rolling back deployments, or executing shell commands based on an AI hypothesis can amplify an outage or cause data loss.

---

## Our Solution

TrinetraAI brings the incident investigation lifecycle into a single, transparent workflow:

### Implemented Today
- **Centralized incident visibility**: Create, filter, inspect, and track incidents across their lifecycle (`detected`, `investigating`, `resolved`, `dismissed`) in SQLite.
- **Controlled service telemetry & monitoring**: Monitor synthetic service health (`auth-service`, `payment-api`, `order-worker`), visualize latency/error/CPU/memory telemetry with interactive Apache ECharts graphs, inject anomalies to test detection rules, and automatically create deduplicated incidents when thresholds breach.
- **Evidence-grounded AI investigation**: Analyze an incident's logs and metrics via the standalone `ai_engine` package to produce a validated JSON report containing root-cause hypotheses, verbatim supporting evidence, calibrated confidence scores, explicit uncertainty, and prioritized recommendations.
- **Advisory human-in-the-loop review**: Review each AI-recommended action individually, confirm approval or rejection with a reviewer label and optional notes, and preserve every decision in an append-only SQLite audit log.
- **Dark & Light operational UI + one-click Windows startup**: Responsive Tailwind CSS v4 + ECharts 6 dashboard with Dark/Light theme switching, running out of the box in deterministic `mock` mode with no API key required and launched cleanly via batch scripts or a Desktop shortcut.

### Planned Future Roadmap (Not Yet Implemented)
- Real observability ingestion (Prometheus, OpenTelemetry, cloud log streams).
- Authenticated SSO/RBAC identity binding for human reviewers.
- Multi-version archival of historical investigation reports alongside diff views.
- External ticketing and notification integrations (Slack, PagerDuty, Jira) triggered only after explicit human approval.

---

## How TrinetraAI Works

### System Architecture

```mermaid
flowchart TB
    subgraph Telemetry["Controlled Testbed & Monitoring"]
        SYN["Synthetic Telemetry Collector\n(auth-service, payment-api, order-worker)"]
        DET["Threshold Detection & Deduplication\n(error rate, latency, CPU/memory, availability)"]
        SYN --> DET
    end

    subgraph Backend["FastAPI Backend (127.0.0.1:8000)"]
        API["REST API Routes\n(/health, /incidents, /monitoring, /investigate, /reviews)"]
        SVC["Services Layer\n(Incident, Monitoring, Investigation, HumanReview)"]
        API --> SVC
    end

    subgraph Engine["AI Investigation Engine (ai_engine)"]
        VAL["Pydantic Input Validation\n& Untrusted Log Sanitization"]
        PROV["LLM Provider Abstraction\n(MockLLMClient default | GeminiLLMClient optional)"]
        GROUND["Schema Validation &\nAnti-Hallucination Evidence Grounding"]
        VAL --> PROV --> GROUND
    end

    subgraph Storage["SQLite Persistence (backend/data/oncall_backend.db)"]
        DB_INC["incidents"]
        DB_INV["investigation_reports"]
        DB_REV["human_review_decisions\n(append-only audit trail)"]
    end

    subgraph Frontend["React 19 Operational Dashboard (127.0.0.1:5173)"]
        UI_OV["Overview & Incidents"]
        UI_MON["Monitoring Charts & Simulator"]
        UI_INV["AI Investigation Reports"]
        UI_REV["Human Review & Audit Trail\n(Advisory Gate Only)"]
    end

    DET --> SVC
    SVC <--> DB_INC
    SVC <--> DB_INV
    SVC <--> DB_REV
    SVC -->|"asyncio.to_thread()"| VAL
    GROUND -->|"Validated InvestigationReport"| SVC
    UI_OV <--> API
    UI_MON <--> API
    UI_INV <--> API
    UI_REV <--> API
```

### Incident-to-Audit Workflow

```mermaid
flowchart LR
    M["1. Monitoring\n(Synthetic Telemetry)"] --> D["2. Incident Detection\n(Deduplicated Rules)"]
    D --> S["3. Incident Storage\n(SQLite: incidents)"]
    S --> I["4. AI Investigation\n(ai_engine: Mock or Gemini)"]
    I --> R["5. Evidence-Based Report\n(SQLite: investigation_reports)"]
    R --> H["6. Human Review\n(Confirm Approve / Reject)"]
    H --> A["7. Immutable Audit Record\n(SQLite: human_review_decisions)\nNo Automatic Remediation"]
```

---

## Key Features

| # | Feature | What It Does | Practical Value |
|---:|---|---|---|
| 1 | **Incident Management** | Full CRUD and lifecycle management (`detected`, `investigating`, `resolved`, `dismissed`) with severity, status, and service filters, strict metric bounds validation, and `409` active-condition conflict checks. | Gives on-call engineers one persistent queue for both detected and manually reported incidents. |
| 2 | **Monitoring Dashboard** | Displays interactive Apache ECharts latency, error-rate, and CPU/memory visualizations, recent logs, and a controlled anomaly simulator (`POST /api/v1/monitoring/simulate`). | Lets judges and developers trigger realistic threshold breaches and verify duplicate-alert suppression live. |
| 3 | **AI Root-Cause Investigation** | Runs `ai_engine` off FastAPI's event loop (`asyncio.to_thread`) with per-incident concurrency protection (`HTTP 409` on overlapping runs). | Keeps the API responsive while generating structured root-cause analysis on demand. |
| 4 | **Evidence-Grounded Reports** | Rejects LLM outputs that cite log lines or metric keys absent from the supplied incident input. | Prevents hallucinated telemetry from reaching the on-call engineer. |
| 5 | **Confidence & Uncertainty** | Enforces strict alignment between numerical confidence (`0.0`–`1.0`) and tier (`low < 0.4`, `0.4 <= medium < 0.75`, `high >= 0.75`), paired with explicit open questions. | Helps engineers calibrate trust and immediately see what still needs manual verification. |
| 6 | **Advisory Recommendations** | Outputs prioritized steps (`immediate`, `short_term`, `follow_up`), each paired with a `safety_note`. | Provides actionable next steps while surfacing operational risks before anything is touched. |
| 7 | **Human-in-the-Loop Approval & Rejection** | Engineers inspect each recommendation, enter a reviewer label and optional notes, and confirm `approved` or `rejected` via an explicit confirmation step. | Enforces human accountability before any operational change is considered. |
| 8 | **Append-Only Review Audit History** | Every decision creates a new immutable row (`REV-...`) with UTC timestamp, reviewer label, notes, and snapshot of the reviewed recommendation. | Preserves complete decision history for postmortems and shift handoffs, even if a decision is later revised. |
| 9 | **Persistent SQLite Storage** | Stores `incidents`, `investigation_reports`, and `human_review_decisions` with foreign keys (`ON DELETE CASCADE`), partial unique active-condition indexing, and busy-timeout handling. | Zero external database setup; all incidents, reports, and reviews survive page reloads and server restarts. |
| 10 | **Mock Mode for Offline Testing** | Deterministic `MockLLMClient` analyzes supplied logs and metrics (including database failures and `>= 90%` CPU/memory saturation) locally with zero API cost and clear `Mock LLM Provider` UI badges. | Guarantees a reliable, repeatable hackathon demo without internet access or external API quotas. |
| 11 | **One-Click Windows Launcher** | `run_homingo.bat`, `stop_homingo.bat`, `homingo_launcher.py`, and `create_desktop_shortcut.ps1` manage both backend and frontend cleanly with dependency preflight checks. | Starts both servers, verifies backend DB health and frontend HTTP readiness, opens the dashboard, and shuts down only TrinetraAI's own processes. |

---

## Safety and Trust

TrinetraAI is intentionally designed as an **advisory incident-response system**, not an autonomous remediation bot:

- **No automatic remediation**: Neither the AI engine, the backend, nor the frontend executes shell commands, restarts services, modifies databases, or triggers external infrastructure actions.
- **Advisory human decisions only**: Approving or rejecting a recommendation records an immutable human decision (`remediation_executed: false`) in SQLite and leaves the original AI recommendation unchanged. Both the main Human Review banner and the pre-submission confirmation panel state this explicitly.
- **Evidence grounding and honest uncertainty**: The investigation engine validates that every cited log excerpt or metric key corresponds to the supplied incident payload and requires an explicit `uncertainty` field describing what cannot be concluded from the telemetry alone.
- **Untrusted log isolation**: Incoming log lines and dynamic metric keys are treated as untrusted input—XML delimiter tags are escaped case-insensitively and prompt-injection patterns trigger explicit defensive notices in the LLM prompt.
- **Secret redaction**: Configured API keys, `key=`/`api_key=` URL query parameters, and Google API key patterns (`AIza...`) are redacted from provider exceptions before reaching API responses, and `EngineConfig` excludes `gemini_api_key` from its `repr`.
- **Transparent mock vs. live distinction**: Mock mode is the default for offline development and demos, and every report explicitly flags `is_mock: true` (rendered as a `Mock LLM Provider` badge in the UI). Optional Google Gemini integration is implemented and tested with stubbed SDK clients, but live Gemini API calls are not required for the demonstration.

> **Scope note**: TrinetraAI is a hackathon prototype built for local demonstration and evaluation. It does not include authentication, role-based access control, TLS termination, or enterprise production hardening.

---

## Technology Stack

| Component | Technologies Used |
|---|---|
| **AI Investigation Engine** | Python 3.11+ (verified on 3.13.14), Pydantic v2 (`2.14.4`), `python-dotenv`, `google-genai` SDK (optional live provider), deterministic `MockLLMClient` |
| **Backend API** | FastAPI (`>=0.115.0`), Uvicorn (`>=0.30.0`), SQLAlchemy 2.x (`>=2.0.0`), Pydantic v2 |
| **Database** | SQLite 3 (local file `backend/data/oncall_backend.db`) with `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and partial unique active-condition index |
| **Frontend Dashboard** | React 19, TypeScript 5.7, Vite 6, Tailwind CSS v4 (`@tailwindcss/vite`), Apache ECharts 6, `lucide-react`, Dark & Light theme switching (`ThemeContext`, `trinetra.css`) |
| **Automated Testing** | `pytest` (`9.2.0`), FastAPI `TestClient` / `httpx`, Vitest 3, React Testing Library, `@testing-library/user-event`, `jsdom` |
| **Windows Tooling** | Batch launchers (`run_homingo.bat`, `stop_homingo.bat`), Python orchestrator (`homingo_launcher.py`) with frontend dependency preflight checks, out-of-job Windows process manager (`backend/run_server.py`), PowerShell shortcut creator (`create_desktop_shortcut.ps1`) |

---

## Project Architecture

### Folder Responsibilities

- **`ai-engine/`** — Core standalone AI Investigation Engine modules: schemas, prompt sanitization, mock & Gemini LLM clients, evidence-grounding validation, typed exceptions, and CLI demo.
- **`ai_engine/`** — Clean import bridge allowing `from ai_engine import ...` without hyphenated-folder `sys.path` hacks or top-level module collisions.
- **`backend/`** — Modular FastAPI service (`app/models`, `app/monitoring`, `app/routes`, `app/services`), SQLite persistence manager, persistent Windows server runner (`run_server.py`), and backend test suite (`backend/tests/`).
- **`frontend/`** — React 19 + TypeScript operational dashboard (`Overview`, `Incidents`, `Monitoring`, `AI Investigation`, `Human Review`), typed API client, and Vitest suite.
- **`tests/`** — Offline automated tests for the AI Investigation Engine (`schemas`, `llm_client`, `investigator`).
- **`examples/`** — Sample incident JSON payload for standalone CLI testing.
- **`docs/`** — Supporting technical documentation (`ARCHITECTURE.md`, `API.md`, `DEMO_GUIDE.md`).

### Repository Tree

```text
.
├── ai-engine/
│   ├── __init__.py
│   ├── config.py
│   ├── investigator.py
│   ├── llm_client.py
│   ├── prompts.py
│   └── schemas.py
├── ai_engine/
│   └── __init__.py
├── backend/
│   ├── __init__.py
│   ├── README.md
│   ├── requirements.txt
│   ├── run_server.py
│   ├── server.ps1
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── dependencies.py
│   │   ├── main.py
│   │   ├── runtime_diagnostics.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── human_review.py
│   │   │   ├── incident.py
│   │   │   └── investigation.py
│   │   ├── monitoring/
│   │   │   ├── __init__.py
│   │   │   └── metrics.py
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── health.py
│   │   │   ├── incidents.py
│   │   │   └── monitoring.py
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── ai_investigation_service.py
│   │       ├── human_review_service.py
│   │       ├── incident_service.py
│   │       └── monitoring_service.py
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       ├── test_health.py
│       ├── test_human_reviews.py
│       ├── test_incidents.py
│       ├── test_investigations.py
│       ├── test_monitoring.py
│       └── test_server_lifecycle.py
├── docs/
│   ├── API.md
│   ├── ARCHITECTURE.md
│   └── DEMO_GUIDE.md
├── examples/
│   └── sample_incident.json
├── frontend/
│   ├── .env.example
│   ├── README.md
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.app.json
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   ├── vite.config.ts
│   └── src/
│       ├── App.tsx
│       ├── main.tsx
│       ├── vite-env.d.ts
│       ├── components/
│       │   ├── EChart.tsx
│       │   ├── HumanReviewSection.tsx
│       │   ├── IncidentsSection.tsx
│       │   ├── InvestigationSection.tsx
│       │   ├── MonitoringSection.tsx
│       │   ├── MotionPrimitives.tsx
│       │   ├── OverviewSection.tsx
│       │   └── StatusBadges.tsx
│       ├── context/
│       │   └── ThemeContext.tsx
│       ├── services/
│       │   └── api.ts
│       ├── styles/
│       │   ├── dashboard.css
│       │   └── trinetra.css
│       ├── test/
│       │   ├── dashboard.test.tsx
│       │   ├── echart.test.tsx
│       │   └── setup.ts
│       └── types/
│           └── api.ts
├── tests/
│   ├── test_investigator.py
│   ├── test_llm_client.py
│   └── test_schemas.py
├── .env.example
├── .gitignore
├── create_desktop_shortcut.ps1
├── homingo_launcher.py
├── pyproject.toml
├── README.md
├── requirements.txt
├── run_homingo.bat
└── stop_homingo.bat
```

*(Excludes runtime/generated directories ignored by `.gitignore`: `.venv/`, `frontend/node_modules/`, `frontend/dist/`, `backend/data/`, `backend/logs/`, `.homingo-runtime/`, `*.egg-info/`, `__pycache__/`, and `.pytest_cache/`.)*

---

## End-to-End Demonstration

Follow this walkthrough during a live hackathon demonstration (see also [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) for a presenter script):

1. **Launch TrinetraAI**: Double-click `run_homingo.bat` (or the Desktop shortcut). Observe both the FastAPI backend (`:8000`) and React frontend (`:5173`) start automatically and open the dashboard.
2. **Inspect System Overview**: Confirm the sidebar shows **Backend Connected**, the `AI Engine & SQLite` card reports `SQLite: connected` and `AI Engine: Ready`, live KPI cards and ECharts charts display active/critical counts and monitored services, and Dark/Light theme switching works cleanly from the top header.
3. **Open Monitoring**: Navigate to **Monitoring** to show the interactive ECharts synthetic telemetry visualizations (response time, error rate, CPU, memory) and recent logs for `auth-service`, `payment-api`, and `order-worker`.
4. **Generate or Simulate an Incident**:
   - Either click **Simulate Anomaly** in **Monitoring** (e.g., set `payment-api` to `degraded`, error rate `0.35`, latency `2400 ms`) to trigger rule-based incident detection, **or**
   - Go to **Incidents** → **Report Incident** and submit a critical `payment-api` failure with logs `Database connection failed` and `Request returned HTTP 500`.
5. **Inspect Incident Details**: Click the created incident row to review its persisted SQLite metadata, logs, metrics, and status (`detected`).
6. **Trigger AI Investigation**: Click **Investigate with AI**. Notice the dashboard honestly reports *"No AI Investigation Report Persisted Yet"* (HTTP `404`) rather than fabricating output. Click **Run AI Investigation**.
7. **Walk Through the Structured Report**: Show judges the `Mock LLM Provider` badge, `Attempt #1`, **Likely Root Cause Hypothesis**, calibrated **Confidence** (`85% (HIGH)` with rationale), verbatim **Grounded Supporting Evidence** (exact logs and metrics), prioritized **Advisory Recommended Actions** with safety notes, and **Uncertainty & Open Questions**.
8. **Open Human Review**: Click **Review Recommendations** (or the **Human Review** tab). Highlight the prominent warning banner confirming decisions are advisory audit records only and never trigger automatic execution.
9. **Approve One Recommendation**: Enter a reviewer label (e.g., `oncall-sre`), click **Approve** on recommendation #1, add optional notes in the confirmation panel, and click **Confirm Approval (Record Only)**. Observe the badge change to **Approved** with a `REV-...` audit ID and UTC timestamp.
10. **Reject Another Recommendation**: Click **Reject** on recommendation #2, enter a rationale note, and click **Confirm Rejection (Record Only)**. Observe the badge change to **Rejected** while recommendation #3 remains **Pending Review**.
11. **Reload the Browser**: Press `F5` / refresh `http://127.0.0.1:5173`.
12. **Confirm Persistence**: Open **AI Investigation** (report loads directly from SQLite at `Attempt #1`, incident status is `investigating`) and **Human Review** (both the **Approved** and **Rejected** badges and the **Immutable Review Audit Trail** persist intact).

---

## Installation and Setup

### Prerequisites (Windows)
- **Python 3.11+** (verified on **Python 3.13.14**)
- **Node.js 18+ & npm** (verified on **Node.js v24.21.0**, **npm 11.19.0**)

### Step-by-Step Setup (Windows PowerShell)

Run all commands from the repository root folder:

```powershell
# 1. Create the shared Python virtual environment
python -m venv .venv

# 2. Install AI Investigation Engine and FastAPI Backend dependencies
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pip.exe install -r backend\requirements.txt

# 3. Synchronize React frontend dependencies with package-lock.json
npm.cmd ci --prefix frontend
```

### Optional Environment Setup

No `.env` file or API key is required to run TrinetraAI in default `mock` mode. If you want to customize configuration:

```powershell
Copy-Item .env.example .env
```

Optionally configure the frontend API URL (defaults to `http://127.0.0.1:8000`):

```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

### Database Initialization

SQLite requires no manual setup or migration command. On backend startup, FastAPI automatically initializes `backend/data/oncall_backend.db` and creates all three tables (`incidents`, `investigation_reports`, `human_review_decisions`) with foreign key constraints enabled.

---

## One-Click Usage (Windows)

| Action | How to Run |
|---|---|
| **Start TrinetraAI (Backend + Frontend)** | Double-click `run_homingo.bat` (or run `.\run_homingo.bat`) |
| **Stop TrinetraAI Cleanly** | Double-click `stop_homingo.bat` (or run `.\stop_homingo.bat`) |
| **Create / Update Desktop Shortcut** | `powershell -NoProfile -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1` |
| **Check Combined Service Status** | `.\.venv\Scripts\python.exe homingo_launcher.py status` |
| **Inspect Backend Logs** | `.\.venv\Scripts\python.exe backend\run_server.py logs` |

### Local Service URLs

| Service | URL |
|---|---|
| **React Operational Dashboard** | `http://127.0.0.1:5173` |
| **FastAPI Backend Base URL** | `http://127.0.0.1:8000` |
| **Backend Health Endpoint** | `http://127.0.0.1:8000/api/v1/health` |
| **Interactive Swagger / OpenAPI UI** | `http://127.0.0.1:8000/docs` |
| **ReDoc API Reference** | `http://127.0.0.1:8000/redoc` |

### What the Launcher Does Automatically
1. Verifies `.venv\Scripts\python.exe` and required locked frontend packages (`vite`, `@tailwindcss/vite`, `tailwindcss`, `echarts`) in `frontend\node_modules` before starting, instructing `npm.cmd ci --prefix frontend` if any are missing.
2. Checks whether the FastAPI backend is already running and healthy on port `8000` (`/health` returning HTTP `200` with `status == "healthy"` and `database == "connected"`); reuses it if healthy or starts it out-of-job via `backend/run_server.py`.
3. Checks or starts Vite (`127.0.0.1:5173`) in its own persistent Windows process, tracks its exact PID in `.homingo-runtime/frontend.pid.json`, and waits for an HTTP `200` response before opening the browser.
4. On shutdown (`stop_homingo.bat`), verifies both the PID and command line belong specifically to TrinetraAI's backend/frontend before stopping them, never terminating unrelated Python or Node processes.

---

## AI Provider Configuration

### Mock Mode (Default & Recommended for Demos)
- Active by default (`LLM_PROVIDER=mock`) even when no `.env` file exists.
- Uses `MockLLMClient` to analyze the supplied logs and metrics deterministically with zero external network calls, zero API keys, and clear `is_mock: true` labeling.
- You can also run the standalone AI engine CLI demo offline:
  ```powershell
  .\.venv\Scripts\python.exe ai-engine\investigator.py --provider mock
  ```

### Google Gemini Mode (Optional)
Gemini integration is implemented in `ai-engine/llm_client.py` via the official `google-genai` SDK. Configure these environment variables (via `.env` or shell environment) only if you want to connect to Google's API:

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `mock` | Set to `gemini` to enable `GeminiLLMClient`. |
| `GEMINI_API_KEY` | *(None)* | Required only when `LLM_PROVIDER=gemini`. Placeholder values such as `your_gemini_api_key_here` are treated as missing (`HTTP 503`). |
| `LLM_MODEL` | `gemini-2.5-flash` | Target Gemini model identifier; blank values fall back to `gemini-2.5-flash`. |
| `LLM_TIMEOUT_SECONDS` | `30.0` | Timeout in seconds converted to milliseconds for `types.HttpOptions(timeout=...)`. |
| `LLM_TEMPERATURE` | `0.1` | Sampling temperature (`0.0`–`2.0`). |

> **Verification disclosure**: Gemini request shaping, timeout handling, HTTP 401/403 authentication mapping, and secret redaction are covered by automated unit and integration tests using stubbed SDK objects. **Live network calls to the external Google Gemini API have not been executed or verified in this milestone.**

---

## API Documentation

All routes are served by FastAPI on `http://127.0.0.1:8000` (interactive schema at `/docs`). See [docs/API.md](docs/API.md) for full request/response schemas and PowerShell examples.

| Method | Endpoint | Purpose | Key Status Codes & Details |
|---|---|---|---|
| `GET` | `/health` | Root health check | `200` — Reports `status`, SQLite `database` status, `ai_engine_ready`, `monitoring_mode` |
| `GET` | `/api/v1/health` | Versioned health check | `200` — Same structured health payload under `/api/v1` |
| `GET` | `/api/v1/incidents` | List persisted incidents | `200`, `422`, `500` — Newest-first; optional query filters `service`, `status`, `severity` |
| `GET` | `/api/v1/incidents/{incident_id}` | Get one incident | `200`, `404`, `422`, `500` — Validates `incident_id` format and returns full logs/metrics |
| `POST` | `/api/v1/incidents` | Create incident | `201`, `409`, `422`, `500` — Persists to SQLite with strict metric validation; does not auto-run AI investigation |
| `PATCH` | `/api/v1/incidents/{incident_id}/status` | Update incident lifecycle status | `200`, `404`, `409`, `422`, `500` — Accepts `detected`, `investigating`, `resolved`, `dismissed`; returns `409` if reopening conflicts with an active monitoring condition |
| `POST` | `/api/v1/incidents/{incident_id}/investigate` | Run & persist AI investigation | `200`, `404`, `409`, `422`, `500`, `502`, `503`, `504` — Runs via `asyncio.to_thread`; rejects overlapping runs (`409`); increments `attempt_count` on sequential re-runs |
| `GET` | `/api/v1/incidents/{incident_id}/investigation` | Retrieve persisted AI report | `200`, `404`, `422`, `500` — Returns saved report with `investigation_id` and `recommendation_ids`, or `404` if none exists |
| `POST` | `/api/v1/incidents/{incident_id}/investigation/reviews` | Record human approval/rejection | `201`, `404`, `422`, `500` — Appends immutable audit row (`remediation_executed: false`); enforces recommendation ownership |
| `GET` | `/api/v1/incidents/{incident_id}/investigation/reviews` | List review audit history | `200`, `404`, `422`, `500` — Returns newest-first `reviews`, `latest_decisions` map, and `advisory_only: true` |
| `GET` | `/api/v1/incidents/{incident_id}/investigation/reviews/{review_id}` | Get one review record | `200`, `404`, `422`, `500` — Enforces strict incident ownership (`404` for cross-incident IDs) |
| `GET` | `/api/v1/monitoring/metrics` | Collect synthetic telemetry | `200` — Returns controlled testbed metrics (`is_synthetic: true`) and evaluates detection rules (`evaluate_rules=true`) |
| `GET` | `/api/v1/monitoring/services` | Get monitored service summaries | `200` — Returns service health and SQLite `active_incident_count` |
| `POST` | `/api/v1/monitoring/simulate` | Inject synthetic degradation | `200`, `422` — Updates controlled service metrics/logs (rejects empty/blank `recent_logs`) and evaluates deduplicated detection rules |

---

## Testing

All automated tests run completely offline without a Gemini API key (Gemini request shaping, auth/error mapping, and redaction are tested using injected stub SDK clients; live external Gemini API calls are not run during automated verification).

### Commands (Windows PowerShell)

```powershell
# AI Investigation Engine tests
.\.venv\Scripts\python.exe -m pytest tests -v

# FastAPI Backend & SQLite integration tests
.\.venv\Scripts\python.exe -m pytest backend\tests -v

# React Frontend unit & workflow tests
npm.cmd --prefix frontend test

# Frontend TypeScript check + Vite production build
npm.cmd --prefix frontend run build
```

### Verified Results

| Component | Suite Command | Verified Outcome |
|---|---|---|
| **AI Investigation Engine** | `.\.venv\Scripts\python.exe -m pytest tests -v` | **81 passed, 0 failed** |
| **FastAPI Backend** | `.\.venv\Scripts\python.exe -m pytest backend\tests -v` | **65 passed, 0 failed** |
| **React Frontend** | `npm.cmd --prefix frontend test` | **22 passed, 0 failed** |
| **Total Automated Tests** | All suites combined | **168 passed, 0 failed** |
| **Frontend Production Build** | `npm.cmd --prefix frontend run build` (`tsc -b && vite build`) | **Succeeded (0 errors)** |

---

## Team Contributions

| Team Member | Area of Ownership |
|---|---|
| **Ajayraj** | AI Investigation Engine (`ai-engine/`, `ai_engine/`) and AI integration |
| **Yathusan** | FastAPI backend, monitoring pipeline, and SQLite incident infrastructure (`backend/`) |
| **Venkatraj** | React frontend dashboard and user experience (`frontend/`) |

---

## Limitations and Future Improvements

### Current Limitations
- **No authenticated reviewer identity (SSO/RBAC)**: Reviewer labels in Human Review are self-entered strings (validated 2–80 printable characters) rather than verified authenticated user principals.
- **Live Gemini API not verified**: Only mock mode and stubbed Gemini SDK tests have been verified; live Gemini API behavior under real network conditions has not been tested in this milestone.
- **Advisory-only human approval (by design)**: Approving a recommendation records an immutable audit decision and does not execute commands, restarts, or external remediation workflows.
- **Single latest investigation report per incident**: SQLite stores one canonical `investigation_reports` row per `incident_id` (`UNIQUE` foreign key) and increments `attempt_count` on explicit re-runs rather than archiving every previous report version. Historical review records retain their original `investigation_attempt` and immutable recommendation text snapshot.
- **Synthetic monitoring testbed**: Service telemetry is locally simulated for controlled testing and does not yet pull from external monitoring agents.

### Sensible Future Improvements
- Integrate OpenTelemetry / Prometheus / cloud log collectors to ingest live production telemetry.
- Add OIDC/OAuth2 authentication and role-based approval policies (e.g., two-person approval for `critical` incidents).
- Archive multi-version investigation reports so engineers can compare how hypotheses evolve as new telemetry arrives.
- Connect approved decisions to reviewed external workflows (Jira tickets, Slack incident channels, or gated CI/CD pipelines).

---

## Supporting Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Deep technical architecture, SQLite schema constraints, evidence grounding, concurrency controls, and Windows launcher internals.
- [docs/API.md](docs/API.md) — Detailed REST API contract, sample payloads, validation rules, error status table, and PowerShell curl examples.
- [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) — 3–5 minute live hackathon demo script, talking points, recovery checklist, and judge Q&A preparation.
- [backend/README.md](backend/README.md) — Backend-specific setup, server lifecycle commands, and monitoring rules.
- [frontend/README.md](frontend/README.md) — Frontend development structure and Vitest workflow.

---

## Closing Statement

Software incidents demand speed, clarity, and restraint. TrinetraAI shows how AI can accelerate root-cause investigation without becoming an unaccountable black box—combining structured incident tracking, evidence-grounded hypotheses, honest uncertainty reporting, and an immutable human-in-the-loop review trail so engineers move reliably from raw incident signals to accountable human decisions.
