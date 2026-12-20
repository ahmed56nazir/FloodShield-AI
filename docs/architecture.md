# FloodShield AI — Architecture & Security Specification

> **Status:** All 9 Phases Complete (v2.0.0)

## 1. System Architecture

```mermaid
flowchart LR
    Citizen["Public Citizen Portal (Streamlit)"] -->|"POST /api/public/reports\nPOST /api/public/track"| PublicAPI["Public FastAPI Router"]
    Admin["Admin Operations Center (Streamlit)"] -->|"POST /api/auth/login\nBearer Session Token"| Auth["Auth & RBAC Layer\n(Argon2id + SHA-256 Sessions)"]
    Auth --> Incidents["Incident Management\n(/api/incidents/*)"]
    Auth --> Agents["Multi-Agent Orchestrator\n(/api/agents/*)"]
    Auth --> Resources["Resource Coordination\n(/api/resources/*)"]
    Auth --> Flood["Historical Intelligence\n(/api/flood/*)"]
    PublicAPI --> DB[("SQLite (WAL Mode)\nSchema v4")]
    Incidents --> DB
    Agents --> DB
    Agents -.->|"Optional Advisory Only"| Groq["Groq REST API\n(GROQ_API_KEY)"]
    Resources --> DB
    Flood --> RawData["Historical CSV & GPKG\n(2022–2025, EPSG:4326)"]
```

## 2. Multi-Agent Coordination Workflow

```mermaid
flowchart LR
    A["Citizen Report"] --> B["Intake Agent\n(Deterministic)"]
    B --> C["Triage Agent\n(Deterministic Priority)"]
    C --> D["Incident Clustering\n(Never Auto-Merged)"]
    D --> E["Resource Agent\n(Shortage Analysis)"]
    E --> F{"Human Approval Gate\n(Mandatory)"}
    F -->|"Approve / Reject"| G["Verification Agent\n(4 Checks + Simulated Label)"]
    G --> H["Replanning Agent\n(Pending Tasks & Next Steps)"]
    C -.->|"Sanitized Snapshot"| I["Optional Groq LLM Brief\n(Cannot Override Priority)"]
```

## 3. Roles & Permissions (RBAC)

| Permission | Super Admin | Disaster Admin | Response Coordinator | Read-Only Analyst |
| :--- | :---: | :---: | :---: | :---: |
| View Dashboard / Incidents / Resources / Historical | Yes | Yes | Yes | Yes |
| Run Triage & AI Pipeline | Yes | Yes | Yes | No |
| Update Status / Add Notes & Public Updates | Yes | Yes | Yes | No |
| Recommend Resources | Yes | Yes | Yes | No |
| Manage Inventory & Approve Allocations | Yes | Yes | No | No |
| Record Verification & Run Replanning | Yes | Yes | Yes | No |
| View Security Audit Logs | Yes | Yes | No | No |
| Manage Staff User Accounts | Yes | No | No | No |

## 4. Database Schema (`SCHEMA_VERSION = 4`)

Additive, idempotent SQLite migrations preserving legacy `INC-0001`–`INC-0008`:
- `incidents` — canonical incident JSON records (updated via `ON CONFLICT DO UPDATE`, preserving FK children).
- `schema_meta` — current migration version.
- `users` — staff accounts with Argon2id hashes and role constraints.
- `sessions` — SHA-256 hashed opaque session tokens with TTL expiry and revocation.
- `login_attempts` — DB-backed login rate-limiting ledger.
- `incident_tracking` — SHA-256 hashed private citizen tracking tokens.
- `idempotency_keys` — duplicate submission prevention.
- `public_updates` — citizen-facing updates (strictly separated from internal notes).
- `internal_notes` — staff-only confidential notes.
- `incident_history` — attributed status & workflow audit trail.
- `audit_logs` — authentication and operational security events.
- `resources` — inventory across 8 categories tagged `Simulated` vs. `Verified`.
- `resource_allocations` — recommendations, shortages, approval state, and simulated milestones.
- `verification_records` — chronological verification checklist history.

## 5. Key API Endpoints

- **Health:** `GET /`, `GET /health`
- **Public Citizen (no admin data):** `POST /api/public/reports`, `POST /api/public/track`
- **Auth & Users:** `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `GET/POST /api/auth/users`, `PATCH /api/auth/users/{user_id}`
- **Incidents:** `GET/POST /api/incidents/`, `GET /api/incidents/{id}`, `PATCH /api/incidents/{id}/status`, `POST /api/incidents/{id}/notes`, `POST /api/incidents/{id}/public-updates`, `GET /api/incidents/{id}/history`, `GET /api/incidents/audit-logs`, `POST /api/incidents/{id}/triage`, `POST /api/incidents/{id}/resources`, `POST /api/incidents/{id}/verify`, `GET /api/incidents/{id}/verifications`, `POST /api/incidents/{id}/replan`
- **Resources:** `GET/POST /api/resources/`, `PATCH /api/resources/{id}`, `POST /api/resources/recommend/{incident_id}`, `GET /api/resources/allocations`, `POST /api/resources/allocations/{id}/review`, `PATCH /api/resources/allocations/{id}/milestone`
- **Historical Floods:** `GET /api/flood/summary`, `trends`, `provinces`, `districts`, `top-districts`, `tehsils`, `dictionary`, `geojson`
- **Multi-Agent AI:** `GET /api/agents/status`, `GET /api/agents/clusters`, `POST /api/agents/orchestrate/{incident_id}`

## 6. Security Controls Summary
- Backend-enforced authentication on every administrative endpoint (zero frontend-only auth).
- Argon2id password hashing with timing-equalized dummy verification.
- SHA-256 hashed session & citizen tracking tokens (`hmac.compare_digest`).
- Login rate limiting (`429 Too Many Requests`).
- Uniform `404` responses on invalid citizen tracking tokens to prevent enumeration.
- Security HTTP headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control`).
- OpenAPI `/docs`, `/redoc`, and `/openapi.json` automatically disabled when `APP_ENV=production`.
- Global exception handler prevents leaking tracebacks or database internals.
