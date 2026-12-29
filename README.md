# Financial Filing Auditor

**A Human-in-the-Loop Financial Filing Verification and Audit Trail System**

Financial Filing Auditor is a full-stack web application for checking corporate financial filings. It extracts supported financial metrics from text-based PDF filings, identifies the filing's company and reporting period from the document itself, reconciles extracted values against official SEC EDGAR XBRL data when a verified reference is available, and requires a human auditor to review, correct, approve, or reject every filing before approved reports can be exported.

---

## Table of Contents

- [Overview](#overview)
- [Objectives](#objectives)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Local Installation](#local-installation)
- [Start the Backend](#start-the-backend)
- [Start the Frontend](#start-the-frontend)
- [Local URLs](#local-urls)
- [Filing Review Lifecycle](#filing-review-lifecycle)
- [Tests and Production Build](#tests-and-production-build)
- [Security and Data Handling](#security-and-data-handling)
- [Current Scope and Limitations](#current-scope-and-limitations)
- [Planned Future Improvements](#planned-future-improvements)

---

## Overview

Financial filings such as Form 10-K annual reports and Form 10-Q quarterly reports are long, complex documents. Checking figures manually takes time, and an automated extraction can be difficult to trust without seeing where a value came from or whether it matches an independent source.

Financial Filing Auditor brings those steps into one review workspace:

1. Accept a filing as a text-based PDF (or select a supported ticker/year from the included curated dataset).
2. Extract the supported financial metrics that are actually present in the document, with their source snippets and rule-based extraction-confidence scores.
3. Identify company, reporting-period, and currency details from the document rather than asking the user to supply them for PDF uploads.
4. Compare extracted metrics with official SEC EDGAR XBRL company facts when the document can be matched to a verified registrant and reporting period.
5. Flag low-confidence or inconsistent metrics and always place new filings into `PENDING_REVIEW`.
6. Let an authorised human auditor inspect evidence, correct values with a mandatory reason, and approve or reject the filing.
7. Keep an append-only audit trail and allow PDF/CSV exports only after approval.

The tool is a decision-support and audit-record application. It does not replace professional judgment, and a human decision is mandatory.

---

## Objectives

- Reduce manual effort in locating and reading key financial metrics from filing PDFs.
- Report only values that can be extracted from the document or supplied by the curated dataset; never invent missing metrics or accuracy scores.
- Provide transparency through source snippets, validation notes, rule-based extraction confidence, and SEC comparison details.
- Verify company and period identity before attempting SEC reconciliation.
- Enforce human accountability for every filing decision.
- Preserve the original extracted value, reviewer corrections, reasons, and decision history in an append-only audit trail.
- Produce clean PDF and CSV reports containing only approved values.
- Protect the application and stored filings with authentication, role-aware access checks, and safe data-handling practices.

---

## Key Features

- **Financial PDF filing intake** — Upload a text-based PDF up to the configured size limit (default 50 MB). The parser uses `pdfplumber` with a `pypdf` fallback to read text and tables, extracts only supported metrics that it finds, and rejects corrupt, encrypted, image-only, or unsupported files with a clear error. OCR is not implemented, so scanned PDFs are not supported.
- **Document-based company and filing identification** — For PDF intake, company name, reporting year, period end, currency, and any printed CIK, ticker, or entity identifier are read from the document. The PDF form does not inherit a ticker or year from the user. Unknown or fictional companies remain unidentified and are not compared across unrelated periods.
- **SEC EDGAR and XBRL reconciliation** — Requests official SEC EDGAR Company Facts and Submissions data over HTTPS using `httpx` when available. Compares extracted metrics with official XBRL facts only when company identity, reporting period, unit, and fact type are genuinely comparable. If live SEC data is unavailable, the app can use a clearly labelled curated offline snapshot for supported filings; otherwise it reports the comparison as unavailable. It never fabricates facts or an accuracy score.
- **Financial metric comparison and variance analysis** — Shows extracted values alongside SEC values, differences, percentage variance, reporting periods, units, concepts, and explanations. Per-metric comparison statuses distinguish matches, mismatches, non-comparable items, and unavailable SEC data. Reports avoid comparing values from different periods or units.
- **Evidence-based extraction confidence scoring** — PDF confidence is deterministic and rule-based. It considers factors such as statement-page context, label matching, currency and number formatting, layout noise, and source evidence rather than presenting a model-based accuracy claim. Each metric retains its source snippet and validation notes. Overall extraction confidence is shown separately from SEC reconciliation accuracy.
- **Automated validation checks** — Flags metrics for review when extraction confidence is below 0.85, when a year-over-year change exceeds 30% where prior-year data exists, or when the balance-sheet identity `Assets = Liabilities + Equity` differs by more than 5% where the required data is available. Missing data is reported as unavailable rather than replaced with a default value.
- **Human review workflow** — Every new filing enters `PENDING_REVIEW`; no intake path auto-approves a filing. Reviewers inspect the extraction, source snippets, reconciliation details, and audit trail, then save corrections or make a final approval or rejection decision.
- **Corrections, approvals, and rejections** — Saving a correction requires a finite numeric value and a written reason. The first extracted value is preserved as `original_value`. Corrections leave the filing in `PENDING_REVIEW`; approval and rejection are final. Rejection requires a written reason.
- **Audit trail and history** — An append-only chronological trail records intake, validation, corrections, approvals, rejections, and reviewer details, with timestamps. The dashboard and history page summarise filings and review status. Regular auditors see their own filings; senior auditors and administrators can review across owners.
- **Approved-only PDF and CSV exports** — Reports can be generated only for `APPROVED` or `COMPLETED` filings and only when at least one metric is eligible for export. Flagged metrics and metrics rejected during review are excluded; if any metrics are excluded, the report is labelled as partially approved and named accordingly. Exports show the original and approved values for corrections, approval metadata, confidence, and SEC status. Export routes are read-only and follow the same access rules as viewing the filing.
- **Authentication and protected functionality** — Users register or sign in with email and password. Protected API routes require a valid signed JWT, and the frontend restores the session through `/api/auth/me`, attaches the bearer token to API requests, and clears the session on a `401`. Uploaded PDFs, audit records, review decisions, and exports are not anonymously accessible.
- **Timezone-correct timestamps** — Timestamps are stored and normalised as UTC, serialised by the API with an explicit UTC offset, and displayed in the browser's local timezone without hardcoding a region. Generated export reports use UTC timestamps.

---

## Technology Stack

### Frontend

- **React 18** single-page application
- **Vite 5** development server and production bundler
- **React Router 6** for protected and public routes
- **Tailwind CSS 3** for styling
- **Lucide React** for icons
- **Vitest**, **jsdom**, and **Testing Library** for unit and component tests

### Backend

- **Python 3.11+**
- **FastAPI** with **Uvicorn** as the ASGI server
- **Pydantic v2** for request and response schemas
- **SQLite** through Python's built-in `sqlite3` module
- **PBKDF2-HMAC-SHA256** password hashing and HMAC-signed **HS256 JWTs**
- **pdfplumber** and **pypdf** for PDF text/table extraction
- **ReportLab** for PDF report generation, with Python's `csv` module for CSV exports
- **httpx** for SEC EDGAR requests
- **pytest** for backend tests

### Database

- Local **SQLite** database file, created automatically at startup (default: `backend/auditor.db`)
- Stores users, uploaded-document metadata, filing audits, extracted metrics, and append-only audit logs
- The database file and uploaded PDFs are runtime data and are ignored by Git

### SEC Data Integration

- Public **SEC EDGAR Company Facts API** and **Submissions API** at `data.sec.gov`
- Live requests use a configurable descriptive `SEC_USER_AGENT`
- ISO 4217-style currency units, per-share units, fact periods, and duration/instant fact types are handled during comparison
- A curated offline snapshot is used only as an explicitly labelled fallback; unavailable data stays unavailable

---

## Project Structure

```text
financial-filing-auditor/
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI routes and dependencies (auth, audit, export)
│   │   ├── core/                # Configuration, security helpers, UTC time utilities
│   │   ├── models/              # User, audit, metric, document, and log models
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   ├── services/            # Audit orchestration, PDF parsing, identity, XBRL, reports
│   │   ├── database.py          # SQLite schema, repositories, transactions, audit trail
│   │   └── main.py              # FastAPI app, CORS, routers, error handling
│   ├── tests/                   # Pytest suite using an isolated temporary database
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── components/          # Shared layout and audit review components
│   │   ├── context/             # Authentication context and session persistence
│   │   ├── pages/               # Login, register, dashboard, new audit, review, history
│   │   ├── services/            # API client with JWT handling and file downloads
│   │   ├── utils/               # Formatting, status, review-payload, and time helpers
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── package.json
│   ├── vite.config.js
│   ├── vitest.config.js
│   └── Dockerfile
├── docs/                        # Project documentation
├── docker-compose.yml           # Optional container setup
├── .env.example                 # Environment-variable template (contains no real secrets)
├── .gitignore
├── pytest.ini
└── README.md
```

Runtime directories such as `backend/uploads/`, `frontend/dist/`, virtual environments, caches, and SQLite database files are generated locally and ignored by Git.

---

## Prerequisites

| Requirement | Version / Notes |
| --- | --- |
| Python | 3.11 or newer |
| Node.js | 18 or newer (includes npm) |
| Git | Any recent version |
| Network access | Optional for local deterministic tests; needed for live SEC EDGAR requests |
| Operating system | Windows, macOS, or Linux |

No external database server is required for local development. SQLite is created automatically the first time the backend starts.

The examples below use **Windows PowerShell**. On macOS or Linux, activate the virtual environment with `source .venv/bin/activate` and use forward slashes where appropriate.

---

## Local Installation

Run the following commands from the repository root unless a step says otherwise.

### 1. Clone the repository

```powershell
git clone https://github.com/guravsamruddhi2006-maker/miniproject.git financial-filing-auditor
cd financial-filing-auditor
```

### 2. Create and activate a Python virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation for the current session, you can allow it for that session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### 3. Install backend dependencies

```powershell
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

### 4. Install frontend dependencies

```powershell
cd frontend
npm install
cd ..
```

### 5. Optional: configure environment variables

The application has development defaults and runs locally without a `.env` file. To customise settings, copy the template and edit the copy:

```powershell
Copy-Item .env.example .env
```

Never commit `.env` or real secrets. The backend checks the process environment first, then the repository-root `.env`, then `backend/.env`, and finally built-in development defaults.

Common settings:

| Variable | Purpose | Notes |
| --- | --- | --- |
| `APP_ENV` | Runtime mode (`development` or `production`) | In production, the backend refuses to start while the built-in development `SECRET_KEY` is still in use. |
| `SECRET_KEY` | Signs JWT tokens | Set a long, unique secret for shared or production use; never commit it. |
| `DATABASE_PATH` | SQLite database location | Defaults to `backend/auditor.db`; relative paths resolve from the repository root. |
| `UPLOAD_DIR` | Directory for uploaded PDFs | Defaults to `backend/uploads`; relative paths resolve from the repository root. |
| `MAX_UPLOAD_SIZE_MB` | Maximum upload size in MB | Defaults to `50`. |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins | Defaults include local frontend origins on port `5173` and `3000`. |
| `SEC_USER_AGENT` | Descriptive identifier sent to SEC EDGAR | Set a descriptive application/contact string for live SEC requests. |
| `SEC_TIMEOUT_SECONDS` | SEC request timeout | Defaults to `5` seconds. |

Frontend build-time settings:

| Variable | Purpose | Default |
| --- | --- | --- |
| `VITE_API_BASE_URL` | API base URL used by the browser | `/api` |
| `VITE_PROXY_TARGET` | Backend target for the Vite development proxy | `http://localhost:8000` |

No separate database setup or demo-data seeding step is required. The SQLite schema is created automatically on first start. Open the frontend and create your first account on the registration page; public registration always creates a regular `auditor` account.

---

## Start the Backend

Open a terminal in the repository root, activate the virtual environment if it is not already active, and start the API from the `backend` directory:

```powershell
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

Keep this terminal running. The backend must be started from inside `backend/` because its imports use the `app.*` package path. On first start, the SQLite database and `backend/uploads/` directory are created automatically if needed.

To stop the server, press `Ctrl+C`.

---

## Start the Frontend

Open a **second terminal** in the repository root and run:

```powershell
cd frontend
npm run dev
```

Keep this terminal running as well. The Vite development server proxies browser requests made to `/api` to the backend at `http://localhost:8000`. You can override that development proxy target with `VITE_PROXY_TARGET` if your backend runs elsewhere.

For a fresh checkout, run `npm install` from `frontend/` once before `npm run dev`.

---

## Local URLs

| Service | URL |
| --- | --- |
| Frontend web application | `http://localhost:5173` |
| Backend API root | `http://127.0.0.1:8000` |
| API documentation (Swagger UI) | `http://127.0.0.1:8000/docs` |
| Backend health check | `http://127.0.0.1:8000/health` |

On a fresh database, open the frontend, choose **Register**, and create an account. After your first registration you can sign in with those credentials. Public registration always creates a regular `auditor` account.

### API overview

All application API routes are under `/api`:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Register a regular `auditor` account |
| `POST` | `/api/auth/login` | Sign in and receive a JWT access token |
| `GET` | `/api/auth/me` | Return the signed-in user's profile |
| `POST` | `/api/auth/users` | Admin-only provisioning of `auditor`, `senior_auditor`, or `admin` accounts |
| `POST` | `/api/audit/create` | Start a ticker/year audit from the bundled curated dataset |
| `POST` | `/api/audit/upload-pdf` | Upload and process a text-based PDF filing |
| `GET` | `/api/audit/history` | List filings visible to the signed-in user |
| `GET` | `/api/audit/{id}` | Retrieve a filing, its metrics, and review state |
| `GET` | `/api/audit/{id}/logs` | Retrieve the append-only audit trail |
| `GET` | `/api/audit/{id}/xbrl-reconciliation` | Retrieve SEC XBRL reconciliation results |
| `POST` | `/api/audit/{id}/review` | Save corrections or make an approval/rejection decision |
| `GET` | `/api/audit/{id}/export/pdf` | Download an approved filing report as PDF |
| `GET` | `/api/audit/{id}/export/csv` | Download approved metrics as CSV |

---

## Filing Review Lifecycle

Every filing follows the same human-in-the-loop lifecycle.

### 1. Upload / intake

There are two intake paths on the **New Filing Audit** page:

- **Upload PDF Report** — Select a text-based Form 10-K or 10-Q PDF. The document itself is the source of truth for company name, reporting period, and currency; the upload form does not ask for a ticker or year. The backend validates the file extension, size, and PDF signature, parses text and tables, extracts only supported metrics it can find, and records the document metadata.
- **Direct EDGAR / Ticker Intake** — Select a supported ticker and fiscal year from the bundled curated filing dataset. This path uses curated filing fixtures and runs SEC XBRL reconciliation for the selected ticker/year. Unsupported ticker/year combinations are rejected with guidance to upload the filing PDF instead.

During intake, the backend records the document and metrics, checks for balance-sheet and year-over-year issues, attempts SEC reconciliation when a verified reference is available, and writes the initial entries to the audit trail. A failed upload is rejected before an audit is created, and temporary files or rows created during a failed parse are cleaned up.

### 2. Pending review

Every newly created filing is stored in `PENDING_REVIEW` with human review required. **There is no automatic approval path.** Validation flags remain visible on affected metrics, but they do not bypass a human decision:

- extraction confidence below **85%**,
- year-over-year change above **30%** where prior-year data exists,
- balance-sheet identity variance above **5%** where assets, liabilities, and equity are available.

On the review page, the auditor can inspect extracted values, per-metric extraction confidence, source snippets, document identity, validation notes, SEC reconciliation details, and the chronological audit trail. If SEC data is unavailable or the document cannot be matched to a verified registrant and reporting period, the page reports that state explicitly instead of showing a guessed accuracy score.

### 3. Correction or rejection

While a filing is pending, an authorised reviewer can:

- **Correct a metric** by entering a finite numeric value and a mandatory reason. The correction is saved immediately, the original extracted value is preserved, the metric is marked `MANUALLY_EDITED`, and the filing remains in `PENDING_REVIEW`. Each correction is written to the audit trail together with the previous and new values and any genuine SEC context.
- **Save corrections** as an explicit checkpoint without approving the filing.
- **Reject the filing** with a required written reason. Rejection is final and is recorded in the audit trail; a rejected filing cannot be edited further or exported.

Reasons and reviewer identity are retained so the decision can be audited later.

### 4. Approval

When the reviewer is satisfied, they can make a final **Approve & Finalize** decision. The filing moves to `APPROVED`, the reviewer and review timestamp are recorded, and it can no longer be modified. Approval is permanent; a new filing must be created if a different filing is needed. The append-only trail retains the complete intake, validation, correction, and decision history.

### 5. Approved-only exports

After approval, the review page offers PDF and CSV downloads when at least one eligible metric exists:

- Pending and rejected filings cannot be exported.
- Only metrics that are not `FLAGGED` and were not rejected during review are included.
- If any metrics are excluded, the export is labelled **partially approved** and its filename includes `-partial`.
- Corrected metrics show both the original extracted value and the approved value.
- Reports include approval metadata, extraction confidence, and SEC reconciliation status where available; missing SEC reconciliation is reported honestly as unavailable.
- Exports never modify the audit, its metrics, or the audit trail.

---

## Tests and Production Build

Run backend commands from the repository root with the virtual environment active. Run frontend commands from `frontend/`.

### Backend tests

```powershell
python -m pytest -q
```

- `pytest.ini` sets `backend` on the Python path and discovers tests under `backend/tests/`.
- The test configuration automatically uses a temporary SQLite database and temporary upload directory, then removes them after the run; it does not touch your local `backend/auditor.db` or `backend/uploads/`.
- SEC network access is blocked by default in automated tests for deterministic offline runs. The live SEC integration test is opt-in and requires network access:

```powershell
$env:RUN_LIVE_SEC_TESTS = "1"
python -m pytest -q
```

### Frontend tests

```powershell
cd frontend
npm test
```

`npm test` runs Vitest once (`vitest run`). For watch mode, use `npm run test:watch`.

### Production build

```powershell
cd frontend
npm run build
```

`npm run build` creates the optimised production bundle under `frontend/dist/`. Build output is ignored by Git.

---

## Security and Data Handling

- **Authentication:** Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes, never plaintext. Successful login returns an HMAC-SHA256 signed JWT. Protected endpoints reject missing, invalid, expired, or unknown-user tokens with `401`.
- **Frontend session handling:** The browser stores the JWT under the `token` key in `localStorage`, attaches it as a `Bearer` token on API requests, validates an existing session through `/api/auth/me`, and clears the session when the API returns `401`.
- **Role and ownership checks:** Public registration always creates a regular `auditor`; only an authenticated administrator can provision `senior_auditor` or `admin` accounts through the admin user-provisioning endpoint. Auditors can access their own filings. Senior auditors and administrators have cross-owner review access. Export routes apply the same access checks as viewing a filing. There is no anonymous access to protected functionality.
- **Secrets and configuration:** `.env` files are gitignored. Never commit real secrets, keys, credentials, or private filing data. In production mode, set a unique strong `SECRET_KEY`; the backend refuses to start with the built-in development fallback. Restrict `ALLOWED_ORIGINS` to trusted frontend origins and serve the app over HTTPS when used outside local development.
- **Uploaded files:** The backend validates PDF extension, size limit, and PDF signature, sanitises the client filename, and stores uploaded PDFs under the local upload directory. Uploaded PDFs and SQLite databases are runtime data and are ignored by Git. Use private storage, appropriate filesystem permissions, and backups when running the app for real data.
- **Data integrity:** Only supported metrics that are actually extracted are shown; missing values are omitted or reported unavailable. The original extracted value is preserved after correction. SEC comparison data is not fabricated and fallback sources are explicitly marked as non-live. Exports contain only approved values.
- **Timezone handling:** Storage and API normalisation use UTC, legacy naive timestamps are interpreted as UTC, API responses include explicit UTC offsets, and the frontend converts them to the user's local timezone. Export metadata uses UTC.
- **Financial and audit responsibility:** The application automates extraction and comparison, but findings can still be incomplete or wrong. Human review is mandatory, and the application should not be treated as a substitute for professional accounting, legal, or investment judgement.

---

## Current Scope and Limitations

- Only text-based PDF filings are supported for upload; scanned or image-only PDFs require OCR, which is not implemented.
- Uploaded PDFs must be valid, unencrypted PDFs within the upload size limit.
- The parser covers a defined catalogue of financial-statement metrics and statement layouts; unsupported layouts or metrics may produce no result or fewer extracted values.
- Direct EDGAR / ticker intake uses bundled curated filing fixtures for supported ticker/year combinations. It is not a general-purpose filing downloader for arbitrary companies or years; use PDF upload for other filings.
- Live SEC EDGAR requests require network access and a descriptive `SEC_USER_AGENT`. Offline cached data is explicitly labelled as cached and is only available for supported snapshots.
- SQLite and local file storage are suited to a single local deployment. Sharing or deploying the app more broadly requires an appropriate hosting, storage, backup, and secret-management plan.
- The current frontend has no administrator user-management console; role provisioning for `senior_auditor` and `admin` is available through the admin-only API endpoint.

---

## Planned Future Improvements

The following are **planned ideas only** and are **not implemented** in the current application:

- OCR support for scanned and image-only PDF filings.
- Broader document-layout coverage and support for additional filing formats and financial metrics.
- Background job processing with progress reporting for long-running PDF parsing and SEC reconciliation.
- An administrator console for user and role management.
- Additional reporting formats and report templates.
- Automated continuous-integration checks for backend tests, frontend tests, and production builds.
