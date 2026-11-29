# Phase 2 Completion Report — Authentication, Validation, Review Console & Authorization

**Completed:** 2026-11-29
**Base commit:** `48b970d` (main)
**Previous Phase 2 commit:** `2d57f94` — auth bypass, `/history` route, equity validation
**This commit:** `fix(phase-2): complete audit authorization and registration security`
(the exact hash is whatever `git log -1` reports for that message)

**Scope:** Phase 2 only — JWT authentication, SQLite persistence, the validation
engine, the review-console API, audit ownership/role authorization, registration
security, and isolated tests. Phase 3 frontend, Phase 4 PDF/XBRL, and Phase 5
deployment work were left uncommitted and untouched.

---

## 1. Original Phase 2 requirements

Phase 2 covers the authenticated, persistent core of the auditor:

1. JWT-based authentication with protected API endpoints.
2. SQLite persistence for users, audits, extracted metrics, documents, and the
   append-only audit trail.
3. A rule-based validation engine (confidence threshold, balance-sheet identity,
   year-over-year variance).
4. A human-in-the-loop review-console API (details, history, logs, review).
5. Correct authorization: a user can only access and review their own audits;
   privileged review operations require an appropriate role.
6. Public registration must not permit privilege escalation.
7. Automated tests must not touch the development database.

Requirements 1–4 were implemented before this task. Requirements 5–7 and the
remaining defects from the earlier Phase 2 audit are completed here.

---

## 2. Previously implemented work (`2d57f94`)

### 2.1 Anonymous authentication bypass — `backend/app/api/deps.py`

`get_current_user` previously fell back to a shared `auditor@demo.com` account
(creating it on demand) whenever the request had no token, an invalid token, or
a token for a deleted user. Every protected endpoint was therefore public.

The fallback was removed. Requests now receive `401 Unauthorized` with
`WWW-Authenticate: Bearer` when the token is missing, malformed, expired,
signature-invalid, or points at a user that no longer exists.

### 2.2 `GET /api/audit/history` shadowed by `/{audit_id}` — `backend/app/api/audit.py`

The static `/history` route was declared after the dynamic `/{audit_id}` route,
so FastAPI parsed `"history"` as an integer and returned `422`. `/history` is
now declared first.

### 2.3 Hard-coded Apple equity — `backend/app/services/audit_service.py`

The balance-sheet rule used `62146000000.0` (Apple FY2023 equity) for every
company. `_resolve_equity()` now resolves, in order:

