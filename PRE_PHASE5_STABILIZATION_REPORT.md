# Pre-Phase-5 Stabilization Report

**Repository:** `E:\financial-filing-auditor`
**Branch:** `main` @ `161c8ba` (`docs(phase-4): add completion report`)
**Date:** 2026-12-01
**Status:** Stabilization complete and re-verified. Phase 5 **not started**. Nothing committed, pushed, amended or reset.
**Source of findings:** `PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md` (B1–B7) plus O3 (now tracked as B8).

---

## 1. Verdict

All eight stabilization items are addressed, and Phases 1–4 were re-verified end to end on the working tree:

| Area | Result |
| --- | --- |
| Backend tests | **102 passed, 0 failed** (was 87; +15 regression tests) |
| Frontend tests | **53 passed, 0 failed**, 12 files (was 47) |
| Production build | **success** (`vite build`, 235.91 kB JS / 69.00 kB gzip) |
| Live API workflow (through the Vite proxy) | **39/39 PASS** |
| Real-browser workflow (Playwright) | **17/17 PASS** main + **4/4 PASS** follow-up |
| Database integrity | `PRAGMA integrity_check = ok`, `foreign_key_check = []` |
| Documented quickstart | **works** (`cd backend; python -m uvicorn app.main:app --reload --port 8000`) |
| Phase 5 scope | **NOT STARTED** (pre-existing uncommitted Phase 5 artifacts left untouched) |

The one genuine product defect class (silent split-brain database/uploads, B1) is fixed and the default startup now lands on the same `backend/auditor.db` and `backend/uploads` that the README and seed script describe.

---

## 2. What was done, and what was deliberately not done

**Done**

- Fixed B1–B8 in application code, documentation and ignore rules.
- Added 15 backend regression tests and 6 frontend tests that pin each fix.
- Re-ran the full automated suites, the production build, the 39-check API workflow, the 17-check browser workflow, the 4-check follow-up and a database-integrity/migration audit.
- Verified the documented startup path on a second port with `--reload` and default configuration.
- Backed up the real database before any record-changing operation.

**Not done (per instructions)**

- Phase 5 was not started: no Docker build/run, no deployment, no Nginx work.
- Nothing was committed, pushed or amended. No commit history was rewritten.
- No database was reset, dropped or deleted. No destructive SQL was run.
- No uncommitted Phase 5 work was discarded, reformatted or refactored.
- No authentication/authorization rule was weakened. The only auth-adjacent change is a production fail-safe that **adds** a refusal to start with the development secret.
- No test was edited to hide a defect. Two test expectations were updated because the displayed wording intentionally changed (B7), and one browser-harness assertion was made to wait for the row it was asserting (timing, not product behaviour). Details in §7.

---

## 3. Environment and evidence locations

- Windows, PowerShell; Python 3.14 (`C:\Program Files\Python314`), Node/Vite 5.4.21, SQLite.
- Backend third-party packages are installed in a temporary directory (`%TEMP%\ffa-deps`) and injected via `PYTHONPATH`; this is an environment workaround for the machine, not a repository change. `pytest.ini` supplies `pythonpath = backend` for the `app.*` imports.
- Real DB: `backend/auditor.db`.
- Backups (outside the repo):
  - `%TEMP%\auditor-stabilization-backup.db` — taken **before** the migration and before any verification run (73,728 bytes).
  - `%TEMP%\auditor-stabilization-backup2.db` — taken before the API/browser verification workflows (73,728 bytes).
- Evidence:
  - `%TEMP%\ffa-prototype-api-results.json` (39 checks)
  - `%TEMP%\ffa-prototype-browser-results.json` (17 checks)
  - `%TEMP%\ffa-prototype-browser-followup.json` (4 checks)
  - `%TEMP%\ffa-prototype-screens\*.png`
  - `%TEMP%\ffa-stabilization-dbcheck.py` (read-only DB comparison script)

No secret or `.env` value was printed in any command output.

---

## 4. Original findings

