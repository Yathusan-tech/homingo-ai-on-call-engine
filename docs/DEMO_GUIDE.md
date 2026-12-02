# TrinetraAI — Hackathon Live Demo Guide (3–5 Minutes)

A repeatable presenter script for demonstrating **TrinetraAI (Hack Days 2026 — Challenge B3: The AI On-Call Engineer)** offline in `mock` mode.

---

## Pre-Demo Checklist (2 Minutes Before Presenting)

1. Confirm no `.env` override sets `LLM_PROVIDER=gemini` unless you intentionally plan to demo with a live key (default `mock` mode needs no internet or API key).
2. If running on a fresh checkout or after pulling frontend updates, synchronize locked frontend dependencies once (`npm.cmd ci --prefix frontend`).
3. Double-click **`run_homingo.bat`** (Windows launcher script; retains the `homingo` filename for compatibility) or the Desktop shortcut.
4. Verify the browser opens `http://127.0.0.1:5173` and the sidebar pill reads **Backend Connected** (`http://127.0.0.1:8000`).
5. Optional quick health check from PowerShell:
   ```powershell
   .\.venv\Scripts\python.exe homingo_launcher.py status
   ```

---

## Live Presenter Flow (~4 Minutes)

### Minute 1 — Context, Overview, and Monitoring
- **Open `Overview`**: Point out the live backend connection (`AI Engine & SQLite` card showing `SQLite: connected` and `AI Engine: Ready`), active/critical KPIs, interactive ECharts incident breakdown visualizations, monitored services, and the **Dark / Light theme toggle** in the header.
- **Open `Monitoring`**: Explain that TrinetraAI monitors controlled synthetic services (`auth-service`, `payment-api`, `order-worker`) with interactive ECharts latency/CPU/memory charts, threshold rules (error rate >= 10%, latency >= 1500 ms, CPU/memory >= 90%, or `unavailable`), and active-condition deduplication so monitoring loops do not spam duplicate incidents.
- **Trigger an anomaly**: Click **Simulate Anomaly** → choose `payment-api`, `degraded`, Error Rate `0.35`, Latency `2400`, log `Database connection failed` → click **Apply Synthetic State & Evaluate Rules**. Point out the newly detected incident banner. *(Alternatively, create an incident manually in `Incidents` -> `Report Incident`.)*

### Minute 2 — Incident Details & Evidence-Grounded AI Investigation
- **Open `Incidents`**: Click the newly detected incident to inspect its persisted logs, metrics, and `detected` status.
- **Click `Investigate with AI`**: Highlight that TrinetraAI never fabricates AI output—before running an investigation, the API returns HTTP `404` and the UI displays *"No AI Investigation Report Persisted Yet"*.
- **Click `Run AI Investigation`**: Walk judges through the structured report:
  - **Mock LLM Provider** badge + **Attempt #1** (transparent demo mode).
  - **Likely Root Cause Hypothesis** derived from the database connection logs and degraded metrics.
  - **Confidence (`85% HIGH`)** with explicit rationale.
  - **Grounded Supporting Evidence**: Every cited log and metric is verified against the original incident payload to block hallucinations.
  - **Uncertainty & Open Questions**: Explicitly states what cannot be determined from application logs alone (e.g., DB outage vs. pool exhaustion vs. firewall change).
  - **Advisory Recommended Actions**: Prioritized steps (`immediate`, `short_term`, `follow_up`), each paired with a `safety_note`.

### Minute 3 — Human-in-the-Loop Safety Gate & Audit Persistence
- **Click `Review Recommendations`** (or open **`Human Review`**).
- Highlight the **Advisory Decision Audit Only — No Automatic Remediation** banner: *TrinetraAI never executes shell commands or restarts infrastructure automatically.*
- Enter Reviewer Label: `oncall-sre`.
- **Approve Recommendation #1**: Click **Approve** → point out the explicit pre-submission confirmation panel reminding the engineer that confirming records an audit decision only → enter note `Verified DB console metrics manually; safe read-only check.` → click **Confirm Approval (Record Only)**.
- **Reject Recommendation #2**: Click **Reject** → enter note `Deferring config rollback until DBA finishes pool review.` → click **Confirm Rejection (Record Only)**.
- Point out the distinct **Approved**, **Rejected**, and **Pending Review** badges and the **Immutable Review Audit Trail** (`REV-...` IDs + UTC timestamps).

### Minute 4 — Reload Persistence Proof & Clean Teardown
- **Refresh the browser (`F5`)**:
  - Open **Incidents**: Incident status automatically advanced to `investigating` and survived reload.
  - Open **AI Investigation**: Persisted report loads directly from SQLite (`Attempt #1`).
  - Open **Human Review**: Both **Approved** and **Rejected** decisions and the full append-only audit trail remain intact.
- *(After Q&A)* Double-click **`stop_homingo.bat`** to show clean shutdown of both services.

---

## Likely Judge Questions & Honest Answers

- **Q: Does approving an action automatically run a fix on the server?**
  **A:** No, by design. Approval records an immutable human decision (`remediation_executed: false`) in SQLite and leaves the original AI recommendation untouched. Preventing unreviewed AI execution is a core safety principle of TrinetraAI.
- **Q: How do you stop the AI from hallucinating logs or metrics?**
  **A:** `ai_engine` enforces strict Pydantic output schemas, verifies `incident_id` equality, checks that every cited log or metric actually exists in the supplied input, and rejects ungrounded reports (`HTTP 502`) before anything is written to SQLite.
- **Q: How do you handle prompt injection inside application logs?**
  **A:** Untrusted log lines and dynamic metric keys are wrapped in delimited XML sections, case-insensitive delimiter tags are escaped, and injection phrases trigger a defensive security notice in the system prompt.
- **Q: Can it run with a real LLM instead of mock mode?**
  **A:** Yes. `GeminiLLMClient` is implemented using the official `google-genai` SDK and configured via `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`. We use deterministic mock mode for offline demos and automated tests (with stubbed SDK tests for Gemini), and we clearly label mock reports in the UI.
- **Q: What happens if a reviewer changes their mind after approving an action?**
  **A:** The `human_review_decisions` table is append-only. Recording a later rejection inserts a new immutable audit record and updates the latest status badge to `Rejected` while preserving the original approval in the audit trail.

---

## Quick Troubleshooting

- **Launcher reports missing frontend dependencies (`@tailwindcss/vite`, `tailwindcss`, `echarts`, `vite`)**: Run `npm.cmd ci --prefix frontend` from the repository root, then re-run `run_homingo.bat`.
- **Dashboard shows Backend Offline**: Run `.\.venv\Scripts\python.exe homingo_launcher.py status` or `.\.venv\Scripts\python.exe backend\run_server.py logs`.
- **Port 8000 or 5173 busy**: Run `stop_homingo.bat` first, then `run_homingo.bat`.
- **Reset demo data to a clean slate**: Stop TrinetraAI with `stop_homingo.bat`, delete `backend\data\oncall_backend.db`, and start again with `run_homingo.bat` (the empty SQLite schema initializes automatically).
