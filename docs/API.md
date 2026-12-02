# TrinetraAI — REST API Reference

Base URL (local default): `http://127.0.0.1:8000`
Interactive Swagger UI: `http://127.0.0.1:8000/docs`

---

## 1. Health Endpoints

### `GET /health` and `GET /api/v1/health`

Returns backend health, live SQLite connectivity (`SELECT 1`), and `ai_engine` availability.

**Response (`200 OK`)**
```json
{
  "status": "healthy",
  "service": "AI On-Call Engineer Backend API",
  "version": "0.2.0",
  "database": "connected",
  "ai_engine_ready": true,
  "monitoring_mode": "synthetic",
  "timestamp": "2026-11-29T13:35:00Z"
}
```

---

## 2. Incident Endpoints

### `GET /api/v1/incidents`
Lists persisted incidents newest-first. Optional query params: `service`, `status` (`detected|investigating|resolved|dismissed`), `severity` (`low|medium|high|critical`).

### `GET /api/v1/incidents/{incident_id}`
Retrieves a single incident (`200 OK`, `404 Not Found`, or `422 Unprocessable Content` for invalid ID format).

### `POST /api/v1/incidents`
Creates a new incident in SQLite (`201 Created`, `409 Conflict` if explicit `incident_id` exists, `422` on validation failure, `500` on persistence error). Does **not** auto-run an AI investigation.

Metric validation rules (`422` on violation):
- Metric keys are whitespace-trimmed and must be non-empty (duplicate keys after trimming are rejected).
- Metric values must be finite non-negative numbers (booleans rejected).
- `error_rate` must be within `0.0`–`1.0`; `cpu_usage_percent` and `memory_usage_percent` must be within `0.0`–`100.0`.

**Request Example**
```json
{
  "service": "payment-api",
  "severity": "critical",
  "description": "Database connection pool exhausted on checkout.",
  "logs": [
    "Database connection failed",
    "Request returned HTTP 500"
  ],
  "metrics": {
    "error_rate": 0.45,
    "response_time_ms": 3200
  }
}
```

### `PATCH /api/v1/incidents/{incident_id}/status`
Updates incident lifecycle status (`200 OK`, `404 Not Found`, `409 Conflict`, `422`, `500`). Returns `409 Conflict` if reopening a `resolved` or `dismissed` monitoring incident to `detected` or `investigating` conflicts with another already-active incident for the same `condition_key`.

**Request Example**
```json
{
  "status": "resolved"
}
```

---

## 3. AI Investigation Endpoints

### `POST /api/v1/incidents/{incident_id}/investigate`
Runs `ai_engine.investigate_incident()` off FastAPI's event loop (`asyncio.to_thread`), validates schema and evidence grounding, upserts into `investigation_reports`, advances `detected` incidents to `investigating`, and returns the persisted report.

**Response (`200 OK`)**
```json
{
  "investigation_id": 1,
  "incident_id": "INC-858781D0",
  "incident_summary": "[MOCK INVESTIGATION] Service 'payment-api' experienced a critical-severity incident characterized by observed log errors and degraded service metrics.",
  "likely_root_cause": "Database connectivity failure in service 'payment-api', causing downstream request failures and elevated latency.",
  "confidence": {
    "score": 0.85,
    "level": "high",
    "rationale": "Direct correlation between explicit database connection failure logs, HTTP 500 responses, and elevated error rate / response time metrics."
  },
  "supporting_evidence": [
    {
      "source_type": "log",
      "reference": "Database connection failed",
      "explanation": "Observed application log entry in service 'payment-api'."
    }
  ],
  "recommended_actions": [
    {
      "action": "Verify database instance health, reachability, and active connection count from the infrastructure monitoring console.",
      "priority": "immediate",
      "safety_note": "Read-only verification check; do not restart database without DBA review."
    }
  ],
  "recommendation_ids": [
    "REC-00-A04DBA5F847B"
  ],
  "uncertainty": "The supplied evidence confirms a database connection failure from the application's perspective, but does not reveal whether the underlying cause is database instance downtime, connection pool exhaustion, network/firewall changes, or expired credentials.",
  "investigation_status": "completed",
  "is_mock": true,
  "attempt_count": 1,
  "created_at": "2026-11-29T13:19:43Z",
  "updated_at": "2026-11-29T13:19:43Z"
}
```

### `GET /api/v1/incidents/{incident_id}/investigation`
Returns the persisted report (`200 OK`) or `404 Not Found` if the incident or investigation does not exist.

---

## 4. Human-in-the-Loop Review Endpoints

All review endpoints are **advisory only**: recording a decision never executes commands, restarts services, or mutates `investigation_reports`.

### `POST /api/v1/incidents/{incident_id}/investigation/reviews`
Appends an immutable decision row to `human_review_decisions`.