| ID | Finding (as reported) | Severity |
| --- | --- | --- |
| B1 | `DATABASE_FILE`/`UPLOAD_DIR` defaulted one directory too deep (`backend/app/...`), so a default start silently used a different DB and upload folder. | High |
| B2 | `.env` was never loaded, although `.env.example` documented `SECRET_KEY`, `DATABASE_PATH`, `UPLOAD_DIR`, `ALLOWED_ORIGINS`. | Medium |
| B3 | README told users to run `uvicorn backend.app.main:app` from the repo root, which fails with `ModuleNotFoundError: No module named 'app'`; venv/pip/path variables were missing. | High (onboarding) |
| B4 | `python backend/seed_data.py` crashed on a cp1252 Windows console on an emoji `print()` before creating anything, and (via B1) targeted the wrong DB. | Medium |
| B5 | Legacy audits 1–7 carried the schema default `xbrl_accuracy = 95.0` although no SEC reconciliation existed; the value inflated the dashboard average and the review page. | Low (data honesty) |
| B6 | The same company/year was auto-approved as a clean PDF but required review via ticker intake, so the decision appeared channel-dependent. | Low (consistency) |
| B7 | Status wording differed by page: History `Approved`, review page `AUDIT APPROVED`/`PAUSED FOR REVIEW`/`REJECTED`, API `APPROVED`. | Low (cosmetic) |
| B8 (from O3) | `backend/uploads/` was untracked and would be swept into `git add -A`, committing runtime filings. | Low (hygiene) |

---

## 5. Fixes

### B1 — Paths resolve to the repository, not the CWD

**Root cause.** `config.py` is at `backend/app/core/config.py`. `parent.parent` is `backend/app`, so `BACKEND_DIR` (and therefore the default DB and upload paths) pointed one level too deep. Relative overrides were also interpreted against the process CWD.

**Fix** (`backend/app/core/config.py`, `backend/app/services/audit_service.py`)

- `BASE_DIR = Path(__file__).resolve().parents[3]` (repo root) and `BACKEND_DIR = Path(__file__).resolve().parents[2]` (`backend/`).
- `_resolve_storage_path()` keeps absolute values verbatim and resolves relative `DATABASE_PATH`/`UPLOAD_DIR` against the repository root, so the same value works from any working directory.
- Defaults are `backend/auditor.db` and `backend/uploads`.
- `audit_service.py` now imports the single resolved `UPLOAD_DIR` from `app.core.config` instead of re-deriving it (and no longer needs `pathlib`).

**Verified**

```
from repo root:  DATABASE_FILE=E:\financial-filing-auditor\backend\auditor.db  UPLOAD_DIR=...\backend\uploads
from backend/:   DATABASE_FILE=E:\financial-filing-auditor\backend\auditor.db  UPLOAD_DIR=...\backend\uploads
DATABASE_PATH=backend/auditor.db (relative): resolves to ...\backend\auditor.db
```

A default startup created no `auditor.db` in the repo root, and `backend/app/auditor.db` kept its pre-fix mtime (09:22), proving nothing writes there any more.

### B2 — `.env` is loaded without new dependencies, with production fail-safe

**Root cause.** Only OS environment variables were read; `python-dotenv` is not a dependency, and there was no loader.

**Fix** (`backend/app/core/config.py`, `.env.example`)

- Added a small dependency-free parser (`_load_env_file`) that loads `<repo>/.env` and then `<repo>/backend/.env`. It supports comments, blank lines, `export `, quoted values, ignores malformed lines, and uses `os.environ.setdefault` so **process environment always wins**.
- Added `APP_ENV` (`development` default). With `APP_ENV=production`, importing the app now raises a clear error if `SECRET_KEY` is still the documented development fallback. The message never echoes the key.
- `.env.example` was rewritten to match reality: `APP_ENV`, `SECRET_KEY`, relative paths resolved against the repo root, CORS, SEC options, ports, and a "never commit a real `.env`" warning.

**Verified end to end** with a temporary root `.env` (created and deleted in the same command):

```
.env only           -> DATABASE_FILE=...\backend\env-loaded-check.db
                       UPLOAD_DIR   =...\backend\env-loaded-uploads
process env + .env  -> DATABASE_FILE=...\backend\process-wins.db   (process wins)
```

Unit tests also cover quoting, `export`, comments, malformed lines, missing files, production rejection and production acceptance.

### B3 — README quickstart rewritten from verified commands

**Root cause.** The documented command was wrong, and the README omitted the venv, `pip install`, `.env` and path-resolution facts.

**Fix** (`README.md`)

