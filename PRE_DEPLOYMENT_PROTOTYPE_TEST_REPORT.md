# Pre-Deployment Prototype Test Report

**Project:** Human-in-the-Loop Financial Filing Auditor Agent (`E:\financial-filing-auditor`)
**Scope:** Testing only. Verify every implemented feature through the real UI and backend, document defects, and assess readiness for Phase 5.
**Date:** 2026-12-01
**Branch / HEAD:** `main` @ `161c8ba` (docs phase-4). Phase 1–4 commits untouched; Phase 5 working-tree files left exactly as found.
**Verdict:** The application is **functionally ready for Phase 5** — the full filing workflow (intake → extraction → validation → XBRL reconciliation → human review → audit trail → history/dashboard) works end to end, and all 87 backend + 47 frontend tests pass. However, **the documented local quickstart does not work on a clean machine** because of four defects in configuration/documentation (B1–B4 below). Those are pre-deployment blockers for onboarding and container/CI setup, not for the audit logic itself.

---

## 1. What was and was not done

Done:

- Ran the full backend test suite, frontend test suite and production build.
- Started the real backend and the real Vite frontend and drove them with a scripted Playwright browser (Chromium) plus a 39-check live HTTP workflow.
- Verified every documented feature through the actual GUI and API, including invalid inputs, permissions, and negative cases.
- Backed up the real database before testing: `%TEMP%\auditor-pre-verification-backup.db`.

Not done (per instructions):

- No source code was modified. No bug was fixed.
- No deployment, no commit, no push, no Phase 5 work.
- No database reset or destructive command. Data added during testing was **additive only** (new test users/audits, plus the README-documented demo senior auditor).
- No secrets or environment values were printed.

---

## 2. Environment used