**Validation Rules**
- Parent incident and investigation must exist (`404` otherwise).
- At least one of `recommendation_index` (`>= 0`) or `recommendation_id` must be provided; if both are supplied, they must match (`422` otherwise).
- `recommendation_id` must belong to this incident's current investigation (`422` for cross-incident or fabricated IDs).
- `decision` must be exact lowercase `"approved"` or `"rejected"` (`422` otherwise).
- `reviewer` must be 2–80 printable characters without control characters (`422` otherwise).
- `notes` is optional, max 1000 characters (`422` otherwise).

**Request Example**
```json
{
  "recommendation_index": 0,
  "recommendation_id": "REC-00-A04DBA5F847B",
  "decision": "approved",
  "reviewer": "oncall-sre",
  "notes": "Verified DB console metrics manually; safe read-only check."
}
```

**Response (`201 Created`)**
```json
{
  "review_id": "REV-46D7CA2BA036",
  "incident_id": "INC-858781D0",
  "investigation_report_id": 1,
  "investigation_attempt": 1,
  "recommendation_index": 0,
  "recommendation_id": "REC-00-A04DBA5F847B",
  "recommendation_text": "Verify database instance health, reachability, and active connection count from the infrastructure monitoring console.",
  "recommendation_priority": "immediate",
  "recommendation_safety_note": "Read-only verification check; do not restart database without DBA review.",
  "decision": "approved",
  "reviewer": "oncall-sre",
  "notes": "Verified DB console metrics manually; safe read-only check.",
  "created_at": "2026-11-29T13:36:15Z",
  "remediation_executed": false
}
```

### `GET /api/v1/incidents/{incident_id}/investigation/reviews`
Returns `total_reviews`, newest-first `reviews` (full append-only audit log), `latest_decisions` (map of `recommendation_id -> latest HumanReviewResponse`), and `advisory_only: true`.

### `GET /api/v1/incidents/{incident_id}/investigation/reviews/{review_id}`
Returns one specific `HumanReviewResponse`. Returns `404 Not Found` if `review_id` does not exist or belongs to a different incident.

---

## 5. Monitoring Endpoints

- `GET /api/v1/monitoring/metrics?evaluate_rules=true` — Collects synthetic snapshots for `auth-service`, `payment-api`, and `order-worker` (`is_synthetic: true`) and creates deduplicated incidents on rule breach.
- `GET /api/v1/monitoring/services` — Returns health summaries and `active_incident_count` per service.
- `POST /api/v1/monitoring/simulate?evaluate_rules=true` — Updates synthetic telemetry for a test service (`service`, `health_status`, `error_rate`, `response_time_ms`, `cpu_usage_percent`, `memory_usage_percent`, `recent_logs`). When `recent_logs` is provided, empty arrays or blank/whitespace-only entries are rejected with `422`.

---

## 6. Error Status Code Summary

| HTTP Code | Meaning in TrinetraAI |
|---:|---|
| `404` | Missing incident, missing investigation report, missing review ID, or cross-incident review lookup |
| `409` | Duplicate explicit `incident_id` on create, reopening a resolved/dismissed incident that conflicts with an active monitoring `condition_key`, or overlapping concurrent `POST .../investigate` on the same incident |
| `422` | Invalid ID format, invalid request body, invalid metric keys/bounds, blank `recent_logs` on `/simulate`, invalid `decision`/`reviewer`/`notes`, or out-of-range / cross-incident recommendation reference |
| `500` | SQLite read or write persistence error (database session rolled back cleanly) |
| `502` | LLM provider failure, authentication failure (sanitized without leaking keys), or ungrounded/invalid LLM report |
| `503` | `LLM_PROVIDER=gemini` selected without a valid `GEMINI_API_KEY` |
| `504` | Upstream LLM provider call exceeded `LLM_TIMEOUT_SECONDS` |

---

## 7. Quick PowerShell Verification Commands

```powershell
# Health check
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health

# Create an incident
$inc = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/incidents -ContentType "application/json" -Body '{"service":"payment-api","severity":"critical","description":"DB pool exhausted","logs":["Database connection failed","Request returned HTTP 500"],"metrics":{"error_rate":0.45,"response_time_ms":3200}}'

# Run mock AI investigation
$rep = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/incidents/$($inc.incident_id)/investigate"

# Approve recommendation #0
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/incidents/$($inc.incident_id)/investigation/reviews" -ContentType "application/json" -Body (@{recommendation_index=0; recommendation_id=$rep.recommendation_ids[0]; decision="approved"; reviewer="oncall-sre"; notes="Verified manually"} | ConvertTo-Json)

# Read audit history
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/incidents/$($inc.incident_id)/investigation/reviews"
```