- Quickstart now documents: clone → venv → `pip install -r backend\requirements.txt` → optional `.env` → optional seed → `cd backend` + `python -m uvicorn app.main:app --reload --port 8000` → frontend `npm install` + `npm run dev` → demo login.
- Documents the `.env` precedence (process env > root `.env` > `backend/.env`), repo-root-relative paths, the production secret rule, and the API/docs/health URLs.
- Adds an explicit **Approval policy** section (flag-driven gate, thresholds 0.85 / 30% / 5%) and explains why ticker fixtures normally require review while a clean PDF is auto-approved (B6).
- States that the old `uvicorn backend.app.main:app` invocation does not work and has been removed.

**Verified** by starting the server exactly as documented on an unused port with `--reload`:

```
INFO: Will watch for changes in these directories: ['E:\financial-filing-auditor\backend']
INFO: Uvicorn running on http://127.0.0.1:8011
INFO: Application startup complete.
GET /health -> 200 {"status":"healthy","service":"auditor-backend"}
```

The temporary server was stopped afterwards; port 8011 is free.

### B4 — Seeder is Windows-console safe and idempotent

**Root cause.** Emoji output under cp1252 aborted the script before `init_db()`. The seeder also unconditionally inserted demo rows, so re-running duplicated them.

**Fix** (`backend/seed_data.py`)

- ASCII-only console output.
- Reuses an existing `auditor@example.com` account instead of overwriting it.
- Skips a demo filing whose `(ticker, year)` already exists for that user, so re-runs create no duplicates.
- Never resets or deletes anything.

**Verified** against an isolated temp DB with `PYTHONIOENCODING=cp1252`:

```
first run : created account + 3 audits (MSFT approved, TSLA approved, AAPL pending review)
second run: "Account already exists" + 3 × "[Skip] ... already exists" + "New audits created: 0"
final DB  : users=1, audits=3, metrics=24, logs=7
```

### B5 — Legacy `95.0` placeholders become "unknown" (NULL), without deleting data

**Root cause.** The `filing_audits.xbrl_accuracy` column had `DEFAULT 95.0`, and the runtime `ALTER TABLE` migration re-applied that default. Pre-Phase-4 rows therefore carried a fabricated score.

**Important nuance.** `95.0` is also a legitimate `WITHIN_TOLERANCE` result from `xbrl_service.py`, so nulling every `95.0` row would have destroyed a genuine result.

**Fix** (`backend/app/database.py`)

- New schema and additive `ALTER TABLE` use `xbrl_accuracy REAL` (nullable, no default).
- Added an idempotent migration that sets `xbrl_accuracy = NULL` only when **all three** hold:
  1. `xbrl_accuracy = 95.0` (the old schema default),
  2. `document_id IS NULL` (no uploaded document), and
  3. no metric for that audit has a non-NULL `period` (pre-Phase-4 extraction).
  Genuine reconciliations always store reporting periods, so they are untouched. No audit, metric, document or log row is deleted.

**Verified** on a temp DB (run twice for idempotency) and on the real DB:

| Audit | Before | After | Metrics with period |
| --- | --- | --- | --- |
| 1–7 (legacy) | 95.0 | **NULL** | 0 |
| 8–11 (cached MSFT reconciliation) | 100.0 | 100.0 | 0 |
| 12–22 (Phase 4) | 91.4–100.0 | unchanged | 2–10 |

The review page already renders `N/A` for NULL, and the dashboard average already excludes non-numeric values; a new frontend test pins that a NULL accuracy does not contribute to the average.

### B6 — Investigated: shared policy, input data differs (no code defect)

**Investigation.** Both intake paths call the same `execute_audit()` → `run_validation_checks()` and the same approval transition. The difference is entirely the input:

- Ticker intake uses curated fixtures that deliberately include confidence scores of **0.69–0.78** and prior-year values, which trip the 0.85 confidence rule and the 30% YoY rule.
- The PDF path extracts figures with confidence **≈0.94–0.98** from a clean statement, so no flag is raised.

**Conclusion.** Not a defect and not a channel-dependent rule. No approval logic was changed.

**What was changed.** Documented the policy in the `execute_audit` docstring and in the README; added regression tests proving identical metric input yields identical decisions on both paths, and that each flag type independently forces review:

| Test | Assertion |
| --- | --- |
| identical clean metrics ×2 | both `APPROVED`, `requires_human_review = False` |
| one metric at 0.60 confidence | `PENDING_REVIEW` |
| liabilities 200B vs 352.583B assets | `PENDING_REVIEW` (balance identity) |
| +283% YoY revenue | `PENDING_REVIEW` |
| clean PDF upload | `201`, `APPROVED`, no review |
| imbalanced PDF upload | `201`, `PENDING_REVIEW`, review required |

The 17-check browser run also confirms the clean PDF is auto-approved with no review banner while the flagged PDF pauses.

### B7 — One status vocabulary everywhere

**Root cause.** Three independent display implementations (History switch, review-page literal badges, dashboard raw value).

**Fix** (`frontend/src/utils/status.js`, `frontend/src/components/common/StatusBadge.jsx`, `HistoryPage.jsx`, `AuditReviewPage.jsx`, `DashboardPage.jsx`)

- `statusLabel()` is now the single source of truth: `APPROVED → Approved`, `COMPLETED → Completed`, `PENDING_REVIEW → Pending Review`, `FLAGGED → Flagged`, `REJECTED → Rejected`. Unknown values are humanised (`ON_HOLD → On Hold`) rather than leaking raw enums, and missing values render `Unknown`.
- `StatusBadge` centralises colours and icons; unknown statuses get no icon rather than a misleading success tick.
- History uses `StatusBadge`; the review page uses `statusLabel` for its badges; Dashboard uses `statusLabel` in recent filings.
- **Backend enum values and API responses are unchanged** (`APPROVED`, `PENDING_REVIEW`, …). Only presentation changed.

**Tests.** `status.test.js` (4 tests: canonical map, lowercase/padded input, unknown humanisation, missing value) plus a History test asserting all four rendered labels and a Dashboard assertion for `Status: Pending Review`.

### B8 — Runtime uploads and databases are ignored

**Root cause.** `backend/uploads/` was untracked and would be picked up by `git add -A`.

**Fix** (`.gitignore`). Added `backend/uploads/`, `backend/app/uploads/`, `*.db-wal`, `*.db-shm`. Existing upload files were **not** deleted (audits reference them).

**Verified.** `git check-ignore -v` confirms `backend/uploads` → `.gitignore:57`, `backend/auditor.db` → `.gitignore:50`, `frontend/dist` → `.gitignore:26`. `backend/uploads/` no longer appears in `git status`.

---

## 6. Exact verification results

### 6.1 Backend — `python -m pytest -q`

```
102 passed, 137 warnings in 49.56s
```

- Baseline was 87. The 15 new tests are in `backend/tests/test_stabilization_regressions.py`.
- The 137 warnings are the pre-existing `datetime.utcnow()` deprecation warnings in `models/user.py`, `models/audit.py` and `core/security.py`; they were not in scope and are not failures.
- Tests use the isolated temp DB created by `backend/tests/conftest.py`; the real DB was not touched by pytest.

### 6.2 Frontend — `npm test`

```
Test Files  12 passed (12)
Tests       53 passed (53)
Duration    ~58s
```

Baseline was 47 tests / 11 files. Added 4 status tests, 1 History status-consistency test and 1 Dashboard NULL-accuracy test.

### 6.3 Build — `npm run build`

```
✓ 1490 modules transformed.
dist/assets/index-*.css   23.81 kB │ gzip:  4.85 kB
dist/assets/index-*.js   235.91 kB │ gzip: 69.00 kB
✓ built in 26.15s
```

### 6.4 Live API workflow — 39 checks

Run through the Vite dev proxy (`http://localhost:5173/api`) against the real backend: **39 passed, 0 failed**. Coverage included health, auth/registration/JWT, dashboard data, PDF upload + extraction, negative values, missing metrics, invalid/oversized/scanned/corrupt uploads, unauthenticated uploads, SEC XBRL reconciliation, metric correction preserving the original value, append-only audit trail, approve/reject, unknown ticker (`xbrl_accuracy = null`), cross-owner 403s, history isolation, protected routes, and role restrictions. No 5xx responses and no tracebacks.

### 6.5 Browser workflow — Playwright, real UI

**Main run: 17/17 PASS**

