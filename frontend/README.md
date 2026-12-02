# TrinetraAI — AI On-Call Engineer Frontend Dashboard

Operational incident dashboard built with **React 19 + TypeScript 5.7 + Vite 6 + Tailwind CSS v4 + Apache ECharts 6** (with **Dark and Light theme** support) for **Hack Days 2026 (Challenge B3 — The AI On-Call Engineer)**.

---

## 1. Architecture & Sections

```text
frontend/
├── src/
│   ├── App.tsx                         # Shell layout, sidebar navigation, theme toggle, API state & banners
│   ├── main.tsx                        # React root entrypoint wrapped with ThemeProvider
│   ├── components/
│   │   ├── EChart.tsx                  # Theme-aware Apache ECharts wrapper with ResizeObserver cleanup
│   │   ├── MotionPrimitives.tsx        # Reusable motion/animation UI primitives (counters, rings, cards)
│   │   ├── OverviewSection.tsx         # System posture, active/critical KPIs, ECharts charts & summaries
│   │   ├── IncidentsSection.tsx        # Incident table, severity/status/service filters, detail & PATCH status
│   │   ├── MonitoringSection.tsx       # Latency/CPU/Memory ECharts & gauges, logs, and anomaly simulator
│   │   ├── InvestigationSection.tsx    # Trigger/re-run AI investigations and render persisted reports
│   │   ├── HumanReviewSection.tsx      # Advisory human-review gate with persistent SQLite audit trail
│   │   └── StatusBadges.tsx            # Reusable severity, lifecycle status, and health badges
│   ├── context/
│   │   └── ThemeContext.tsx            # Persistent Dark/Light theme state (toggles `dark` class on `<html>`)
│   ├── services/
│   │   └── api.ts                      # Centralized typed FastAPI client (`VITE_API_BASE_URL`)
│   ├── styles/
│   │   ├── trinetra.css                # Tailwind CSS v4 import, Dark/Light design tokens & motion rules
│   │   └── dashboard.css               # Legacy/fallback layout styles
│   ├── types/
│   │   └── api.ts                      # TypeScript contracts matching FastAPI & `ai_engine` schemas
│   └── test/
│       ├── setup.ts                    # Vitest + Testing Library setup
│       ├── dashboard.test.tsx          # Automated UI workflow, state & API-failure tests
│       └── echart.test.tsx             # ECharts resize & disposal regression tests
├── .env.example                        # Configurable API base URL (`http://127.0.0.1:8000`)
├── package.json
├── package-lock.json
└── vite.config.ts                      # Configured on `http://127.0.0.1:5173` (matches backend CORS)
```

---

## 2. Setup & Local Development (Windows PowerShell)

### Prerequisites
- **Node.js 18+** (verified on Node `v24.21.0`, npm `11.19.0`)
- FastAPI backend running on `http://127.0.0.1:8000` (or launch both servers automatically via `run_homingo.bat` in the repository root)

### Install Locked Dependencies
Use `npm ci` to synchronize `frontend/node_modules` cleanly with `frontend/package-lock.json` (required for `@tailwindcss/vite`, `tailwindcss`, `echarts`, and `vite`):
```powershell
cd frontend
npm.cmd ci
```
*(Or from the repository root: `npm.cmd ci --prefix frontend`)*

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

### Production Build & Automated Tests
```powershell
# TypeScript typecheck + Vite production bundle
npm.cmd run build

# Run Vitest unit & integration test suite
npm.cmd test
```
