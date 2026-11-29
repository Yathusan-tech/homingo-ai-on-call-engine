# Homingo — AI On-Call Engineer Frontend Dashboard

Modern dark-theme operational incident dashboard built with **React 19 + Vite + TypeScript** for **Homingo Hack Days (Problem Statement B3 — The AI On-Call Engineer)**.

---

## 1. Architecture & Sections

```text
frontend/
├── src/
│   ├── App.tsx                         # Shell layout, sidebar navigation, API state & error banners
│   ├── main.tsx                        # React root entrypoint
│   ├── components/
│   │   ├── OverviewSection.tsx         # System posture, active/critical KPIs, service & incident summaries
│   │   ├── IncidentsSection.tsx        # Incident table, severity/status/service filters, detail & PATCH status
│   │   ├── MonitoringSection.tsx       # Latency/CPU/Memory charts, logs, and controlled testbed simulator
│   │   ├── InvestigationSection.tsx    # Trigger/re-run AI investigations and render persisted reports
│   │   ├── HumanReviewSection.tsx      # Advisory human-review gate with persistent SQLite audit trail
│   │   └── StatusBadges.tsx            # Reusable severity, lifecycle status, and health badges
│   ├── services/
│   │   └── api.ts                      # Centralized typed FastAPI client (`VITE_API_BASE_URL`)
│   ├── styles/
│   │   └── dashboard.css               # Responsive dark-theme design system
│   ├── types/
│   │   └── api.ts                      # TypeScript contracts matching FastAPI & `ai_engine` schemas
│   └── test/
│       ├── setup.ts                    # Vitest + Testing Library setup
│       └── dashboard.test.tsx          # Automated UI & API-failure tests
├── .env.example                        # Configurable API base URL (`http://127.0.0.1:8000`)
├── package.json
└── vite.config.ts                      # Configured on `http://127.0.0.1:5173` (matches backend CORS)
```

---

## 2. Setup & Local Development (Windows PowerShell)

### Prerequisites
- **Node.js 18+** (tested on Node `v24.21.0`)
- FastAPI backend running on `http://127.0.0.1:8000` (or launch everything automatically via `run_homingo.bat` in the repository root)

### Install Dependencies
```powershell
cd frontend
npm.cmd install
```

### Environment Configuration (Optional)
By default, the frontend connects to `http://127.0.0.1:8000`. To point to another backend URL, copy `.env.example` to `.env.local`:
```powershell
Copy-Item .env.example .env.local
```

### Start Development Server
```powershell
npm.cmd run dev
```
Opens on **`http://127.0.0.1:5173`** (`strictPort: true`).

### Production Build & Unit Tests
```powershell
# TypeScript typecheck + Vite production bundle
npm.cmd run build

# Run Vitest unit & integration test suite
npm.cmd test
```