```
Protected route redirects unauthenticated user
Register auditor through the UI
Session survives a page refresh
Uploaded filing with anomalies pauses for human review
Extracted metrics, units, periods and document metadata render
SEC XBRL reconciliation renders official data and variances
Edit a metric and preserve the original extracted value
Approve the filing through the UI                      (badge "Approved")
Audit trail shows correction and approval events
Audit history lists the completed filing               (badge "Approved")
Human review available for a clean filing
Reject a separate filing through the UI                (badge "Rejected")
Invalid PDFs are rejected in the UI
Logout clears the session and re-protects routes
Auditor B cannot open auditor D filing in the UI
Senior auditor sees the full cross-owner queue
Senior auditor can open another owner filing
```

The 17th check shows the clean PDF is stored `APPROVED` with no review checkpoint.

**Follow-up run: 4/4 PASS**

```
Audit history lists all filings with human-review statuses   (3 rows, approved + rejected)
Dashboard statistics derive from real backend history        (total 3, pending 0, approved 2, avg 95.5%)
Ticker/EDGAR intake path creates an audit                    (AAPL 2023 -> review page, pending)
Human Review workspace link loads a reviewable audit
```

The ticker-intake result is the documented B6 behaviour: the curated AAPL fixture is flagged, so it correctly lands in `PENDING_REVIEW`.

### 6.6 Seed script

Two runs on an isolated temp DB under a cp1252 console: first run created 1 account + 3 audits, second run created 0, exit code 0. Console output was pure ASCII.

---

## 7. Database integrity and migration audit

Read-only comparison of the current DB against the pre-migration backup:

```
integrity_check: ok
foreign_key_check: []
tables: audit_logs, documents, extracted_metrics, filing_audits, sqlite_sequence, users

                   before   now
users                  10     14
filing_audits          22     34
extracted_metrics     185    292
audit_logs             40     82
documents              10     21

pre-existing audits: 22
missing audits: []
identity field changes: []          (id, user_id, ticker, year, filing_type, status)
metric count deltas: {}             (every pre-existing audit keeps its metric count)
metrics without a linked audit: 0
logs without a linked audit: 0
```

- **Only intentional record change to existing data:** 7 legacy rows (audits 1–7) had `xbrl_accuracy` changed `95.0 → NULL`. Every other existing column value is byte-identical to the backup. Audit 15 (unknown ticker) was already `NULL` and stays `NULL`.
- **New rows** are additive only: 4 test accounts (2 from the API workflow, 2 `proto_ui_d_*` because the browser suite was run twice) and audits 23–34 with their metrics, logs and documents.
- Post-migration accuracy distribution: `NULL × 9` (audits 1–7, 15, 26), `91.4 × 2`, `93.3 × 7`, `100.0 × 16`.
- `Foreign key` enforcement is not declared on the schema, but the report is included for completeness; there are zero orphaned metrics/logs.

**Reversibility.** `%TEMP%\auditor-stabilization-backup.db` is the exact pre-migration database. To roll back the data change: stop the backend, replace `backend/auditor.db` with that file, restart. No code change is required to read the old rows.

---

## 8. Observed test flakiness (disclosed)

- **Browser harness race (first main run: 16/17).** The history check read `document.body.innerText` as soon as the static page heading appeared, before the async history request rendered the table. The screenshot taken immediately after showed the AAPL row and the `Approved` badge correctly. The harness now waits for the row before asserting; the product code was not at fault and was not changed. Re-run: **17/17**.
- **One transient Vitest failure.** A full `npm test` run executed immediately after editing `StatusBadge.jsx` reported `1 failed | 11 passed`; the next full run reported `53 passed (53)`, and an isolated `AuditReviewPage.test.jsx` run passed. The failing file was not captured in the output, so the cause is unproven (most likely a load/timing flake in this environment). It did not reproduce in two subsequent runs. This is disclosed rather than hidden.

---

## 9. Files changed