1. the filing's `Shareholders' Equity` metric,
2. an `equity` hint on `Total Liabilities`,
3. an `equity` hint on any other metric in the same filing.

If no equity data exists, the identity is **not** verified and a note is added
instead of borrowing another company's figure.

### 2.4 Validation-engine robustness — `backend/app/services/audit_service.py`

- A `prior_year_value` of `0` no longer raises `ZeroDivisionError`.
- A `Total Assets` value of `0` no longer divides by zero.
- `metric_copy["name"]` became `metric_copy.get("name")`.
- Docstring rule order now matches implementation order.

### 2.5 Regression coverage — `backend/tests/test_phase2_hardening.py`

11 tests for missing/invalid tokens, the history route, real-equity balance
checks, no cross-company equity substitution, and zero-division safety.

---

## 3. New fixes in this commit

### 3.1 Audit ownership and role-based authorization — `backend/app/api/audit.py`

Added `_get_audit_or_404()`, `_require_audit_access()`, and
`_is_privileged_reviewer()`.

- **Details (`GET /api/audit/{id}`), logs, XBRL reconciliation:** the owner is
  allowed; `senior_auditor` and `admin` are allowed for review; every other
  authenticated user receives `403`.
- **Review (`POST /api/audit/{id}/review`):** owners may review their own
  filings. Reviewing another user's filing requires `senior_auditor` or `admin`;
  otherwise `403`. This also protects metric edits and approve/reject decisions,
  because both flow through the review endpoint.
- **History (`GET /api/audit/history`):** regular auditors receive only their
  own filings. `senior_auditor` and `admin` receive the global review queue.
- **Sample (`GET /api/audit/sample`):** now searches only the caller's own
  audits and otherwise creates a new sample owned by the caller. It can no
  longer return another user's filing.

### 3.2 Role hierarchy helper — `backend/app/api/deps.py`

`ROLE_HIERARCHY` and `has_min_role()` were added. `require_role()` now uses
`has_min_role()` and rejects unknown roles. `require_role("admin")` guards the
new administrative provisioning endpoint.

### 3.3 Registration privilege escalation — `backend/app/schemas/user.py`, `backend/app/api/auth.py`

- `UserCreate` no longer exposes `role`. Unknown fields are ignored, so older
  clients (including the existing frontend, which sends `role: "auditor"`) keep
  working, but the value has no effect.
- Public `POST /api/auth/register` always creates an `auditor` account.
- Added `POST /api/auth/users`, restricted by `require_role("admin")`, as the
  authorized process for creating `senior_auditor`/`admin` accounts. Its
  `AdminUserCreate` schema only accepts `auditor`, `senior_auditor`, or `admin`.
- The first administrator is still provisioned out-of-band (seed script /
  trusted DBA), because the endpoint necessarily requires an existing admin.

### 3.4 Owner-scoped history query — `backend/app/database.py`

`AuditRepository.list_history(limit=50, user_id=None)` now supports an optional
owner filter. `user_id=None` remains the global queue and is only used by
privileged callers. The reviewer-email fallback changed from the demo address to
`user:{reviewer_id}`.

### 3.5 Isolated test database — `backend/tests/conftest.py`, `backend/app/core/config.py`

- `conftest.py` creates a temporary directory before any test imports the app,
  points `DATABASE_PATH` and `UPLOAD_DIR` at it, and deletes it in
  `pytest_sessionfinish`.
- `backend/app/core/config.py` gained the minimal Phase 2 change
  `DATABASE_FILE = os.getenv("DATABASE_PATH", "auditor.db")`. The default is
  unchanged, so normal development still uses `backend/auditor.db` (relative to
  the working directory); tests always override it.
- The later-phase absolute-path/CORS/upload-size config work remains uncommitted.

### 3.6 New regression coverage — `backend/tests/test_phase2_authorization.py`

17 tests covering ownership, privileged review, history scoping, sample
isolation, registration escalation, admin provisioning, and database isolation.

---

## 4. Test names and exact results

### 4.1 Phase 2 test set

Command (from `E:\financial-filing-auditor`):

```powershell
$env:PYTHONPATH="<temp-deps>;E:\financial-filing-auditor\backend"
python -m pytest `
  backend\tests\test_phase2_authorization.py `
  backend\tests\test_phase2_hardening.py `
  backend\tests\test_security.py `
  backend\tests\test_validation_engine.py `
  backend\tests\test_audit_api.py -q
```

**Result: 36 passed in 3.48s.**

Breakdown:

| File | Tests | Result |
|---|---|---|
| `test_phase2_authorization.py` | 17 | passed |
| `test_phase2_hardening.py` | 11 | passed |
| `test_security.py` | 3 | passed |
| `test_validation_engine.py` | 3 | passed |
| `test_audit_api.py` | 2 | passed |

New authorization test names:

- `test_owner_can_access_own_audit_details_logs_and_xbrl`
- `test_other_user_cannot_read_private_audit`
- `test_other_user_cannot_modify_metrics_or_decision`
- `test_privileged_reviewer_can_read_and_review_another_users_audit[senior_auditor]`
- `test_privileged_reviewer_can_read_and_review_another_users_audit[admin]`
- `test_history_is_scoped_to_owner_for_regular_auditors`
- `test_sample_never_returns_another_users_audit`
- `test_public_registration_cannot_choose_a_privileged_role[admin]`
- `test_public_registration_cannot_choose_a_privileged_role[senior_auditor]`
- `test_public_registration_cannot_choose_a_privileged_role[root]`
- `test_admin_can_provision_a_privileged_account`
- `test_non_admin_cannot_provision_accounts[auditor]`
- `test_non_admin_cannot_provision_accounts[senior_auditor]`
- `test_unauthenticated_user_cannot_provision_accounts`
- `test_admin_provisioning_rejects_unknown_roles`
- `test_tests_run_against_an_isolated_temporary_database`
- `test_audit_persists_to_isolated_database`

