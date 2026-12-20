# FloodShield AI

**AI-Powered Disaster Response Coordination System** *(Demonstration Platform)*

FloodShield AI is a secure, dual-portal disaster response coordination platform built with **FastAPI**, **Streamlit**, **SQLite**, **Plotly**, **optional Groq LLM**, and Pakistan's **2022–2025 historical flood datasets** (CSV & GeoPackage).

> **Important Disclaimer:** FloodShield AI is a demonstration platform. Submitting a report or approving simulated allocations does **not** dispatch real-world rescue teams. For life-threatening emergencies in Pakistan, call **Rescue 1122** immediately.

---

## Dual-Portal Experience

| Portal | Audience | Key Capabilities |
| :--- | :--- | :--- |
| **Public Citizen Portal** | Citizens | Home & safety guide, validated Emergency Report form with duplicate protection, one-time Private Tracking Token receipt, and token-verified **Track My Report** page showing only citizen-safe updates. |
| **Admin Operations Center** | Authorized Staff (RBAC) | Operations Overview dashboard, Incident Management (search/filter/workflow/notes/history), Multi-Agent AI Coordination (Intake → Triage → Clustering → Resources → Human Approval → Verification → Replanning + optional Groq brief), Resource Coordination (8 categories, Simulated vs Verified), Verification & Replanning, Historical Flood Intelligence (interactive `EPSG:4326` maps), Audit Log, and User Management. |

---

## Quick Start (Local Windows / Python 3.11)

```powershell
# 1. Copy environment template (never commit .env!)
Copy-Item .env.example .env

# 2. Install backend & frontend dependencies into .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.venv\Scripts\python.exe -m pip install -r frontend\requirements.txt

# 3. Provision your first Super Admin (interactive, no default credentials)
.venv\Scripts\python.exe -m backend.scripts.create_admin

# 4. Start FastAPI backend (Terminal 1)
.venv\Scripts\uvicorn.exe backend.main:app --reload

# 5. Start Streamlit frontend (Terminal 2)
.venv\Scripts\streamlit.exe run frontend/app.py
```

- **Public Citizen Portal:** `http://localhost:8501`
- **Admin Operations Center Login:** `http://localhost:8501/?portal=admin` (or click **Authorized Staff Login** in the footer)
- **API Docs (dev only):** `http://127.0.0.1:8000/docs` *(disabled automatically when `APP_ENV=production`)*

---

## Environment Variables (`.env`)

| Variable | Description | Default |
| :--- | :--- | :--- |
| `APP_ENV` | `development` or `production` (hides `/docs` in production) | `development` |
| `FLOODSHIELD_API_URL` | Backend URL used by Streamlit | `http://127.0.0.1:8000` |
| `FLOODSHIELD_DB_PATH` | Optional custom SQLite database file path | `backend/database/floodshield.db` |
| `CORS_ORIGINS` | Comma-separated allowed origins | `http://localhost:8501,http://127.0.0.1:8501` |
| `SESSION_TTL_MINUTES` | Admin session expiration (minutes) | `480` |
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | Failed attempts allowed per window | `5` |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | Rate-limit rolling window (seconds) | `900` |
| `GROQ_API_KEY` | Optional free key from [console.groq.com/keys](https://console.groq.com/keys) for advisory summaries | *(unset → deterministic fallback)* |
| `GROQ_MODEL` | Groq chat model name | `llama-3.1-8b-instant` |

---

## Automated Testing

```powershell
.venv\Scripts\pytest.exe -v
```

Covers **30 automated tests** across:
- Citizen privacy, validation, idempotency duplicate prevention, and token-verified tracking
- Authentication, Argon2id hashing, login rate limiting, logout revocation, session expiry, and RBAC
- Route-by-route security audit (every non-public route enforces `401`)
- Incident search/filtering, `Resolved` verification gate, private vs. public updates, and history
- Simulated resource inventory CRUD, shortage detection, mandatory human approval, and atomic stock deduction
- Multi-check verification history & replanning next-step recommendations
- Historical flood CSV/GeoPackage endpoints (`160` districts, `577` tehsils, `EPSG:4326` GeoJSON)
- Multi-agent pipeline orchestration & Groq safety boundary (LLM cannot override deterministic priority)
- Database persistence across restarts & hardcoded-secret scan

---

## Deployment

### Docker Compose
```powershell
docker compose up --build
```

### Render
Use the included [render.yaml](render.yaml) blueprint and configure `GROQ_API_KEY`, `CORS_ORIGINS`, and `FLOODSHIELD_API_URL` as secret environment variables in the Render dashboard.

---

## Recommended Hackathon Demo Flow

1. **Citizen Portal (`localhost:8501`)** — Show calm, simple UI with Rescue 1122 helpline and zero exposure of internal stats. Submit a trapped-family report and save the **Reference Number + Private Tracking Token**.
2. **Track My Report** — Show lookup succeeds with both values (and fails uniformly with a wrong token).
3. **Admin Login (`?portal=admin`)** — Sign in with your `super_admin` account; highlight Argon2id, RBAC, and server-side protection.
4. **Operations Overview** — Walk through live KPIs, distribution charts, simulated resource readiness, verification coverage, and AI activity.
5. **AI Coordination** — Run the full multi-agent pipeline (`Intake → Triage → Clustering → Resource Agent → Human Approval Gate`). Show optional Groq brief and explain why LLM text can never override deterministic priority or auto-merge clusters.
6. **Resource Approval Queue** — Approve a simulated allocation and show atomic stock deduction.
7. **Verification & Replanning** — Submit partial verification, run Replanning Agent to see pending tasks, then complete 4/4 checks to unlock `Resolved`.
8. **Historical Flood Intelligence** — Show the interactive Pakistan `EPSG:4326` choropleth map (2022–2025 districts & tehsils) with honest cloud-cover/non-predictive disclaimers.

---

## Documentation

- [Product Requirements Document (PRD)](docs/PRD.md)
- [Architecture & Security Specification](docs/architecture.md)
- [Environment Template](.env.example)

---

## Development Roadmap

- [x] **Phase 1:** Repository inspection and architecture review
- [x] **Phase 2:** Secure authentication and separation of public and admin portals
- [x] **Phase 3:** Full incident management
- [x] **Phase 4:** Resource coordination
- [x] **Phase 5:** Verification and replanning interfaces
- [x] **Phase 6:** Historical flood intelligence and interactive mapping
- [x] **Phase 7:** Multi-agent AI orchestration and Groq integration
- [x] **Phase 8:** Professional UI/UX refinement
- [x] **Phase 9:** Testing, security review and deployment preparation