| File | Change |
| --- | --- |
| `backend/app/core/config.py` | B1 path resolution; B2 `.env` loader; `APP_ENV` production guard; `ALLOWED_ORIGINS`, upload-size settings preserved |
| `backend/app/database.py` | B5 nullable `xbrl_accuracy` (schema + `ALTER TABLE`) and idempotent placeholder migration |
| `backend/app/services/audit_service.py` | B1 uses the central `UPLOAD_DIR`; B6 policy documented in the docstring |
| `backend/seed_data.py` | B4 ASCII output, idempotent account/filing seeding |
| `backend/tests/test_stabilization_regressions.py` | **new** — 15 regression tests (B1, B2, B5, B6) |
| `frontend/src/utils/status.js` | **new** — canonical status labels |
| `frontend/src/components/common/StatusBadge.jsx` | **new** — shared badge (colour/icon from the same status key) |
| `frontend/src/pages/HistoryPage.jsx` | B7 uses `StatusBadge`; removed duplicate switch |
| `frontend/src/pages/AuditReviewPage.jsx` | B7 badge wording via `statusLabel` |
| `frontend/src/pages/DashboardPage.jsx` | B7 recent-filing status via `statusLabel` |
| `frontend/src/utils/status.test.js` | **new** — 4 tests |
| `frontend/src/pages/HistoryPage.test.jsx` | +1 status-consistency test |
| `frontend/src/pages/DashboardPage.test.jsx` | +1 NULL/legacy accuracy exclusion test; updated expected status text |
| `README.md` | B3 quickstart, environment contract, approval policy |
| `.env.example` | B2 accurate, documented template |
| `.gitignore` | B8 uploads and SQLite sidecar files |

**Preserved, untouched Phase 5 WIP**

- Modified before this task and **not edited by it:** `backend/app/main.py` (CORS now reads `ALLOWED_ORIGINS`, which the new config provides).
- Untracked Phase 5 artifacts left exactly as found: `backend/Dockerfile`, `docker-compose.yml`, `frontend/Dockerfile`, `frontend/nginx.conf`, `pytest.ini`, `backend/tests/test_phase5_regression.py`, `PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md`.
- `.env.example` and `config.py` were already part of the Phase 5 working set; they were extended here for B1/B2 rather than moved into a stabilization-only file.

---

## 10. Git status and commit decision

```
 M .gitignore
 M README.md
 M backend/app/core/config.py
 M backend/app/database.py
 M backend/app/main.py                  (pre-existing Phase 5 WIP, untouched)
 M backend/app/services/audit_service.py
 M backend/seed_data.py
 M frontend/src/pages/AuditReviewPage.jsx
 M frontend/src/pages/DashboardPage.jsx
 M frontend/src/pages/DashboardPage.test.jsx
 M frontend/src/pages/HistoryPage.jsx
 M frontend/src/pages/HistoryPage.test.jsx
?? .env.example                         (pre-existing Phase 5 WIP, rewritten for B2)
?? PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md
?? backend/Dockerfile
?? backend/tests/test_phase5_regression.py
?? backend/tests/test_stabilization_regressions.py
?? docker-compose.yml
?? frontend/Dockerfile
?? frontend/nginx.conf
?? frontend/src/components/common/StatusBadge.jsx
?? frontend/src/utils/status.js
?? frontend/src/utils/status.test.js
?? PRE_PHASE5_STABILIZATION_REPORT.md
?? pytest.ini
```

**Decision: leave everything uncommitted.**

The stabilization edits cannot be cleanly separated from the preserved Phase 5 work:

1. `backend/app/core/config.py` and `.env.example` are Phase 5 WIP files whose existing content (`ALLOWED_ORIGINS`, upload limit, env template) is interleaved with the B1/B2 fix, so committing them would commit Phase 5 content.
2. `backend/app/main.py` (untracked-in-time Phase 5 change) imports `ALLOWED_ORIGINS` from that same config; a partial commit would leave an inconsistent tree.
3. `README.md` documents `pytest.ini`, which is itself untracked Phase 5 work.
4. Separating hunks would require partial staging of files that are mid-implementation, which risks dropping Phase 5 work — explicitly forbidden.

Nothing was staged, committed, amended or pushed. The working tree contains the verified stabilization state plus the untouched Phase 5 WIP.

---

## 11. Verified startup instructions

From the repository root, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# optional configuration
Copy-Item .env.example .env      # edit values; process env still wins

# optional demo data (idempotent)
python backend\seed_data.py

# backend (must run from backend\)
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

Second terminal:

```powershell
cd frontend
npm install
npm run dev
```

- API: `http://localhost:8000/api` · Docs: `/docs` · Health: `/health`
- UI: `http://localhost:5173` (proxies `/api` to `:8000`; override with `VITE_PROXY_TARGET`)
- Demo login: `auditor@example.com` / `Password123!`
- Tests: `python -m pytest -q`, `cd frontend; npm test`, `npm run build`
- Defaults with no `.env`: `backend/auditor.db`, `backend/uploads`, development JWT secret.
- Relative `DATABASE_PATH`/`UPLOAD_DIR` are resolved against the repo root; absolute values are used verbatim.
- `APP_ENV=production` with the development `SECRET_KEY` now refuses to start.