### 4.2 Exact Phase 2 commit tree

A detached worktree at `2d57f94` was populated with the Phase 2 versions of the
changed files, including the minimal `config.py` hunk, and the full tracked
suite was run:

**Result: 41 passed in 3.93s.**

This confirms the committed tree does not depend on any uncommitted later-phase
file.

### 4.3 Working tree (includes uncommitted later-phase work)

**Result: 44 passed, 2 failed in 4.74s.**

Both failures are pre-existing later-phase failures, unchanged by Phase 2:

- `test_document_parser.py::test_extract_metrics_from_generated_pdf` — expects 8
  metrics; the uncommitted Phase 4 parser returns 9 (Shareholders' Equity was
  added).
- `test_phase5_regression.py::test_xbrl_reconciliation_with_equity` — expects
  `matched_metrics_count` / `itemized_reconciliation` / `variance_percentage`,
  while the uncommitted service exposes `total_metrics_compared` / `items` /
  `percentage_diff`.

These were intentionally not fixed, per the Phase 2 boundary.

---

## 5. Files in this commit

- `backend/app/api/audit.py` — ownership checks, privileged review, scoped
  history and sample.
- `backend/app/api/auth.py` — public registration defaults to `auditor`;
  admin-only provisioning endpoint.
- `backend/app/api/deps.py` — `ROLE_HIERARCHY`, `has_min_role()`,
  `require_role()`.
- `backend/app/core/config.py` — Phase 2-only `DATABASE_PATH` override (the rest
  of the later-phase config work remains unstaged).
- `backend/app/database.py` — owner-filtered `list_history()`; reviewer fallback.
- `backend/app/schemas/user.py` — `UserCreate` no longer accepts `role`;
  `AdminUserCreate` validates allowed roles.
- `backend/tests/conftest.py` — temporary isolated database and upload directory.
- `backend/tests/test_phase2_authorization.py` — 17 new tests.
- `PHASE2_COMPLETION_REPORT.md` — this report.

---

## 6. Preserved uncommitted later-phase work

The following remain in the working tree, uncommitted and unchanged by this
commit:

- `backend/app/core/config.py` (later-phase absolute paths, CORS, upload size;
  only the `DATABASE_PATH` hunk was staged)
- `backend/app/main.py`
- `backend/app/services/audit_service.py` (PDF sanitization hunks)
- `backend/app/services/document_parser.py`
- `backend/app/services/xbrl_service.py`
- `.env.example`
- `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`,
  `docker-compose.yml`
- `pytest.ini`
- `backend/tests/test_phase5_regression.py`

`backend/app/api/deps.py` no longer has uncommitted work: `require_role()` is now
part of Phase 2, as required by Task 1.

---

## 7. Remaining limitations (outside Phase 2 scope)

- The two later-phase test failures listed in section 4.3.
- Admin bootstrap is out-of-band (seed script or trusted DBA) because the
  admin-only provisioning endpoint requires an existing administrator.
- Tests share one isolated temporary database per pytest session; they are
  isolated from the development database but not from each other. Unique test
  emails avoid collisions.
- `README.md` still documents the Phase 1 quickstart and the incorrect
  `uvicorn backend.app.main:app` invocation.
- Role checks are application-level; there is no organization/tenant model.

---

## 8. Commit history

| Commit / reference | Description |
|---|---|
| `48b970d` | Phase 1/early Phase 2 base (origin/main) |
| `2d57f94` | Phase 2 auth bypass, `/history` route, equity validation |
| `fix(phase-2): complete audit authorization and registration security` | **This commit** — audit authorization, registration security, isolated tests (hash via `git log -1`) |

The branch is local-only (`main...origin/main [ahead 2]`). Nothing was pushed or
deployed.

---

## 9. Final status

**Phase 2 is complete and verified.**

- Authentication and protected endpoints: passing.
- SQLite persistence and audit lifecycle: passing.
- Validation engine: passing.
- Audit ownership and privileged review authorization: passing.
- Registration privilege-escalation prevention: passing.
- Administrative provisioning authorization: passing.
- Isolated test database: passing.
- Exact Phase 2 commit tree: 41 passed, 0 failed.

Phase 3 work has not been started. Waiting for approval before beginning Phase 3.
