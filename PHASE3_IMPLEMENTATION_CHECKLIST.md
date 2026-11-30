# Phase 3 — Frontend/Backend Integration Checklist

**Repository:** `E:\financial-filing-auditor`
**Base HEAD:** `980b000` (Phase 2 complete)
**Scope:** Phase 3 only. Phase 4/5 working-tree changes are preserved untouched.

## Safety gate

- [x] Confirmed repository path and branch (`main`)
- [x] `git status` inspected; later-phase files identified
- [x] Existing Phase 1/2/3 code read (routes, schemas, deps, services, frontend)
- [x] Baseline frontend production build passes
- [x] Phase 3-only checklist written

## A. API integration

- [x] Replace hard-coded `http://localhost:8000/api` with `VITE_API_BASE_URL` + `/api` default
- [x] Add Vite dev proxy for `/api` → backend
- [x] Handle empty/204 responses safely
- [x] Format FastAPI string and 422 validation errors into readable messages
- [x] Normalise network-failure errors
- [x] Remove role from public registration request body (backend still ignores it)
- [x] Verify all endpoint paths/methods/payloads against backend routes

## B. Authentication

- [x] Token stored after login and sent as `Bearer`
- [x] Session restored from localStorage via `/auth/me`
- [x] Invalid/expired token clears session
- [x] Global 401 handling clears session
- [x] Logout clears token and user
- [x] Registration always produces an `auditor`
- [x] Protected routes redirect unauthenticated users

## C. Filing workflow

- [x] Ticker intake calls `POST /api/audit/create`
- [x] PDF intake calls `POST /api/audit/upload-pdf`
- [x] Successful intake navigates to the created audit
- [x] Details, logs, XBRL loaded from backend
- [x] Review submit refreshes local state from backend response
- [x] Duplicate submissions prevented

## D. Dashboard

- [x] Stats derived from backend history only (no hard-coded fallbacks)
- [x] Loading, error, empty states
- [x] Retry action on error

## E. Audit history

- [x] Loads from `GET /api/audit/history`
- [x] Owner scoping preserved by backend
- [x] Loading, error, empty states
- [x] No hard-coded metric counts
- [x] Mobile-safe table overflow

## F. Review console

- [x] Details, metrics, logs, XBRL from backend
- [x] Correct approve payload (only edited metrics send `corrected_value`)
- [x] Reject payload
- [x] Success and error banners (including errors after load)
- [x] Empty states for metrics/XBRL/logs
- [x] Phase 2 authorization preserved (no client bypass)
- [x] Modify action hidden for already-finalised filings

## G. Navigation / roles

- [x] Login/register/dashboard/audit/history/logout navigation
- [x] Protected routes
- [x] Role badge from backend user
- [x] No restricted operations exposed
- [x] Mobile navigation and responsive layout

## Testing

- [x] Frontend unit tests added (API client, auth context, protected route, pages, payload helpers)
- [x] Backend Phase 3 integration test added (register → login → create → history → details → review)
- [x] Backend Phase 3 integration tests pass (11/11)
- [x] Full backend suite run: 55 passed, 2 pre-existing later-phase failures (Phase 4/5, untouched)
- [x] Committed tree verified in a detached worktree: 52/52 tracked backend tests pass
- [x] Frontend test suite passes (42/42)
- [x] Production frontend build passes
- [x] Dev proxy smoke test (frontend origin → backend)

## Git

- [x] Stage only Phase 3 files/hunks
- [x] Confirm Phase 4/5 files remain uncommitted
- [x] Commit `feat(phase-3): complete frontend and backend integration`
- [x] Write `PHASE3_COMPLETION_REPORT.md`
- [x] Do not push