---

## 12. Limitations and residual risks

- **No clean-machine dependency install was re-run.** The Python/Node startup and test commands were verified with the environment's already-installed packages (`%TEMP%\ffa-deps` + existing `node_modules`); `pip install -r backend/requirements.txt` / a brand-new venv was not executed here.
- **Docker/Compose is unverified.** Phase 5 was out of scope. `docker-compose.yml` sets a committed placeholder `SECRET_KEY` and does not set `APP_ENV=production`; rotate the secret and decide `APP_ENV` before any real deployment. The Docker images were not built or run.
- **Production serving path unverified.** The SPA was exercised through the Vite dev proxy, not the Nginx image.
- **Live SEC network path untested.** XBRL results come from the curated cache (and live HTTP error handling is unit-tested with mocks). A fresh ticker outside the cache returns `UNAVAILABLE` and now stores `xbrl_accuracy = NULL` (verified with `ZZZZ`).
- **Residual legacy accuracy.** Audits 8–11 predate reporting periods but carry `100.0`. They came from a real cached MSFT reconciliation, so the migration deliberately left them; unlike the `95.0` default they cannot be proven to be placeholders. Their effect on the dashboard is genuine-looking data, not fabricated.
- **OCR is still not implemented** (scanned/image-only PDFs are rejected) and implicit scale detection remains the documented Phase 4 limitation; both are outside stabilization scope.
- **Leftover B1 artifacts remain on disk.** `backend/app/auditor.db` (demo data from the buggy default) and `backend/app/uploads/` were not deleted, per the no-destruction constraint. Recommend a manual, reviewed cleanup after Phase 5 planning.
- **Additive test data in the real DB.** Verification created four accounts `proto_*@test.local` (IDs 11–14), audits 23–34 and their documents/logs. Existing rows were not modified except the 7 intentional `95.0 → NULL` values. The pre-migration backup is the rollback path.
- **Pre-existing deprecation warnings** (`datetime.utcnow()`) remain; not fixed in this scope.

---

## 13. Phase-wise verification matrix

| Phase | Scope | Status | Evidence |
| --- | --- | --- | --- |
| **Phase 1** | Project base: FastAPI app, SQLite models/repositories, initial UI shell (commit `48b970d`) | **COMPLETE** | Imports clean, schema creates from `init_db()`, health endpoint 200, existing tests pass |
| **Phase 2** | JWT auth, PBKDF2 hashing, validation engine, review console, owner/role authorization | **COMPLETE** | 102 backend tests pass, including auth/authorization suites; API checks 39/39 (401/403, cross-owner denial, role restrictions) |
| **Phase 3** | Frontend/backend integration: AuthContext, API client, Dashboard/History/Review wiring | **COMPLETE** | 53 frontend tests, 12 files; browser 17/17 + 4/4; build OK |
| **Phase 4** | PDF upload/extraction, SEC XBRL reconciliation, audit trail, metric corrections | **COMPLETE** | Upload/extraction/edit/approve/reject/trail checks pass in API (39/39) and browser (17/17); XBRL 93.3%/100%/unavailable all exercised |
| **Pre-Phase-5 stabilization** | B1–B8 | **COMPLETE** | This report; 15 backend + 6 frontend regression tests; documented startup verified |
| **Phase 5** | Docker, Nginx, deployment, production security hardening | **NOT STARTED** | Pre-existing uncommitted artifacts (`backend/Dockerfile`, `docker-compose.yml`, `frontend/Dockerfile`, `frontend/nginx.conf`, `pytest.ini`) left untouched and unverified; no build, no deploy |

No item is **BLOCKED** and none is **PARTIALLY COMPLETE** within the stabilization scope. The two stated caveats — Docker/Compose verification and the pre-Phase-4 `100.0` rows — are documented explicitly in §12 rather than counted as incomplete stabilization work.

---

## 14. Stop point

Stabilization is finished and re-verified. Per the task boundary:

- Phase 5 has not been started.
- Nothing has been committed, pushed, amended or reset.
- The real database was backed up before the migration and before the verification workflows; existing rows are intact except the seven intentional `95.0 → NULL` accuracy corrections.

Awaiting approval before any commit strategy decision or Phase 5 work.