| Item | Value |
| --- | --- |
| OS | Windows (win32) |
| Python | 3.14.4 (system; the tests also run on the repo's expected 3.12 APIs) |
| Node / npm | v26.13.1 / 11.20.0 |
| Backend deps | Installed in a scratch path (`%TEMP%\ffa-deps`) because the repo ships **no venv and no install step**; `pdfplumber`/`pypdf` were not present in the default interpreter. |
| Frontend | Vite 5.4.21 dev server, React 18 |
| Browser automation | Playwright 1.65.1 (Chromium 1255) from the npx cache |
| Real database | `E:\financial-filing-auditor\backend\auditor.db` — 11 pre-existing audits, 4 pre-existing users |
| Backup | `%TEMP%\auditor-pre-verification-backup.db` |

### Running servers (left running for inspection)

| Service | URL | Notes |
| --- | --- | --- |
| Frontend | http://localhost:5173 | Vite dev server, proxies `/api` → `:8000` |
| Backend | http://localhost:8000 | Swagger at `/docs` (HTTP 200), health at `/health` |
| Health payload | `{"status":"healthy","service":"auditor-backend"}` | |

**Important:** the backend currently running was started with an explicit workaround because of defect **B1**:

```powershell
$env:DATABASE_PATH="E:\financial-filing-auditor\backend\auditor.db"
$env:UPLOAD_DIR="E:\financial-filing-auditor\backend\uploads"
cd backend
uvicorn app.main:app --reload --port 8000
```

Without those two variables the application silently uses a **different** database (see B1).

---

## 3. How to run locally (commands verified during this test)

### 3.1 Correct commands (as verified)

```powershell
# one-time dependency install (README omits this)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# backend - must run from inside backend/, imports are app.*
cd backend
$env:DATABASE_PATH="E:\financial-filing-auditor\backend\auditor.db"
$env:UPLOAD_DIR="E:\financial-filing-auditor\backend\uploads"
uvicorn app.main:app --reload --port 8000

# frontend - second terminal
cd frontend
npm install
npm run dev
```

### 3.2 What the README actually says, and what happens

| README command | Result |
| --- | --- |
| `python backend/seed_data.py` | **FAILS** on a Windows console: `UnicodeEncodeError: 'charmap' codec can't encode character '\U0001f331'` (B4). It also seeds the wrong database because of B1. |
| `uvicorn backend.app.main:app --reload --port 8000` (from repo root) | **FAILS**: `ModuleNotFoundError: No module named 'app'` (B3). Works only if `PYTHONPATH` includes `backend\`. |
| `cd frontend; npm install; npm run dev` | Works. |

The README also has **no backend dependency-install step**, no virtualenv step, and no mention of `DATABASE_PATH`/`UPLOAD_DIR`. On a fresh clone the quickstart therefore cannot succeed as written.

---

## 4. Automated test results (exact)

Run from the repository root with `PYTHONPATH` pointing at the backend (and the scratch deps folder, only because this machine has no project venv).

### 4.1 Backend — `pytest`

```
87 passed, 120 warnings in 13.02s
```

Per file (all green):

| Test file | Result |
| --- | --- |
| `test_audit_api.py` | 2 passed |
| `test_document_parser.py` | 3 passed |
| `test_phase2_authorization.py` | 17 passed |
| `test_phase2_hardening.py` | 11 passed |
| `test_phase3_integration.py` | 11 passed |
| `test_phase4_audit_trail.py` | 4 passed |
| `test_phase4_document_processing.py` | 14 passed |
| `test_phase4_xbrl.py` | 12 passed |
| `test_phase5_regression.py` | 5 passed |
| `test_security.py` | 3 passed |
| `test_validation_engine.py` | 3 passed |
| `test_xbrl_service.py` | 2 passed |

The tests use a temporary `DATABASE_PATH`/`UPLOAD_DIR` set before the app import, so the real prototype database was never touched by the suite. Confirmed.

### 4.2 Frontend — `vitest`

```
47 passed (11 test files)
```

### 4.3 Production build — `vite build`

```
vite v5.4.21 building for production...
1488 modules transformed.
built successfully
```

Backend server log for the whole live session: **120 × 200, 16 × 201, 7 × 400, 4 × 401, 8 × 403, 0 × 500, no tracebacks**. The 7 × 400 are the intentional invalid-upload cases; 401/403 are the intentional permission cases.

---

## 5. Live API verification — 39 checks, 39 PASS, 0 FAIL

Executed against the running app through the Vite proxy (`http://localhost:5173/api`), i.e. the same path the browser uses.
Evidence JSON: `%TEMP%\ffa-prototype-api-results.json`

| # | Check | Status |
| --- | --- | --- |
| 1 | Backend health | PASS |
| 2 | Frontend → backend proxy | PASS |
| 3 | Register auditor A | PASS |
| 4 | Register auditor B | PASS |
| 5 | Login auditor A | PASS |
| 6 | Session refresh (`/me`) | PASS |
| 7 | Bad password rejected (401) | PASS |
| 8 | New auditor dashboard starts empty | PASS |
| 9 | Upload valid PDF filing | PASS |
| 10 | Metric extraction values (10 metrics) | PASS |
| 11 | Units and periods (`USD`, `USD/share`, `September 30, 2023`) | PASS |
| 12 | Document page count and text preview | PASS |
| 13 | Persisted audit detail matches upload | PASS |
| 14 | Reject non-PDF extension | PASS |
| 15 | Reject empty PDF | PASS |
| 16 | Reject corrupt PDF | PASS |
| 17 | Reject scanned/image-only PDF honestly | PASS |
| 18 | Reject PDF with no financial metrics | PASS |
| 19 | Reject oversized upload (> 50 MB) | PASS |
| 20 | Reject unauthenticated upload (401) | PASS |
| 21 | Failed uploads create no audit rows | PASS |
| 22 | SEC XBRL reconciliation (cached official facts, 100.0%, 9/9 matched) | PASS |
| 23 | XBRL percentage differences and metric aliases | PASS |
| 24 | Edit metric preserves original value | PASS |
| 25 | Audit trail records the correction | PASS |
| 26 | Approve filing | PASS |
| 27 | Audit trail is append-only (no update/delete endpoint) | PASS |
| 28 | Negative / parenthesized values parsed with correct sign | PASS |
| 29 | Missing metrics are not fabricated | PASS |
| 30 | Unavailable SEC data is explicit (unknown ticker `ZZZZ` → `data_available=false`, `overall_accuracy=null`) | PASS |
| 31 | Reject a different filing | PASS |
| 32 | Auditor B cannot read/modify auditor A filing (403) | PASS |
| 33 | History isolation between auditors | PASS |
| 34 | Protected routes require authentication (401) | PASS |
| 35 | Role restriction: `auditor` cannot create privileged users (403) | PASS |
| 36 | Senior auditor can read across owners | PASS |
| 37 | Senior auditor can submit cross-owner review | PASS |
| 38 | Role restriction: `senior_auditor` cannot create users (403) | PASS |
| 39 | Dashboard/history reflect real backend data | PASS |

Representative XBRL payload (audit 20, official cached Apple 2023 10-K facts):

| Metric | Extracted | SEC XBRL | Diff | Status |
| --- | --- | --- | --- | --- |
| Total Revenue | 383,285,000,000 | 383,285,000,000 | 0.00% | EXACT_MATCH |
| Net Income | 96,995,000,000 | 96,995,000,000 | 0.00% | EXACT_MATCH |
| Operating Cash Flow | 110,543,000,000 | 110,543,000,000 | 0.00% | EXACT_MATCH |
| Total Assets | 352,583,000,000 | 352,583,000,000 | 0.00% | EXACT_MATCH |
| Total Liabilities | 290,437,000,000 | 290,437,000,000 | 0.00% | EXACT_MATCH |
| Shareholders' Equity | 62,146,000,000 | 62,146,000,000 | 0.00% | EXACT_MATCH |
| Cash and Cash Equivalents | 29,965,000,000 | — | — | NO_XBRL_REFERENCE |
| Gross Profit | 169,148,000,000 | 169,148,000,000 | 0.00% | EXACT_MATCH |
| Operating Income | 114,301,000,000 | 114,301,000,000 | 0.00% | EXACT_MATCH |
| Diluted EPS | 6.13 | 6.13 | 0.00% | EXACT_MATCH |

`source=SEC_EDGAR_CACHED`, `overall_accuracy_percentage=100.0`, `total_metrics_compared=9`, `matched_metrics_count=9`. The missing cash reference is reported as a gap, not hidden or faked.

---

## 6. Browser (real UI) verification

Driven with Chromium through http://localhost:5173. Screenshots: `%TEMP%\ffa-prototype-screens\` (18 captures).
Evidence JSON: `%TEMP%\ffa-prototype-browser-results.json`, `%TEMP%\ffa-prototype-browser-followup.json`.

### 6.1 Main workflow run — 15 PASS, 2 FAIL (both explained below)

| Feature driven through the UI | Result | Evidence |
| --- | --- | --- |
| Unauthenticated `/` redirects to `/login` | PASS | `url=…/login`, sign-in form rendered |
| Register a new auditor | PASS | auto signed in, dashboard `0` filings, empty state |
| Session survives page refresh | PASS | JWT restored, dashboard re-rendered |
| Upload PDF that trips validation | PASS | audit 19, `PENDING_REVIEW`, "Human Review Checkpoint Active", review controls present |
| Metrics, units, period, pages, preview render | PASS | 10 metrics, `$383.29 Billion`, `Period: September 30, 2023`, `USD`, `1 page(s)`, text preview |
| SEC XBRL tab renders reconciliation | PASS | `Overall Accuracy: 93.3%`, variance column, cash `NO_XBRL_REFERENCE` |
| Edit metric, original preserved | PASS | `Auditor Edited`, `$100.00 Billion`, `Original: $97.00 Billion` |
| Approve & finalize | PASS | success message, `AUDIT APPROVED`, original value still visible |
| Audit trail shows correction + approval | PASS | `METRIC_CORRECTED`, `AUDIT_APPROVED`, reviewer email |
| Invalid files blocked in UI | PASS | `.txt` blocked client-side; corrupt PDF shows "Unable to read or parse PDF"; stays on form |
| Logout clears session and re-protects routes | PASS | redirected to `/login`, direct `/dashboard` blocked |
| Auditor B cannot open auditor A's filing | PASS | "You do not have permission to access this audit." + "Failed to Load Audit"; no metrics leaked |
| Senior auditor sees cross-owner queue | PASS | role `SENIOR_AUDITOR`, 17+ filings |
| Senior auditor opens another owner's filing | PASS | review page loads |
| Reject a filing | PASS | `REJECTED`, "Filing has been marked as REJECTED" |
| **History lists the completed filing** | **FAIL (automation assertion only)** | First run checked for uppercase `APPROVED` before the row painted. The captured screenshot proves the row renders "Approved". Re-verified PASS in the follow-up run (3 rows, approved + rejected visible). |
| **Human review offered for a clean filing** | **FAIL (wrong test expectation)** | The clean PDF is auto-approved at intake by design (`PENDING_REVIEW if requires_review else APPROVED`), so Modify/Approve/Reject are hidden. See observation O1. |

### 6.2 Follow-up UI run — 4 PASS, 0 FAIL

| Feature | Result | Evidence |
| --- | --- | --- |
| History lists all filings with statuses | PASS | 3 rows for auditor D, approved and rejected both present |
| Dashboard stats derive from backend data | PASS | total 3, pending 0, approved 2, average `95.5%` |
| Ticker / EDGAR intake (`Launch Agent Audit`) | PASS | audit 22 created, review page loaded with curated metrics |
| Sidebar "Human Review" link works without an id | PASS | `/audit/review` loads a reviewable sample instead of erroring |

No JavaScript page errors were captured in either run.

---

## 7. Feature-by-feature status

| # | Feature | Status | Notes |
| --- | --- | --- | --- |
| 1 | Register auditor | PASS | UI + API |
| 2 | Login / demo credentials | PASS | |
| 3 | JWT session + `/me` refresh | PASS | |
| 4 | Logout | PASS | |
| 5 | Protected route redirect | PASS | |
| 6 | Role model (`auditor`, `senior_auditor`) | PASS | privilege escalation blocked both ways |
| 7 | Cross-owner isolation | PASS | 403 API + permission page in UI |
| 8 | Senior cross-owner review | PASS | |
| 9 | Ticker/EDGAR intake | PASS | |
| 10 | PDF upload intake | PASS | |
| 11 | Upload validation (type/size/corrupt/empty/scanned/no-metrics) | PASS | 7/7 rejected with clear messages |
| 12 | No audit created on failed upload | PASS | |
| 13 | Financial metric extraction (10 metrics) | PASS | values match source exactly |
| 14 | Units and fiscal periods | PASS | |
| 15 | Page count + document text preview | PASS | |
| 16 | Negative / parenthesized numbers | PASS | |
| 17 | Missing metrics not fabricated | PASS | |
| 18 | Confidence threshold rule (< 0.85 flags) | PASS | live via ticker fixtures |
| 19 | Balance-sheet identity rule | PASS | live: planted Assets ≠ Liabilities + Equity → review required |
| 20 | YoY > 30% anomaly rule | PASS | covered by `test_validation_yoy_anomaly`; no live filing isolated this rule |
| 21 | Human-review checkpoint banner | PASS | |
| 22 | Metric correction with original preserved | PASS | |
| 23 | Approve workflow | PASS | |
| 24 | Reject workflow | PASS | |
| 25 | Append-only audit trail | PASS | no update/delete surface |
| 26 | SEC XBRL reconciliation (cached facts) | PASS | 100.0%, 9/9, per-metric variance |
| 27 | XBRL honest unavailability (unknown ticker) | PASS | `null` accuracy, `UNAVAILABLE` |
| 28 | XBRL cash gap reported, not faked | PASS | `NO_XBRL_REFERENCE` |
| 29 | Live SEC EDGAR network fetch | BLOCKED | not exercised in this run (cache path used); covered only by mocked unit tests |
| 30 | Audit history | PASS | |
| 31 | Dashboard statistics | PASS | |
| 32 | API docs (`/docs`) | PASS | HTTP 200 |
| 33 | Backend tests | PASS | 87/87 |
| 34 | Frontend tests | PASS | 47/47 |
| 35 | Production frontend build | PASS | |
| 36 | Local run exactly as documented in README | FAIL | B1, B3, B4 |
| 37 | Docker Compose / nginx path | BLOCKED | Phase 5 files are uncommitted WIP; not started per instructions |

---

## 8. Bugs found

No source file was changed. Each item lists reproduction, expectation, actual behaviour, and a suggested fix for a later task.

### B1 — Database and upload paths resolve one directory too deep (High)

**Where:** `backend/app/core/config.py` lines 8–19.

```python
BASE_DIR    = Path(__file__).resolve().parent.parent.parent   # -> backend/
BACKEND_DIR = Path(__file__).resolve().parent.parent          # -> backend/app/
DATABASE_FILE = os.getenv("DATABASE_PATH", str(BACKEND_DIR / "auditor.db"))
UPLOAD_DIR    = os.getenv("UPLOAD_DIR",    str(BACKEND_DIR / "uploads"))
```

`config.py` lives in `backend/app/core/`, so `parent.parent` is `backend/app`, not `backend`. `BASE_DIR` already computes the correct `backend/` but is unused.

**Reproduce:** start the backend with no `DATABASE_PATH`/`UPLOAD_DIR` and sign in as `auditor@example.com`.

**Expected:** the app reads `backend/auditor.db` (11 prototype audits, 4 users).

**Actual:** it reads/creates `backend/app/auditor.db` and writes uploads to `backend/app/uploads`. The demo login succeeded against this second database and the senior history showed only **2** MSFT audits. After restarting with explicit variables the same account showed all **11** audits, proving the split.

**Impact:** silent split-brain data. A user who starts the app one way and later sets `DATABASE_PATH` “loses” their filings; uploads and database can disagree (documents missing next to audits). This is the single most dangerous item before deployment.

**Suggested fix:** `BACKEND_DIR = BASE_DIR` (or `parent.parent.parent`), and make relative `DATABASE_PATH`/`UPLOAD_DIR` resolve against `BASE_DIR` instead of the process CWD.

**Current state:** `backend/app/auditor.db` (pre-existing demo data from 2026-11-27/29, plus one senior account created while diagnosing) was left in place; it was not deleted or reset. `backend/app/uploads` was created by the default run and is empty except what those flows wrote.

### B2 — `.env` is never loaded (Medium)

**Where:** no `dotenv`/`load_dotenv` call anywhere under `backend/app/`; `python-dotenv` is not in `backend/requirements.txt`. Yet `.env.example` ships and documents `SECRET_KEY`, `DATABASE_PATH`, `UPLOAD_DIR`, `ALLOWED_ORIGINS`.

**Reproduce:** create `.env` with `DATABASE_PATH=…` and start the backend without exporting it — the value is ignored.

**Expected:** the template file is usable as-is.

**Actual:** only OS environment variables are read. Docker/CI also never get `.env` semantics, so `.env.example` is misleading.

**Suggested fix:** either load the root `.env` in `config.py` (add `python-dotenv`) or document explicitly that variables must be exported / injected.

### B3 — README backend start command fails from the repo root (High for onboarding)

**Documented:** `uvicorn backend.app.main:app --reload --port 8000`

**Actual:** `ModuleNotFoundError: No module named 'app'` — `backend/app/main.py` imports `from app.core.config import …`, which only resolves when `backend/` is on `sys.path`. The command only worked in this session when `PYTHONPATH` included `E:\financial-filing-auditor\backend`.

**Also missing from README:** `pip install -r backend/requirements.txt`, any virtualenv step, and the `DATABASE_PATH`/`UPLOAD_DIR` requirement.

**Suggested fix:** document `cd backend` + `uvicorn app.main:app --reload --port 8000`, add the pip/venv step, and mention the two path variables.

### B4 — `python backend/seed_data.py` crashes on Windows before seeding anything (Medium)

**Reproduce:** run the documented command in a normal Windows console.

**Actual:**

```
UnicodeEncodeError: 'charmap' codec can't encode character '\U0001f331' in position 0
```

The first `print()` uses an emoji; the console is cp1252, so the script aborts before `init_db()`. No demo rows are created. (In this session the seeder was **not** re-run with a workaround, and no demo audits were added to the real database.)

**Suggested fix:** ASCII-only log strings (or force UTF-8 stdout), and make the seeder write to the same DB the server uses (depends on B1).

### B5 — Legacy audits carry a hard-coded XBRL accuracy of 95.0 (Low, data only)

Audits 1–7 (pre-Phase-4 rows, `document_id = NULL`) all have `xbrl_accuracy = 95.0` although no reconciliation exists for them. They are included in the dashboard's "Avg SEC XBRL Accuracy" for their owners and shown as "XBRL Ground-Truth Match: 95.0%" on the review page.

**Impact:** cosmetic/historical honesty issue; it contradicts the project's "no fabricated metrics" rule for legacy rows. Current code does not invent these values.

**Suggested fix:** a additive migration or reporting filter that treats `document_id IS NULL` legacy rows as "not reconciled (`—`)". Do **not** reset the table.

### B6 — Same filing is auto-approved via PDF but requires review via ticker intake (Low, consistency)

An Apple FY2023 10-K uploaded as PDF with balanced figures is stored `APPROVED` with no human step. The identical company/year via "Launch Agent Audit" is stored `PENDING_REVIEW`, because the curated fixtures deliberately include low-confidence metrics (0.69–0.78) and a prior-year comparison. Both behaviours match the code and tests, but the decision differs by intake channel for the same filing.

**Suggested fix (product decision, not code bug):** document the rule (“auto-approve only when every metric is above the confidence threshold and all identities hold”) or always require review for SEC-sourced audits.

### B7 — Status casing is inconsistent between pages (Low, cosmetic)

History renders "Approved"/"Rejected"/"Pending" (title case); the review page renders "AUDIT APPROVED"; the API returns `APPROVED`. This is only a display inconsistency, but it broke a strict automated assertion until it was relaxed. Worth pinning in tests/documentation.

---

## 9. Observations and risks (not defects)

- **O1 — Human-in-the-loop is conditional by design.** `execute_audit()` sets `APPROVED` when the validation engine raises no flags, so clean filings are finalized without a human and their review controls are hidden. This is intentional and covered by tests (`requires_human_review is False`), but it means the “human checkpoint” is a *flag-driven* gate, not a mandatory sign-off. Product wording (README: “human-in-the-loop review checkpoints”) should make that explicit.
- **O2 — Two intake paths, two data sources.** `mock_data.py` is a curated fixture set keyed by ticker/year; PDF upload uses real extraction. Both reach the same review/audit-trail pipeline, but their confidence profiles differ (see B6).
- **O3 — Uploads directory is not git-ignored.** 10 PDF test artifacts (about 20 KB total) now sit in `backend/uploads/`, which appears as untracked (`?? backend/uploads/`) in git status and would be committed by `git add -A`. Everything else in the working tree is unchanged Phase 5 WIP. Files were left in place because audits 12–22 reference them.
- **O4 — Test data is additive.** The real DB now contains 6 extra test accounts (`proto_*@test.local`, password `Prototype123!`) and audits 12–22 created by these tests, plus the README-documented demo senior `auditor@example.com` / `Password123!` (seeded because it was missing). Nothing existing was modified or deleted; audit 13 was approved by the senior account during the cross-owner review test, which is itself the tested behaviour.
- **O5 — No 500s.** Across the whole session the backend returned zero 5xx responses and logged no tracebacks.
- **O6 — Accuracy display.** `formatAccuracy()` prints the stored value verbatim (`100.0%`, `93.3%`, `N/A`), while the dashboard rounds to one decimal (`95.5%`). Harmless, but the two views can look inconsistent for unrounded values.

---

## 10. Untestable items

| Item | Why | How to test later |
| --- | --- | --- |
| Live SEC EDGAR network fetch | The run used the cached official snapshot (`SEC_EDGAR_CACHED`); no live sec.gov call was forced. Unit tests mock the HTTP layer. | Delete/relocate the cache or set the service to live mode and reconcile a ticker not in the cache, with network access. |
| OCR of scanned/image-only filings | OCR is not implemented; the app correctly rejects such PDFs. | Out of current scope; verify the rejection message instead (done). |
| Docker Compose / nginx deployment path | Phase 5 files are uncommitted work in progress and Phase 5 must not be started. | After Phase 5 begins: `docker compose up --build`, then run this same feature matrix against the container. |
| Multi-user concurrency / load | Single-session functional testing only. | Load test with concurrent reviewers on the same audit. |
| Long-term token expiry and refresh rotation | Token TTL is 24 h; rotation not exercised. | Set a short `ACCESS_TOKEN_EXPIRE_MINUTES` and observe expiry handling. |

---

## 11. Is the full filing workflow working?

Yes. End to end, through the real UI:

1. Register / sign in (JWT, persistent session, protected routes).
2. Create an audit either from the ticker intake or by uploading a real 10-K PDF (with a document preview).
3. Extraction produces 10 financial metrics with values, units, fiscal period, page count and text preview that match the source filing exactly.
4. The validation engine runs confidence, YoY and balance-sheet rules and routes the filing to `PENDING_REVIEW` when anything is flagged.
5. The reviewer can edit a metric (original value retained), approve, or reject.
6. SEC XBRL reconciliation compares against official cached company facts, reports exact variances, and honestly reports a missing fact instead of inventing one.
7. Every action lands in an append-only audit trail with reviewer identity.
8. History and dashboard reflect the real backend state; other auditors cannot see or modify the filing; a senior auditor can review across owners.
9. Invalid, corrupt, empty, scanned, oversized, non-PDF and metric-less files are rejected with clear messages and create no audit.

The only workflow-level caveat is O1 (auto-approval of clean filings), and the only operational caveats are B1–B4.

---

## 12. Phase 5 readiness

**Ready to start Phase 5 — yes, with four fixes first.**

Blocking for a clean deployment / fresh-clone experience:

1. **B1** — fix `BACKEND_DIR` and make relative paths CWD-independent. Required before any deployment or data migration, otherwise production and local data differ silently.
2. **B3** — correct the README start command and add venv/pip/env-var instructions.
3. **B4** — make `seed_data.py` Windows-console safe (and point it at the right DB via B1).
4. **B2** — decide and document `.env` behaviour (load it or state that it is not loaded) so Docker/CI are unambiguous.

Recommended before going live, non-blocking for Phase 5:

- Reconcile legacy `xbrl_accuracy = 95.0` rows honestly (B5).
- Add `backend/uploads/` to `.gitignore` (O3) so uploaded filings never get committed.
- Pin the status casing used by history vs. the review page (B7).
- Document the flag-driven human-review rule (O1) and the difference between intake channels (B6).

Nothing in the tested audit logic, authorization model, extraction, validation or XBRL reconciliation is failing. The 87 backend and 47 frontend automated tests pass, the production build succeeds, and both manual suites (39 API checks, 19 browser checks) were green after accounting for the two incorrect automation expectations described in section 6.1.

---

## Appendix — evidence locations (temporary, outside the repo)

| Artifact | Path |
| --- | --- |
| API checks JSON (39) | `%TEMP%\ffa-prototype-api-results.json` |
| Browser checks JSON (17) | `%TEMP%\ffa-prototype-browser-results.json` |
| Browser follow-up JSON (4) | `%TEMP%\ffa-prototype-browser-followup.json` |
| Screenshots (18) | `%TEMP%\ffa-prototype-screens\` |
| Pre-test DB backup | `%TEMP%\auditor-pre-verification-backup.db` |
| Test PDF fixtures | `%TEMP%\ffa-prototype-assets\` |
