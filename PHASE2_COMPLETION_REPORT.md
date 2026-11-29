# Phase 2 Completion Report — Authentication, Validation & Review Console

**Completed:** 2026-11-29
**Base commit:** `48b970d` (main)
**Scope:** Phase 2 only — JWT authentication, SQLite persistence, the validation
engine, and the review-console API. Later-phase PDF/XBRL/Docker work was left
uncommitted and untouched.

---

## 1. Defects fixed

### 1.1 Anonymous authentication bypass (`backend/app/api/deps.py`)

`get_current_user` previously fell back to a shared `auditor@demo.com` account
(creating it on demand) whenever the request had no token, an invalid token, or
a token for a deleted user. Every protected endpoint was therefore public.

The fallback is removed. Requests now receive `401 Unauthorized` with
`WWW-Authenticate: Bearer` when the token is missing, malformed, expired,
signature-invalid, or points at a user that no longer exists.

The uncommitted `require_role()` helper in the same file was preserved; it is
not part of this commit.

### 1.2 `GET /api/audit/history` shadowed by `/{audit_id}` (`backend/app/api/audit.py`)

The static `/history` route was declared after the dynamic `/{audit_id}` route,
so FastAPI tried to parse `"history"` as an integer and returned `422`. The
Dashboard and History pages both consume this endpoint.

`/history` is now declared before `/{audit_id}`. Verified: authenticated
`GET /api/audit/history` returns `200` and a list; unauthenticated returns `401`.

### 1.3 Balance-sheet rule used a hard-coded equity constant (`backend/app/services/audit_service.py`)

The rule used `metric_copy.get("equity", 62146000000.0)`, i.e. Apple's FY2023
equity for every company. For Microsoft FY2023 this produced a false imbalance
(205.753B liabilities + 62.146B "equity" vs 411.976B assets).

A new `_resolve_equity()` helper resolves equity from, in order:

1. the filing's `Shareholders' Equity` metric,
2. an `equity` hint on the `Total Liabilities` metric,
3. an `equity` hint on any other metric in the same filing.

If no equity data exists, the identity is **not** verified and a note is added
("Balance Sheet identity not verified: equity data is unavailable.") instead of
substituting another company's figure.

### 1.4 Validation-engine division-by-zero and key errors (`backend/app/services/audit_service.py`)

- A `prior_year_value` of `0` no longer raises `ZeroDivisionError`; it records a
  note and skips the variance calculation.
- A `Total Assets` value of `0` no longer divides by zero.
- `metric_copy["name"]` is now `metric_copy.get("name")`.
- The docstring rule order now matches the implementation order.

### 1.5 Regression coverage (`backend/tests/test_phase2_hardening.py`, new)

11 tests covering:

- missing token rejected on `/api/auth/me`, `/api/audit/history`,
  `/api/audit/sample`, `/api/audit/{id}`;
- invalid token rejected;
- `/api/audit/history` resolves to the list endpoint;
- real-equity balance checks (imbalance flagged, balanced filing accepted);
- no cross-company equity substitution;
- the per-filing `equity` hint is used;
- zero prior-year value does not crash.

---

## 2. Files in this commit

- `backend/app/api/deps.py` — auth fallback removed (Phase 2 hunks only).
- `backend/app/api/audit.py` — `/history` route reordered.
- `backend/app/services/audit_service.py` — equity resolution and validation guards (Phase 2 hunks only).
- `backend/tests/test_phase2_hardening.py` — new regression suite.
- `PHASE2_COMPLETION_REPORT.md` — this report.

---

## 3. Verification

### Phase 2 test set

```powershell
$env:DATABASE_PATH="<temp>/ffa-phase2-auditor.db"
python -m pytest backend\tests\test_phase2_hardening.py `
  backend\tests\test_security.py `
  backend\tests\test_validation_engine.py `
  backend\tests\test_audit_api.py -q
```

**Result: 19 passed.**

### Exact commit tree

A detached worktree at `48b970d` was populated with the Phase 2 versions of the
three modified files plus the new test, then the full suite was run:

**Result: 24 passed.**

Note: the verification run used the currently uncommitted `pytest.ini`
(`pythonpath = backend`) and an explicit `PYTHONPATH` so that `app` was
importable. `pytest.ini` is later-phase work and is not part of this commit.

### Working tree (includes uncommitted later-phase work)

**Result: 27 passed, 2 failed.** Both failures are in later-phase code that is
not part of this commit:

- `test_document_parser.py::test_extract_metrics_from_generated_pdf` — expects 8
  metrics, the uncommitted parser returns 9 (Shareholders' Equity was added).
- `test_phase5_regression.py::test_xbrl_reconciliation_with_equity` — expects
  `matched_metrics_count` / `itemized_reconciliation` / `variance_percentage`,
  while the service exposes `total_metrics_compared` / `items` /
  `percentage_diff`.

These pre-date this phase and were intentionally not changed.

### Manual API probe

```
NO TOKEN  /api/auth/me        401
NO TOKEN  /api/audit/history  401
NO TOKEN  /api/audit/sample   401
NO TOKEN  /api/audit/1        401
BAD TOKEN /api/auth/me        401
AUTH      /api/audit/history  200
AUTH      /api/auth/me        200
demo user exists: False
```

---

## 4. Preserved uncommitted later-phase work

The following were present before this phase and remain in the working tree,
uncommitted and unchanged by this commit:

- `backend/app/core/config.py`
- `backend/app/main.py`
- `backend/app/services/document_parser.py`
- `backend/app/services/xbrl_service.py`
- `backend/app/services/audit_service.py` (PDF sanitization hunks)
- `backend/app/api/deps.py` (`require_role` helper)
- `.env.example`
- `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml`
- `pytest.ini`
- `backend/tests/test_phase5_regression.py`

Because `deps.py` and `audit_service.py` contained both Phase 2 and later-phase
changes, only the Phase 2 hunks were staged for those files.

---

## 5. Known remaining items (not in Phase 2 scope)

- `require_role()` is defined but still not applied to the audit routes; any
  authenticated user can currently read or review any audit.
- Registration accepts a client-supplied `role`, allowing self-registration as
  `admin`.
- Tests still use the configured database unless `DATABASE_PATH` is overridden;
  no isolated test-database fixture exists.
- The two later-phase test failures listed in section 3.
- `README.md` still documents the Phase 1 quickstart and the wrong
  `uvicorn backend.app.main:app` invocation.

---

*Phase 2 completed and verified against the exact commit tree. Later-phase work
was preserved and not committed.*
