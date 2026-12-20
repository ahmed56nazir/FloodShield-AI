# FloodShield AI — Product Requirements Document (PRD)

## 1. Purpose
FloodShield AI is a secure, demonstration-grade **AI-Powered Disaster Response Coordination System** designed for Pakistan's flood-response context. It combines citizen emergency reporting, transparent deterministic triage, human-in-the-loop multi-agent coordination, simulated resource tracking, response verification, and historical satellite flood intelligence (2022–2025).

## 2. Target Users & Dual-Portal Separation

### Public / Citizen Portal
- **Ordinary citizens** submitting emergency reports and tracking only their own case.
- Zero visibility into system totals, other citizens' reports, triage scores, inventory, staff notes, logs, or backend internals.
- Features:
  1. **Home** — clear platform explanation, 3-step guide, flood safety guidance, Rescue 1122 helpline banner, and demonstration disclaimer.
  2. **Report an Emergency** — validated form with server-side idempotency to prevent duplicates, returning a Reference Number and one-time Private Tracking Token.
  3. **Track My Report** — requires both Reference Number and Private Tracking Token; displays only citizen-safe status, progress, and published public updates.

### Admin Operations Center
- **Authorized personnel** authenticated via backend Argon2id + Bearer session tokens with Role-Based Access Control (RBAC):
  - `super_admin` — full system, including staff user management.
  - `disaster_admin` — incidents, triage, AI pipeline, resources, approvals, verification, replanning, historical analytics, audit logs.
  - `response_coordinator` — incidents, triage, AI pipeline, resource recommendations, verification, replanning, notes/updates, historical analytics.
  - `readonly_analyst` — read-only dashboard, incidents, resources, and historical analytics.

## 3. Core Functional Modules
1. **Incident Management**: Search, multi-field filters, workflow statuses (`Received` → `Resolved` gated on verification), confidential internal notes vs. citizen-visible updates, and attributed history.
2. **Multi-Agent AI Coordination**:
   - `Intake Agent` → `Triage Agent` → `Incident Clustering` (non-merging) → `Resource Agent` → **Mandatory Human Approval Gate** → `Verification Agent` → `Replanning Agent` + optional advisory `Groq LLM` summary.
3. **Resource Coordination**: 8 categories across districts, clearly labelled `Simulated` vs. `Verified`, shortage detection, atomic deduction upon human approval, and simulated milestones.
4. **Verification & Replanning**: 4-check response verification, chronological history, outstanding requirements, and structured next-step recommendations requiring approval.
5. **Historical Flood Intelligence (2022–2025)**: District (160) & Tehsil (577) CSV analytics, yearly trends, hotspots, interactive `EPSG:4326` GeoPackage choropleth maps, variable dictionary, and explicit cloud-cover/non-predictive disclaimers.

## 4. Safety & Non-Claims
- Demonstration system only — never claims real-world rescue dispatch.
- Deterministic rules control all safety-critical triage scores and approval gates; LLM text cannot override them.
- Historical satellite data is never presented as live flood alerts or predictive risk.
