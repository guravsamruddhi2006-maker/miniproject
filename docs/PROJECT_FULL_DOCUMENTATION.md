# Human-in-the-Loop Financial Filing Auditor — Full Project Documentation

**Repository:** `E:\financial-filing-auditor`
**Branch:** `main` @ `161c8ba` (`docs(phase-4): add completion report`) plus uncommitted working-tree changes
**Documentation date:** 2026-12-02
**Purpose:** A complete, beginner-friendly description of what the application does, how it is built, how every major feature works, and where each behaviour lives in the source code.

> **How this document was produced.** Every statement below was checked against the source files in the working tree, the SQLite database (read-only), or commands actually run on 2026-12-02. Where a behaviour was *not* verified, it is labelled **Unverified**. Where a result is quoted from an older report, it is labelled **Historical**. No feature, metric, accuracy score or test result has been invented.

---

## Table of contents

1. [Document control and scope](#1-document-control-and-scope)
2. [The 60-second summary](#2-the-60-second-summary)
3. [Beginner basics: the words used in this project](#3-beginner-basics-the-words-used-in-this-project)
4. [Problem statement](#4-problem-statement)
5. [Objectives and non-goals](#5-objectives-and-non-goals)
6. [Who uses the application](#6-who-uses-the-application)
7. [The complete workflow, step by step](#7-the-complete-workflow-step-by-step)
8. [Technology stack and why it was chosen](#8-technology-stack-and-why-it-was-chosen)
9. [Repository map](#9-repository-map)
10. [Backend walkthrough, file by file](#10-backend-walkthrough-file-by-file)
11. [Frontend walkthrough, file by file](#11-frontend-walkthrough-file-by-file)
12. [Database schema and record lifecycle](#12-database-schema-and-record-lifecycle)
13. [The eleven major features](#13-the-eleven-major-features)
14. [Workflow diagrams](#14-workflow-diagrams)
15. [API reference](#15-api-reference)
16. [The rules and formulas](#16-the-rules-and-formulas)
17. [Security: what is real and what is not](#17-security-what-is-real-and-what-is-not)
18. [Testing: fresh results and historical results](#18-testing-fresh-results-and-historical-results)
19. [Implementation honesty matrix](#19-implementation-honesty-matrix)
20. [Limitations and risks](#20-limitations-and-risks)
21. [How to run the project](#21-how-to-run-the-project)
22. [Explaining the project in 5 minutes](#22-explaining-the-project-in-5-minutes)
23. [Explaining the project in 15 minutes](#23-explaining-the-project-in-15-minutes)
24. [Team explanation: who owns what](#24-team-explanation-who-owns-what)
25. [Glossary](#25-glossary)

---

## 1. Document control and scope

### 1.1 What this document covers

This is the main reference for the project. It explains:

- the business problem and the vocabulary;
- the architecture and the technologies actually used;
- every backend module and frontend module, with exact function and component names;
- the database tables and the lifecycle of an audit record;
- the rules that decide whether a filing is approved automatically or sent to a human;
- how the system talks to the SEC EDGAR XBRL service;
- the security model as it exists, not as it might be marketed;
- what was tested, when, and with what result;
- what is implemented, partial, missing, or unverified.

### 1.2 What this document deliberately does not do

- It does not change the application, the database, the environment files, or Git history.
- It does not contain real secrets, password hashes, API keys, or private user data.
- It does not claim that Phase 5 (Docker, Nginx, deployment hardening) is finished. Those files exist as uncommitted work in progress and are explicitly marked **unverified**.
- It does not claim that machine learning is used for sentiment or prediction. The extraction is rule-based and regex-based; the validation is arithmetic; the SEC comparison uses official XBRL facts.

### 1.3 Relationship to other project documents

| Document | Role |
| --- | --- |
| `README.md` | Short quickstart and approval policy. This is the operational entry point. |
| `docs/PROJECT_ARCHITECTURE.md` | Deeper architecture, component boundaries, deployment view, entity-relationship diagram, end-to-end diagram. |
| `docs/PROJECT_VIVA_QUESTIONS.md` | 60+ viva questions with short, defensible answers. |
| `docs/PROJECT_FEATURE_CODE_MAPPING.md` | Feature → file → function → endpoint → test mapping. |
| `docs/PROJECT_DOCUMENTATION_INDEX.md` | Reading guide and index of every path and symbol used in the documentation. |
| `PROJECT_DOCUMENTATION_COMPLETION_REPORT.md` | What was written, how it was validated, and the exact Git state before and after. |
| `PRE_PHASE5_STABILIZATION_REPORT.md` | Historical record of the B1–B8 stabilization fixes. |
| `PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md` | Historical record of the original prototype test campaign. |
| `PHASE2_*`, `PHASE3_*`, `PHASE4_*` reports | Historical phase completion records. They describe earlier states and may not match the current tree. |

---

## 2. The 60-second summary

This is a web application that helps a financial auditor check whether the numbers in a company's annual or quarterly filing were extracted correctly.

A user signs in, chooses a company ticker or uploads a PDF of a 10-K/10-Q report, and the backend:

1. extracts up to ten standard financial metrics from the document;
2. scores its confidence in each extracted number;
3. applies three checks: a confidence threshold, a year-over-year volatility check, and the balance-sheet identity `Assets = Liabilities + Equity`;
4. compares the extracted numbers with official SEC XBRL company facts;
5. records everything in an append-only audit trail;
6. either approves the filing automatically (if nothing was flagged) or pauses it for a human reviewer;
7. lets the reviewer inspect the evidence snippet, correct a value (keeping the original), and approve or reject the filing.

The frontend is a React single-page application. The backend is FastAPI. Data is stored in a single SQLite file. There is no external ML model, no OCR, and no mandatory human step for clean filings — the human checkpoint is **flag-driven by design**.

---

## 3. Beginner basics: the words used in this project

You do not need an accounting or finance background to read this section. Each term is defined in plain English and then connected to the code.

### 3.1 Filing

A **filing** is a formal document a public company submits to a regulator. In the United States, public companies file with the **SEC** (Securities and Exchange Commission).

Common filing types:

- **10-K** — the annual report. It contains audited financial statements, business description, risks, and management discussion.
- **10-Q** — the quarterly report. It is usually unaudited and shorter than a 10-K.

In this project, `filing_type` is stored as `"10-K"` or `"10-Q"` and defaults to `"10-K"`.

### 3.2 Auditing (in this project)

Traditional financial auditing is an independent examination of financial statements. This project does **not** perform a full statutory audit. It performs **filing data verification**:

- Did the system read the right number from the right line?
- Is the number internally consistent with other numbers?
- Does it match the official XBRL fact filed with the SEC?
- Did a human reviewer accept or reject the result?

That narrower scope matters for honest claims. The application is an auditing *assistant*, not a replacement for a licensed auditor.

### 3.3 XBRL

**XBRL** means **eXtensible Business Reporting Language**. It is a machine-readable XML format for financial facts. Each fact has:

- a concept (for example `Assets` or `Revenues`);
- a value;
- a unit (for example `USD`);
- a period (for example a fiscal year ending in 2023);
- a form type (for example `10-K`).

Instead of reading a PDF table, an XBRL-aware system can read a tagged fact directly. This project uses XBRL as **ground truth** for comparison.

### 3.4 SEC EDGAR

**EDGAR** is the SEC's public filing database. The SEC publishes a Company Facts API at:

```text
https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json
```

The project maps well-known tickers to a 10-digit **CIK** (Central Index Key) and can request that JSON. Because network access is not guaranteed in a classroom or test environment, the project also ships a **curated cache** of official annual figures for a small set of companies and years. The cache is used first; live HTTP is a fallback or an opt-in refresh.

### 3.5 Human-in-the-loop (HITL)

**Human-in-the-loop** means a person is part of the decision process, not just a spectator. In this project, HITL means:

- the system can pause a filing in `PENDING_REVIEW`;
- a reviewer can see the source snippet that produced each number;
- the reviewer can correct a metric, approve the filing, or reject it;
- every human action is written to an audit trail.

It does **not** mean every filing requires a human. A filing with no flags is auto-approved. That is an intentional product rule, and it is documented in `README.md` and in the `execute_audit()` docstring.

### 3.6 Confidence score

A **confidence score** is a number between 0 and 1 that expresses how trustworthy the extraction looks. It is produced by heuristics in `backend/app/services/document_parser.py`, not by a trained model. The threshold used by the validator is **0.85**.

### 3.7 Year-over-year (YoY) variance

**YoY variance** compares a metric this year with the same metric last year:

```text
percentage change = |(current − prior) / prior| × 100
```

If the absolute change is greater than **30%**, the metric is flagged for review. This catches suspicious jumps, but it also flags genuine business changes. That is why a human decides.

### 3.8 Balance-sheet identity

The accounting equation is:

```text
Assets = Liabilities + Equity
```

If the extracted assets differ from liabilities plus equity by more than **5%** of total assets, the filing is flagged. A missing equity value is reported as "not verified", never filled with a guessed number.

### 3.9 Append-only audit trail

An **append-only** trail means the application only inserts new log rows. It never offers an update or delete endpoint for the trail. In this project, the trail is the `audit_logs` table, written by `AuditLogRepository.append_log()`.

This is application-level immutability. Anyone with direct filesystem access to the SQLite file could still edit it. The honest claim is: **the application exposes no update or delete surface for the trail**.

### 3.10 JWT and role

A **JWT** (JSON Web Token) is a signed token that proves who the caller is. This project creates an HS256 JWT containing the user's email, user id, and role, with a 24-hour expiry by default.

Roles, from least to most privileged:

| Role | Level | Typical ability |
| --- | --- | --- |
| `auditor` | 1 | Create audits, view own history, review own filings |
| `senior_auditor` | 2 | Everything an auditor can do, plus view and review other owners' filings |
| `admin` | 3 | Everything a senior auditor can do, plus create users with explicit roles |

Public registration always creates an `auditor`. Only `POST /api/auth/users`, guarded by `require_role("admin")`, can create a senior auditor or admin.

---

## 4. Problem statement

Reading financial statements is slow and error-prone. A 10-K can be hundreds of pages. The same economic quantity can appear under different labels, in different units, and in different tables. Manual data entry creates three risks:

1. **Transcription errors** — the wrong row or the wrong column is copied.
2. **Consistency errors** — the balance sheet does not add up, or a number jumps unrealistically from last year.
3. **Unverifiable decisions** — nobody can reconstruct who changed what, when, or why.

At the same time, fully automatic extraction is not trustworthy enough to be the final word. A regex can misread a table of contents, pick a prior-year column, or miss a metric entirely.

The project therefore addresses a narrower, honest problem:

> Can we automate the repetitive extraction and cross-checking of standard financial metrics, while keeping a human reviewer in control of every uncertain result, and while preserving a permanent record of the decision?

The answer implemented here is a web application with:

- deterministic extraction from PDF or curated fixtures;
- explicit confidence scores;
- arithmetic validation rules;
- comparison against official SEC XBRL facts;
- a flag-driven human review checkpoint;
- an append-only audit trail.

---

## 5. Objectives and non-goals

### 5.1 Objectives actually implemented

| # | Objective | Where it is implemented |
| --- | --- | --- |
| O1 | Authenticate users with hashed passwords and signed tokens | `backend/app/core/security.py`, `backend/app/api/auth.py`, `backend/app/api/deps.py` |
| O2 | Provide three roles and enforce ownership | `ROLE_HIERARCHY`, `require_role`, `_require_audit_access` |
| O3 | Accept a ticker/year or a PDF filing | `POST /api/audit/create`, `POST /api/audit/upload-pdf` |
| O4 | Extract up to ten standard metrics | `METRIC_PATTERNS`, `_extract_metrics_from_pages` |
| O5 | Validate confidence, YoY, and the balance-sheet identity | `run_validation_checks` |
| O6 | Reconcile against SEC XBRL facts | `reconcile_metrics_with_xbrl` |
| O7 | Auto-approve clean filings and pause flagged ones | `execute_audit` |
| O8 | Let a human correct, approve, or reject | `AuditRepository.update_review`, `POST /api/audit/{id}/review` |
| O9 | Preserve the original extracted value after correction | `original_value` column and `COALESCE` update |
| O10 | Record every intake and decision in an append-only trail | `AuditLogRepository.append_log` |
| O11 | Show dashboard and history statistics from real data | `summarizeAudits`, `GET /api/audit/history` |
| O12 | Reject invalid, corrupt, scanned, oversized, or metric-less PDFs honestly | `validate_pdf_file`, `extract_document` |

### 5.2 Non-goals (not implemented, and not claimed)

- Full statutory audit or legal certification.
- OCR for scanned/image-only PDFs.
- Live market prices, valuation, or investment advice.
- Fraud detection or a trained anomaly-detection model.
- Multi-tenant firm/organisation management.
- Email verification, password reset, MFA, or account lockout.
- Real-time collaboration or concurrency control for two reviewers editing the same filing.
- Production deployment with Docker/Nginx (Phase 5 files exist but are unverified).

---

## 6. Who uses the application

### 6.1 Auditor

A regular analyst. They can:

- register and sign in;
- create audits from a ticker or a PDF;
- see only their own audit history;
- review their own filings.

### 6.2 Senior auditor

A reviewer with cross-owner visibility. They can:

- do everything an auditor can do;
- see the whole review queue (`GET /api/audit/history` returns all owners' audits);
- open and review another auditor's filing.

### 6.3 Administrator

An operator. They can:

- do everything a senior auditor can do;
- create accounts with an explicit role through `POST /api/auth/users`.

There is no separate admin dashboard in the frontend. Admin capabilities are exposed through the API and are not surfaced as a dedicated page.

---

## 7. The complete workflow, step by step

This is the real path through the code, not an idealised marketing flow.

### Step 1 — The user registers or signs in

- The React app calls `POST /api/auth/register` or `POST /api/auth/login`.
- Registration hashes the password with PBKDF2-HMAC-SHA256, 100,000 iterations, and a random 16-byte salt.
- Login verifies the password with `hmac.compare_digest` and returns an HS256 JWT.
- The frontend stores the token in `localStorage` under the key `token`.
- On refresh, `AuthContext` calls `GET /api/auth/me` to restore the profile.

### Step 2 — The user opens the dashboard

- `DashboardPage` calls `GET /api/audit/history`.
- `summarizeAudits()` computes total audits, pending count, approved/completed count, and the average of numeric XBRL accuracy values.
- A `null` accuracy is excluded from the average. It is never treated as zero or as a fake score.

### Step 3 — The user starts an audit

There are two intake paths.

**Path A — Ticker intake**

- The user chooses a ticker (for example AAPL) and a year.
- `POST /api/audit/create` calls `execute_audit()`.
- `execute_audit()` looks up `FILING_FIXTURES[ticker][year]` in `backend/app/services/mock_data.py`.
- If no curated data exists, the API returns a clear error telling the user to upload the PDF or choose a supported ticker.

**Path B — PDF intake**

- The user selects a PDF (client checks `.pdf` and 50 MB).
- `POST /api/audit/upload-pdf` validates the JWT, the extension, the magic bytes `%PDF-`, and the size.
- The file is saved to `UPLOAD_DIR` under a sanitized, UUID-prefixed name.
- `extract_document()` reads text with `pdfplumber`; if no text is found it falls back to `pypdf`.
- Scanned/image-only PDFs are rejected with an explicit message because OCR is not implemented.
- If parsing succeeds, a `documents` row is created and `execute_audit()` runs with the extracted metrics.

### Step 4 — The validation engine runs

`run_validation_checks()` walks every metric and applies three rules:

1. confidence below **0.85** → flag;
2. absolute YoY change above **30%** → flag (only when `prior_year_value` exists);
3. for the `Total Liabilities` metric, if assets and equity are available and the difference exceeds **5%** of assets → flag.

Any flag sets `requires_human_review = True`.

### Step 5 — XBRL reconciliation runs

`reconcile_metrics_with_xbrl()`:

- obtains official facts from the curated cache or the live SEC API;
- compares each extracted metric with the matching fact;
- computes the absolute difference and percentage difference;
- assigns a status and a score band;
- returns `data_available`, `source`, and an explanatory `unavailable_reason` when no facts exist.

If no reliable facts exist, `overall_accuracy_percentage` is `null`. The system does not substitute a default score.

### Step 6 — The audit is persisted

`AuditRepository.create_audit()` inserts:

- one `filing_audits` row;
- one `extracted_metrics` row per metric;
- an initial `audit_logs` row (`AUDIT_PAUSED_FOR_REVIEW` or `AUDIT_AUTO_APPROVED`).

The audit status is:

- `PENDING_REVIEW` if any metric was flagged;
- `APPROVED` otherwise.

### Step 7 — The reviewer inspects the filing

`AuditReviewPage` loads:

- the audit and metrics from `GET /api/audit/{id}`;
- the trail from `GET /api/audit/{id}/logs`;
- the reconciliation from `GET /api/audit/{id}/xbrl-reconciliation`.

The page shows three tabs: metrics, SEC XBRL, and the audit trail. Each metric card shows its value, unit, period, confidence badge, validation notes, and source snippet.

### Step 8 — The reviewer corrects a value (optional)

- `ReviewModal` lets the reviewer enter a corrected number and notes.
- The metric is marked `MANUALLY_EDITED` locally.
- On approve, `buildApprovePayload()` sends `decision: "EDIT"` for edited metrics and `decision: "APPROVE"` for unchanged ones.
- The backend stores the new value and preserves the first extracted value in `original_value` using `COALESCE`.
- A `METRIC_CORRECTED` log row records the previous and new value.

### Step 9 — The reviewer approves or rejects

- Approve → `AUDIT_APPROVED`, audit status `APPROVED`.
- Edit + approve → the overall decision is still `APPROVE`; the audit is stored `APPROVED`, and edited metrics are `MANUALLY_EDITED`.
- Reject → `AUDIT_REJECTED`, audit status `REJECTED`.

The API also supports an `EDIT` overall decision, which maps to `COMPLETED`. The current frontend uses `APPROVE` and `REJECT`.

### Step 10 — History and dashboard reflect the decision

- `HistoryPage` lists audits with a shared `StatusBadge` and `statusLabel`.
- `DashboardPage` shows aggregates derived from the same backend history.
- Nothing is fabricated on the client.

---

## 8. Technology stack and why it was chosen

### 8.1 Versions that are actually declared

The tables below reproduce the declarations in `backend/requirements.txt` and `frontend/package.json`. The `>=` ranges mean the installed version can be newer.

#### Backend

| Technology | Declared version | Used in the code? | Why it is used |
| --- | --- | --- | --- |
| Python | 3.11+ (README); Dockerfile uses `python:3.11-slim` | Yes | Readable syntax, strong PDF/HTTP libraries, fast iteration for an academic project |
| FastAPI | `>=0.110.0` | Yes | Typed request/response models, automatic OpenAPI docs, dependency injection for auth |
| Uvicorn | `>=0.28.0` | Yes | ASGI server used by the documented start command |
| Pydantic | `>=2.6.0` | Yes | Request/response validation, enums, field constraints |
| python-multipart | `>=0.0.9` | Indirectly | Required by FastAPI to parse multipart PDF uploads |
| pypdf | `>=4.0.0` | Yes | Fallback text extraction when pdfplumber fails or returns no text |
| pdfplumber | `>=0.11.0` | Yes | Primary PDF text and table extraction |
| httpx | `>=0.27.0` | Yes | Live SEC EDGAR requests with timeout and redirect handling |
| SQLAlchemy | `>=2.0.28` | **No** | Declared but not imported; the project uses Python's built-in `sqlite3` directly |
| python-jose | `>=3.3.0` | **No** | Declared but not imported; JWT is implemented manually with `hmac` and `hashlib` |
| passlib | `>=1.7.4` | **No** | Declared but not imported; password hashing is implemented manually with PBKDF2 |
| email-validator | `>=2.1.0` | **No** | Declared but not imported; email format is not validated by Pydantic's `EmailStr` |
| requests | `>=2.31.0` | **No** | Declared but not imported; HTTP is done with `httpx` |
| pytest | `>=8.0.0` | Development | Backend test runner |

> **Honesty note.** The unused declarations are not harmful, but they make the dependency list look larger than the implementation. A future cleanup could remove them after confirming that no environment depends on them.

#### Frontend

| Technology | Declared version | Why it is used |
| --- | --- | --- |
| React | `^18.2.0` | Component-based UI with hooks |
| React DOM | `^18.2.0` | Browser renderer |
| React Router DOM | `^6.22.3` | Client-side routes, protected routes, query parameters |
| Vite | `^5.1.6` | Dev server, fast build, `/api` proxy |
| Tailwind CSS | `^3.4.1` | Utility-first styling with a custom `brand` palette |
| lucide-react | `^0.344.0` | Icon set used throughout the UI |
| Vitest | `^2.1.9` | Unit/component tests |
| Testing Library (`@testing-library/react`, `dom`, `jest-dom`, `user-event`) | see `package.json` | Behaviour-oriented component tests |
| jsdom | `^25.0.1` | Browser-like test environment |
| PostCSS + Autoprefixer | see `package.json` | Tailwind build pipeline |

### 8.2 Why Python rather than Java, C++, or Node.js?

This is a common viva question. The honest answer is a set of trade-offs, not a claim that Python is universally best.

**Why Python fits this project**

1. **PDF tooling is mature and easy to use.** `pdfplumber` and `pypdf` expose page text and tables in a few lines. Equivalent Java (PDFBox) or C++ (Poppler bindings) setups take more boilerplate and build configuration.
2. **FastAPI gives typed APIs and docs with little code.** Pydantic models double as validation and OpenAPI schema. In Java this is Spring Boot plus Jackson/Bean Validation; in Node it is Express plus a validation library plus type wiring.
3. **The problem is data transformation, not CPU-bound computation.** Regex extraction, arithmetic checks, JSON handling, and HTTP calls are I/O- and string-heavy. Python is productive here.
4. **Experimentation speed matters for an academic prototype.** Thresholds and parsing heuristics changed repeatedly. Python's edit-run loop is short.
5. **The team's existing skills and the course context.** A project that the authors can explain and maintain is more valuable than a theoretically faster stack.

**Why not Java**

- Strong typing and performance are real advantages, but Spring Boot + PDFBox + JPA would add significant configuration for a prototype of this size.
- Java is a good choice if the system must run inside a large enterprise JVM ecosystem. This prototype does not have that constraint.

**Why not C++**

- C++ would be appropriate for a high-throughput PDF engine or a low-latency service.
- For a CRUD-style API with regex extraction and JSON reconciliation, manual memory management and library integration would slow delivery without a meaningful benefit.

**Why not Node.js**

- Node is an excellent fit for the React frontend and for I/O-heavy APIs.
- Python was chosen because the PDF parsing and data-cleaning libraries used here are more convenient, and because the backend can share one language with the test/data scripts.
- A Node backend would be a reasonable alternative; this is not a claim that Python is technically superior.

**Performance reality**

The current backend uses SQLite and synchronous request handlers for audit creation. It is designed for a single-user or classroom demonstration, not for high concurrency. If throughput became the priority, the first changes would be a production database, async I/O around network calls, and background jobs for PDF parsing — not a language rewrite.

---

## 9. Repository map

```text
financial-filing-auditor/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                 FastAPI app, CORS, router mounting
│   │   ├── api/
│   │   │   ├── auth.py             register, login, me, admin user creation
│   │   │   ├── audit.py            create, upload, read, logs, XBRL, review
│   │   │   └── deps.py             JWT dependency and role hierarchy
│   │   ├── core/
│   │   │   ├── config.py           env loading, paths, settings
│   │   │   └── security.py         PBKDF2 hashing and manual HS256 JWT
│   │   ├── models/
│   │   │   ├── user.py             User entity
│   │   │   └── audit.py            FilingAudit, metric, log, document entities
│   │   ├── schemas/
│   │   │   ├── user.py             auth request/response models
│   │   │   └── audit.py            audit enums and request/response models
│   │   ├── services/
│   │   │   ├── audit_service.py    validation engine and audit orchestration
│   │   │   ├── document_parser.py  PDF validation and regex extraction
│   │   │   ├── mock_data.py        curated ticker fixtures
│   │   │   └── xbrl_service.py     SEC facts cache, live fetch, reconciliation
│   │   └── database.py             schema, migrations, repositories
│   ├── tests/                      pytest suite
│   ├── seed_data.py                idempotent demo seeder
│   ├── requirements.txt
│   ├── auditor.db                  runtime SQLite database (gitignored)
│   ├── uploads/                    runtime PDFs (gitignored)
│   └── Dockerfile                  Phase 5 WIP, unverified
├── frontend/
│   ├── src/
│   │   ├── main.jsx                React root and BrowserRouter
│   │   ├── App.jsx                 routes and app layout
│   │   ├── components/
│   │   │   ├── audit/              MetricCard, ReviewModal
│   │   │   └── common/             Navbar, Sidebar, ProtectedRoute, StatusBadge
│   │   ├── context/AuthContext.jsx session state and login/register/logout
│   │   ├── pages/                  Login, Register, Dashboard, AuditNew, AuditReview, History
│   │   ├── services/api.js         fetch wrapper and API methods
│   │   ├── utils/                  review payloads, dashboard stats, status labels
│   │   └── index.css               Tailwind entry
│   ├── package.json
│   ├── vite.config.js
│   ├── tailwind.config.js
│   ├── Dockerfile                  Phase 5 WIP, unverified
│   └── nginx.conf                  Phase 5 WIP, unverified
├── .env.example
├── docker-compose.yml              Phase 5 WIP, unverified
├── pytest.ini
└── README.md
```

> **Legacy note.** Earlier phases mentioned top-level standalone scripts named `main.py`, `db.py`, `security.py`, and `feedback_periods.py` directly inside `backend/`. In the current tree those files do not exist; the real application is entirely under `backend/app/`. This documentation follows the current tree.

---

## 10. Backend walkthrough, file by file

### 10.1 `backend/app/main.py`

**Responsibility:** create the FastAPI application, configure CORS, mount routers, expose health endpoints.

| Symbol | What it does |
| --- | --- |
| `app` | `FastAPI(title=..., version="0.2.0")` |
| `root()` | `GET /` returns a JSON message, docs URL, and a phase note |
| `health_check()` | `GET /health` returns `{"status": "healthy", "service": "auditor-backend"}` |

CORS origins come from `ALLOWED_ORIGINS` in `config.py`. The default list allows local Vite ports 5173 and 3000.

### 10.2 `backend/app/core/config.py`

**Responsibility:** load environment values without extra dependencies, resolve paths against the repository root, and fail safely in production.

| Symbol | What it does |
| --- | --- |
| `BASE_DIR` | Repository root, computed as `Path(__file__).resolve().parents[3]` |
| `BACKEND_DIR` | `backend/` directory, computed as `parents[2]` |
| `DEFAULT_SECRET_KEY` | Clearly marked development fallback; refused in production |
| `_load_env_file(path)` | Parses simple `KEY=VALUE` lines, supports comments, `export`, quotes; uses `os.environ.setdefault` so the process environment wins |
| `_resolve_storage_path(raw_value, default)` | Keeps absolute paths; resolves relative paths against `BASE_DIR` |
| `ALGORITHM` | `HS256` by default |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` (24 hours) by default |
| `APP_ENV` / `IS_PRODUCTION` | `development` by default |
| `SECRET_KEY` | From `SECRET_KEY` or the fallback; production refuses the fallback |
| `DATABASE_FILE` | Default `backend/auditor.db` |
| `UPLOAD_DIR` | Default `backend/uploads` |
| `MAX_UPLOAD_SIZE_MB` | 50 |
| `MAX_FILE_SIZE_BYTES` | `MAX_UPLOAD_SIZE_MB × 1024 × 1024` |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins |

Load order: process environment → `<repo>/.env` → `<repo>/backend/.env` → defaults.

### 10.3 `backend/app/core/security.py`

**Responsibility:** hash and verify passwords; create and verify JWTs without an external JWT library.

| Symbol | What it does |
| --- | --- |
| `hash_password(password)` | Generates a 16-byte salt, runs PBKDF2-HMAC-SHA256 with 100,000 iterations, returns `salt$hash` |
| `verify_password(plain, hashed)` | Recomputes the hash and compares with `hmac.compare_digest` |
| `_base64url_encode(data)` | URL-safe base64 without padding |
| `_base64url_decode(s)` | Restores padding and decodes |
| `create_access_token(data, expires_delta)` | Builds header and payload, signs with HMAC-SHA256, returns `header.payload.signature`; default expiry 24 hours |
| `decode_access_token(token)` | Verifies the signature, decodes the payload, checks `exp`, returns the payload or `None` |

Because the implementation is manual, it does not read the `alg` header to choose an algorithm. It always verifies with HMAC-SHA256. This avoids the classic "algorithm confusion" attack, but it also means the `ALGORITHM` setting is only used when creating the header, not when verifying.

### 10.4 `backend/app/models/user.py`

**Responsibility:** a plain Python object representing a user row.

| Symbol | What it does |
| --- | --- |
| `User.__init__(...)` | Stores `id`, `email`, `hashed_password`, `full_name`, `role`, `created_at` |
| `User.to_dict()` | Returns the safe profile fields; it deliberately omits `hashed_password` |

### 10.5 `backend/app/models/audit.py`

**Responsibility:** plain objects for audits, metrics, logs, and documents.

| Class | Key fields |
| --- | --- |
| `ExtractedMetricModel` | `id`, `audit_id`, `name`, `value`, `original_value`, `unit`, `period`, `confidence_score`, `source_snippet`, `status`, `validation_notes` |
| `AuditLogModel` | `id`, `audit_id`, `action`, `metric_name`, `previous_value`, `new_value`, `previous_status`, `new_status`, `reviewer_id`, `reviewer_email`, `comments`, `created_at` |
| `DocumentModel` | `id`, `audit_id`, `filename`, `file_path`, `file_size`, `mime_type`, `page_count`, `text_preview`, `uploaded_at` |
| `FilingAudit` | `id`, `user_id`, `ticker`, `year`, `filing_type`, `status`, `requires_human_review`, `confidence_overall`, `xbrl_accuracy`, `document_id`, document metadata, `metrics`, `logs`, timestamps, `reviewer_id` |

All four expose `to_dict()` for API serialization.

### 10.6 `backend/app/schemas/user.py`

**Responsibility:** request and response contracts for authentication.

| Schema | Fields / behaviour |
| --- | --- |
| `UserBase` | `email`, `full_name` |
| `UserCreate` | `email`, `password`, `full_name`; extra fields ignored, so a client-supplied `role` has no effect |
| `AdminUserCreate` | adds `role` restricted to `auditor`, `senior_auditor`, `admin` |
| `UserLogin` | `email`, `password` |
| `UserResponse` | `id`, `email`, `full_name`, `role`, `created_at` |
| `Token` | `access_token`, `token_type` |
| `TokenData` | optional `email`, `role` |

### 10.7 `backend/app/schemas/audit.py`

**Responsibility:** enums and contracts for audits, reviews, logs, documents, and XBRL.

| Symbol | Meaning |
| --- | --- |
| `AuditStatus` | `PENDING_REVIEW`, `FLAGGED`, `APPROVED`, `REJECTED`, `COMPLETED` |
| `MetricStatus` | `AUTO_VERIFIED`, `FLAGGED`, `MANUALLY_EDITED`, `APPROVED` |
| `ExtractedMetric` | metric fields with `confidence_score` constrained to 0.0–1.0 |
| `AuditCreate` | `ticker` (1–10 chars), `year` (2000–2030), `filing_type` |
| `HumanReviewDecision` | `APPROVE`, `EDIT`, `REJECT` |
| `MetricReviewItem` | `metric_name`, `decision`, optional `corrected_value`, optional `reviewer_notes` |
| `HumanReviewPayload` | `overall_decision`, `metric_updates`, optional `comments` |
| `AuditLogResponse` | serialized log row |
| `DocumentResponse` | serialized document metadata |
| `XBRLReconciliationItem` | one metric comparison |
| `XBRLReconciliationResponse` | overall accuracy, counts, items, availability, source, reason |
| `AuditResponse` | full audit with metrics and logs |

### 10.8 `backend/app/api/deps.py`

**Responsibility:** turn a bearer token into a real user and enforce roles.

| Symbol | What it does |
| --- | --- |
| `oauth2_scheme` | `OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)` |
| `get_current_user(token)` | Rejects missing/invalid/expired tokens; loads the user by `sub`; rejects deleted accounts; no anonymous fallback |
| `ROLE_HIERARCHY` | `{"auditor": 1, "senior_auditor": 2, "admin": 3}` |
| `has_min_role(user, required_role)` | Unknown roles get level 0; unknown required roles get 99, so a typo cannot grant access |
| `require_role(required_role)` | Dependency factory; returns `role_checker` |
| `role_checker(current_user)` | Raises 403 when the level is insufficient |

### 10.9 `backend/app/api/auth.py`

**Responsibility:** registration, login, profile, and admin provisioning.

| Symbol | Endpoint | Behaviour |
| --- | --- | --- |
| `_provision_user(...)` | internal | Duplicate-email check, then creates the user with a hashed password |
| `_user_response(user)` | internal | Converts a `User` to `UserResponse` |
| `register(user_in)` | `POST /api/auth/register` | Always creates an `auditor` |
| `create_user_with_role(user_in, current_user)` | `POST /api/auth/users` | Admin-only; explicit role |
| `login(credentials)` | `POST /api/auth/login` | Verifies credentials; returns a JWT |
| `get_me(current_user)` | `GET /api/auth/me` | Returns the current profile |

The login endpoint accepts a JSON body (`UserLogin`), not an OAuth2 form. The `OAuth2PasswordBearer` declaration is used only to extract the `Authorization: Bearer ...` header. This is a documentation nuance worth knowing: the Swagger "Authorize" flow and the actual JSON login body are not the same mechanism.

### 10.10 `backend/app/api/audit.py`

**Responsibility:** all filing-audit endpoints and ownership enforcement.

| Symbol | Endpoint | Behaviour |
| --- | --- | --- |
| `_is_privileged_reviewer(user)` | internal | True for `senior_auditor` or `admin` |
| `_get_audit_or_404(audit_id)` | internal | Loads an audit or raises 404 |
| `_require_audit_access(audit, user)` | internal | Owner or privileged reviewer; otherwise 403 |
| `create_audit(audit_in, current_user)` | `POST /api/audit/create` | Ticker/year intake |
| `upload_pdf_audit(file, ticker, year, filing_type, current_user)` | `POST /api/audit/upload-pdf` | PDF intake |
| `get_sample_audit(current_user)` | `GET /api/audit/sample` | Returns the newest own audit, or creates an AAPL sample |
| `get_audit_history(current_user)` | `GET /api/audit/history` | Own audits for auditors; all audits for privileged reviewers; limit 50 |
| `get_audit(audit_id, current_user)` | `GET /api/audit/{id}` | Audit detail |
| `get_audit_logs(audit_id, current_user)` | `GET /api/audit/{id}/logs` | Append-only trail |
| `get_xbrl_reconciliation(audit_id, current_user)` | `GET /api/audit/{id}/xbrl-reconciliation` | Fresh reconciliation report |
| `submit_human_review(audit_id, payload, current_user)` | `POST /api/audit/{id}/review` | Applies human decisions |

Route ordering matters: `/sample` and `/history` are declared before `/{audit_id}` so that the words are not parsed as an integer id.

### 10.11 `backend/app/database.py`

**Responsibility:** the entire persistence layer: connection, schema, additive migrations, and repositories.

| Symbol | What it does |
| --- | --- |
| `get_db_connection(timeout=30.0)` | Opens SQLite with `row_factory = sqlite3.Row`, `check_same_thread=False`, 30-second lock timeout |
| `init_db()` | Creates the five tables, applies additive column migrations, and runs the legacy accuracy cleanup; called at import time |
| `UserRepository.create(...)` | Inserts a user |
| `UserRepository.get_by_email(email)` | Loads a user by email |
| `UserRepository.get_by_id(user_id)` | Loads a user by id |
| `DocumentRepository.create_document(...)` | Inserts document metadata |
| `DocumentRepository.delete_document(doc_id)` | Deletes a document row (used during upload rollback) |
| `DocumentRepository.get_document(doc_id)` | Loads a document |
| `AuditLogRepository.append_log(...)` | Inserts an immutable log row; accepts an optional shared connection |
| `AuditLogRepository.get_logs_for_audit(audit_id)` | Returns logs in chronological order |
| `AuditRepository.create_audit(...)` | Inserts the audit, metrics, initial log, and returns a `FilingAudit` |
| `AuditRepository.get_audit(audit_id)` | Loads an audit with metrics and logs, including document metadata |
| `AuditRepository.update_review(...)` | Updates status, metric values/statuses, and appends logs |
| `AuditRepository.list_history(limit=50, user_id=None)` | Returns newest-first audits; `user_id=None` means global queue |

**Schema safety.** `init_db()` wraps each `ALTER TABLE ... ADD COLUMN` in `try/except` so that an existing database is upgraded without failing when the column already exists. It never drops or truncates a table.

### 10.12 `backend/app/services/audit_service.py`

**Responsibility:** the validation engine and the orchestration of an audit.

| Symbol | What it does |
| --- | --- |
| `CONFIDENCE_THRESHOLD` | `0.85` |
| `_resolve_equity(metric_map, liabilities_metric, metrics)` | Finds equity from a dedicated metric, a hint on liabilities, or a hint on any metric; returns `None` if absent |
| `run_validation_checks(metrics)` | Applies the three rules; returns `(validated_metrics, requires_review, avg_confidence)` |
| `execute_audit(user_id, ticker, year, filing_type, custom_metrics, document_id)` | Chooses fixture or custom metrics, validates, reconciles, persists, returns the audit |
| `process_pdf_document_audit(user_id, file_bytes, filename, ticker, year, filing_type)` | Validates and stores the PDF, extracts metrics, creates the document row, calls `execute_audit`, and cleans up on failure |

### 10.13 `backend/app/services/document_parser.py`

**Responsibility:** validate a PDF, extract text/tables, and turn financial statement lines into metric candidates.

| Symbol | What it does |
| --- | --- |
| `MAX_UPLOAD_SIZE_MB`, `MAX_FILE_SIZE_BYTES` | Upload limit, default 50 MB |
| `DEFAULT_SCALE` | `1_000_000.0` (millions) |
| `NUMBER_TOKEN_RE` | Matches numbers with optional currency, sign, commas, decimals, and accounting parentheses |
| `SCALE_PATTERNS` | Detects "in thousands/millions/billions" |
| `PERIOD_PATTERNS` | Detects dates and fiscal years |
| `METRIC_PATTERNS` | Regex list for the ten supported metrics |
| `sanitize_filename(filename)` | Strips directories/control characters; forces a `.pdf` suffix |
| `validate_pdf_file(file_bytes, filename)` | Empty check, size check, `%PDF-` magic-byte check |
| `extract_text_and_tables_from_pdf(file_path)` | pdfplumber first, pypdf fallback, raises for unreadable documents |
| `_parse_financial_number(num_str)` | Converts `$383,285`, `(96,995)`, unicode minus, etc. to floats |
| `_is_bare_year(raw, value)` | Ignores tokens such as `2023` |
| `_iter_number_tokens(text)` | Yields number tokens and positions |
| `_token_score(raw, start, match_end)` | Scores candidate numbers by currency, commas, parentheses, decimals, signs, and position |
| `_select_value_token(line, match_end)` | Picks the most plausible value on a line |
| `_detect_currency(text)` | USD/EUR/GBP/JPY |
| `_detect_scale(text, default)` | Detects thousands/millions/billions |
| `_detect_period(text, default_year)` | Detects a reporting period such as `FY2023` |
| `_apply_scale(metric_name, value, scale, default_multiplier)` | Applies the scale; EPS is never multiplied |
| `_candidate_confidence(line, full_text)` | Heuristic 0.88 base, +0.04 currency, +0.02 "consolidated", −0.12 "unaudited"/"estimated"/"footnote", clamped 0.50–0.99 |
| `_candidate_score(...)` | Ranks candidates by pattern order, "consolidated", currency, commas, "statement", page, and line |
| `_extract_metrics_from_pages(...)` | Builds candidates and keeps the best one per metric |
| `extract_document(file_path, ...)` | Returns metrics, page count, text preview, character count; rejects text-less PDFs |
| `extract_metrics_from_document(...)` | Convenience wrapper returning only metrics |

The ten supported metrics are:

1. Total Revenue
2. Net Income
3. Operating Cash Flow
4. Total Assets
5. Total Liabilities
6. Shareholders' Equity
7. Cash and Cash Equivalents
8. Gross Profit
9. Operating Income
10. Diluted EPS

### 10.14 `backend/app/services/mock_data.py`

**Responsibility:** deterministic curated fixtures for ticker intake.

`FILING_FIXTURES` contains AAPL, MSFT, and TSLA for fiscal year 2023. Each fixture is a list of metric dictionaries with values, units, confidence scores, source snippets, and sometimes `prior_year_value` or an equity hint.

These fixtures are intentionally not all clean:

- AAPL `Net Income` has confidence `0.72` and a prior-year value.
- TSLA `Net Income` has confidence `0.69` and a prior-year value.

Those low scores and prior-year comparisons are what push ticker intake into `PENDING_REVIEW`. This is why the same company/year can be auto-approved from a clean PDF but paused from the ticker path: the *input data* differs, not the rule.

### 10.15 `backend/app/services/xbrl_service.py`

**Responsibility:** official SEC facts, caching, error handling, and per-metric reconciliation.

| Symbol | What it does |
| --- | --- |
| `SEC_TIMEOUT_SECONDS` | Default 5 seconds |
| `SEC_USER_AGENT` | Descriptive user agent, required by SEC etiquette |
| `CIK_MAPPING` | Seven tickers: AAPL, MSFT, TSLA, NVDA, GOOGL, AMZN, META |
| `XBRL_GROUND_TRUTH_CACHE` | Official annual figures for those companies/years |
| `CONCEPT_MAP` | Maps each app metric to one or more us-gaap concepts with expected units |
| `SUPPORTED_ANNUAL_FORMS` | `10-K` and `10-K/A` only |
| `resolve_cik(ticker)` | Numeric input is zero-padded; otherwise looked up in `CIK_MAPPING` |
| `_unit_for_metric(metric_name)` | `USD/shares` for EPS, otherwise `USD` |
| `_annual_fact_for_concept(...)` | Picks the latest annual fact ending in the requested year |
| `_parse_sec_facts(data, year)` | Maps us-gaap concepts to app metric names |
| `_fetch_live_facts(cik, year)` | Calls the SEC API; handles timeouts, 429, 403, 404, other statuses, invalid JSON, and no facts |
| `get_xbrl_facts(ticker, year)` | Returns `(facts, source, reason)`; source is `SEC_EDGAR_CACHED`, `SEC_EDGAR_LIVE`, or `UNAVAILABLE` |
| `fetch_xbrl_company_facts(ticker, year)` | Compatibility wrapper returning only facts |
| `reconcile_metrics_with_xbrl(metrics, ticker, year)` | Builds itemized comparisons and the overall score |

### 10.16 `backend/seed_data.py`

**Responsibility:** create the documented demo senior auditor and three sample audits, idempotently.

| Symbol | What it does |
| --- | --- |
| `_existing_filings(user_id)` | Returns the set of `(ticker, year)` pairs already present |
| `seed()` | Initializes the schema, reuses or creates the demo account, seeds MSFT/TSLA (approved) and AAPL (pending), skips duplicates, prints ASCII-only output |

### 10.17 `backend/tests/`

| File | Focus |
| --- | --- |
| `conftest.py` | Creates an isolated temp database and uploads directory before app imports; deletes them after the session |
| `test_audit_api.py` | Basic audit API behaviour |
| `test_document_parser.py` | PDF extraction and formatting |
| `test_phase2_authorization.py` | Roles, ownership, cross-owner denial |
| `test_phase2_hardening.py` | Auth hardening and edge cases |
| `test_phase3_integration.py` | Frontend/backend integration contracts |
| `test_phase4_audit_trail.py` | Append-only trail and corrections |
| `test_phase4_document_processing.py` | Upload, extraction, document metadata |
| `test_phase4_xbrl.py` | XBRL reconciliation and availability |
| `test_phase5_regression.py` | Phase 5 WIP regression checks |
| `test_security.py` | Hashing and JWT |
| `test_stabilization_regressions.py` | B1–B8 regression tests |
| `test_validation_engine.py` | Confidence, YoY, balance-sheet rules |
| `test_xbrl_service.py` | SEC service unit tests |

---

## 11. Frontend walkthrough, file by file

### 11.1 `frontend/src/main.jsx`

Creates the React root and wraps `App` in `BrowserRouter` and `React.StrictMode`.

### 11.2 `frontend/src/App.jsx`

| Symbol | What it does |
| --- | --- |
| `AppLayout({ children })` | Navbar + Sidebar + main content area with responsive layout |
| `App()` | Public routes `/login`, `/register`; protected routes `/dashboard`, `/audit/new`, `/audit/review`, `/history`; fallback redirects to `/dashboard` |

Every protected route is wrapped in `ProtectedRoute` and `AppLayout`.

### 11.3 `frontend/src/services/api.js`

**Responsibility:** one place for HTTP calls, JWT injection, error shaping, and unauthorized handling.

| Symbol | What it does |
| --- | --- |
| `AUTH_UNAUTHORIZED_EVENT` | `'financial-auditor:unauthorized'` |
| `API_BASE_URL` | `VITE_API_BASE_URL` or `/api`, trailing slashes removed |
| `buildErrorMessage(payload, fallback)` | Handles string details, Pydantic error arrays, object details |
| `handleUnauthorized()` | Removes `token` from `localStorage` and dispatches the unauthorized event |
| `request(endpoint, options)` | Adds JSON or multipart headers, adds `Authorization: Bearer`, handles network errors, 401, non-OK responses, 204, empty bodies, and JSON/text responses |
| `api.auth.login/register/me` | Auth calls |
| `api.audit.create/uploadPdf/get/getSample/getLogs/getXbrlReconciliation/submitReview/history` | Audit calls |

### 11.4 `frontend/src/context/AuthContext.jsx`

| Symbol | What it does |
| --- | --- |
| `AuthProvider({ children })` | Holds `user`, `token`, `loading`; restores the session by calling `/auth/me`; listens for the unauthorized event |
| `clearSession()` | Removes the token and clears state |
| `login(email, password)` | Stores the token, then fetches the profile |
| `register(email, password, full_name)` | Registers, then logs in |
| `logout()` | Clears the session |
| `useAuth()` | Hook that throws if used outside the provider |

### 11.5 `frontend/src/components/`

| File | Responsibility |
| --- | --- |
| `common/Navbar.jsx` | Brand, current user name/role, logout button |
| `common/Sidebar.jsx` | Responsive navigation; `LINKS` defines Dashboard, New Filing Audit, Human Review, Audit History |
| `common/ProtectedRoute.jsx` | Shows a loading state while the session is restored; redirects unauthenticated users to `/login` with the original location |
| `common/StatusBadge.jsx` | Single status badge with `STATUS_STYLES` and `StatusIcon` |
| `audit/MetricCard.jsx` | Displays one metric; `formatValue`, `hasCorrection`, `getConfidenceBadge`; edit button when review is allowed |
| `audit/ReviewModal.jsx` | Correction form with the value, evidence snippet, and notes; marks the metric `MANUALLY_EDITED` |

### 11.6 `frontend/src/pages/`

| File | Responsibility |
| --- | --- |
| `LoginPage.jsx` | Email/password form, demo-fill button, link to register |
| `RegisterPage.jsx` | Full name, email, password; registers and navigates to dashboard |
| `DashboardPage.jsx` | Loads history, computes stats, shows recent audits |
| `AuditNewPage.jsx` | Two tabs: ticker intake and PDF upload; ticker quick picks; year and filing type |
| `AuditReviewPage.jsx` | Loads audit, metrics, logs, XBRL; three tabs; approve/reject; metric editing |
| `HistoryPage.jsx` | Table of audits with status badge, confidence, metric count, inspect link |

### 11.7 `frontend/src/utils/`

| File | Responsibility |
| --- | --- |
| `review.js` | `buildApprovePayload(metrics, comments)` and `buildRejectPayload(comments)` |
| `dashboard.js` | `summarizeAudits(history)` → `{ totalAudits, pendingCount, approvedCount, avgXbrl }` |
| `status.js` | `STATUS_LABELS`, `humanizeStatus`, `statusLabel` |

### 11.8 Frontend tests

Test files exist for:

- `MetricCard`, `ProtectedRoute`, `AuthContext`, `AuditReviewPage`, `DashboardPage`, `HistoryPage`, `LoginPage`, `RegisterPage`, `api`, `dashboard`, `review`, `status`.

Fresh result: **12 files, 53 tests, all passing** (see §18).

---

## 12. Database schema and record lifecycle

### 12.1 Tables

The database is a single SQLite file, by default `backend/auditor.db`. `init_db()` creates five application tables plus SQLite's internal `sqlite_sequence`.

#### `users`

| Column | Type | Constraints / notes |
| --- | --- | --- |
| `id` | INTEGER | Primary key, autoincrement |
| `email` | TEXT | Unique, not null |
| `hashed_password` | TEXT | Not null, `salt$hash` |
| `full_name` | TEXT | Nullable |
| `role` | TEXT | Default `auditor` |
| `created_at` | TIMESTAMP | Default `CURRENT_TIMESTAMP` |

#### `documents`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER | Primary key |
| `audit_id` | INTEGER | Legacy column; **all rows currently have NULL here** |
| `filename` | TEXT | Sanitized original name |
| `file_path` | TEXT | Absolute stored path |
| `file_size` | INTEGER | Bytes |
| `mime_type` | TEXT | Default `application/pdf` |
| `page_count` | INTEGER | Added by additive migration |
| `text_preview` | TEXT | Added by additive migration |
| `uploaded_at` | TIMESTAMP | Default `CURRENT_TIMESTAMP` |

The real link is the other direction: `filing_audits.document_id` points to `documents.id`. The `documents.audit_id` column is a legacy artefact and is not populated.

#### `filing_audits`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER | Primary key |
| `user_id` | INTEGER | Not null, references `users.id` |
| `ticker` | TEXT | Not null, uppercase |
| `year` | INTEGER | Not null |
| `filing_type` | TEXT | Not null |
| `status` | TEXT | Not null |
| `requires_human_review` | BOOLEAN | Not null |
| `confidence_overall` | REAL | Not null |
| `xbrl_accuracy` | REAL | **Nullable**; `NULL` means "no reconciliation available" |
| `document_id` | INTEGER | Nullable, references `documents.id` |
| `created_at` | TIMESTAMP | Default `CURRENT_TIMESTAMP` |
| `reviewed_at` | TIMESTAMP | Nullable |
| `reviewer_id` | INTEGER | Nullable |

#### `extracted_metrics`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER | Primary key |
| `audit_id` | INTEGER | Not null, references `filing_audits.id` with `ON DELETE CASCADE` |
| `name` | TEXT | Not null |
| `value` | REAL | Not null; current value |
| `original_value` | REAL | First extracted value, preserved after correction |
| `unit` | TEXT | Default `USD` |
| `period` | TEXT | Reporting period, added by migration |
| `confidence_score` | REAL | Not null |
| `source_snippet` | TEXT | Evidence line |
| `status` | TEXT | Not null |
| `validation_notes` | TEXT | Nullable |

#### `audit_logs`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INTEGER | Primary key |
| `audit_id` | INTEGER | Not null, references `filing_audits.id` with `ON DELETE CASCADE` |
| `metric_name` | TEXT | Nullable |
| `action` | TEXT | Not null |
| `previous_value` | REAL | Nullable |
| `new_value` | REAL | Nullable |
| `previous_status` | TEXT | Nullable |
| `new_status` | TEXT | Nullable |
| `reviewer_id` | INTEGER | Nullable |
| `reviewer_email` | TEXT | Nullable |
| `comments` | TEXT | Nullable |
| `created_at` | TIMESTAMP | Default `CURRENT_TIMESTAMP` |

### 12.2 Current database contents (read-only inspection, 2026-12-02)

| Table | Rows |
| --- | --- |
| `users` | 14 |
| `filing_audits` | 35 |
| `extracted_metrics` | 300 |
| `documents` | 21 |
| `audit_logs` | 92 |

Other observed facts:

- Audit statuses: 23 `APPROVED`, 7 `PENDING_REVIEW`, 5 `REJECTED`.
- Roles: 13 `auditor`, 1 `senior_auditor`.
- 9 audits have `xbrl_accuracy IS NULL`.
- 21 audits have a `document_id`; 0 document rows have `audit_id`.
- 212 metrics have a non-NULL `period`.
- `PRAGMA integrity_check` returns `ok`.
- Log actions observed: `AUDIT_APPROVED`, `AUDIT_AUTO_APPROVED`, `AUDIT_COMPLETED`, `AUDIT_PAUSED_FOR_REVIEW`, `AUDIT_REJECTED`, `METRIC_APPROVED`, `METRIC_CORRECTED`, `METRIC_REJECTED`.

> These counts describe the local development database at the time of writing. They are evidence, not product metrics. Do not present them as user adoption or accuracy results.

### 12.3 Lifecycle of an audit record

```text
INTAKE
  INSERT filing_audits (status = PENDING_REVIEW or APPROVED)
  INSERT extracted_metrics (one per metric)
  INSERT audit_logs (AUDIT_PAUSED_FOR_REVIEW or AUDIT_AUTO_APPROVED)

REVIEW (only if PENDING_REVIEW)
  optional: UPDATE extracted_metrics.value
            INSERT audit_logs (METRIC_CORRECTED or METRIC_APPROVED/REJECTED)
  UPDATE filing_audits.status, requires_human_review = 0, reviewed_at, reviewer_id
  INSERT audit_logs (AUDIT_<STATUS>)

READ
  SELECT filing_audits + extracted_metrics + audit_logs
  SELECT documents via filing_audits.document_id
```

There is no application endpoint that updates or deletes `audit_logs`. That is the append-only guarantee.

### 12.4 The legacy accuracy cleanup

Early versions gave `filing_audits.xbrl_accuracy` a schema default of `95.0`. That meant old rows looked like they had been reconciled when they had not. `init_db()` contains an idempotent `UPDATE` that sets `xbrl_accuracy = NULL` only when all three conditions hold:

1. the value is exactly `95.0`;
2. `document_id IS NULL`;
3. no metric for that audit has a non-NULL `period`.

Genuine reconciliations always store a period, so they are not touched. The migration never deletes rows.

---

## 13. The eleven major features

Each feature below follows the same shape: what the user sees, what the system does, where the code lives, and what the honest limitation is.

### Feature 1 — Registration and login

**What the user sees.** A registration form (name, email, password) and a login form with a demo-fill button.

**What happens.**

- `RegisterPage` calls `register()` in `AuthContext`, which calls `POST /api/auth/register`, then logs in automatically.
- `LoginPage` calls `login()`, which stores the JWT and fetches `/auth/me`.
- The JWT is stored in `localStorage` under `token`.
- A 401 from any API call dispatches `financial-auditor:unauthorized`, and `AuthContext` clears the session.

**Where.**

- Backend: `api/auth.py` (`register`, `login`, `get_me`), `core/security.py` (`hash_password`, `verify_password`, `create_access_token`).
- Frontend: `pages/LoginPage.jsx`, `pages/RegisterPage.jsx`, `context/AuthContext.jsx`, `services/api.js`.

**Limit.** No email verification, password policy, MFA, refresh token, or server-side revocation list.

### Feature 2 — Roles and ownership enforcement

**What the user sees.** A role label in the navbar; a regular auditor only sees their own history; a senior auditor sees everyone's queue.

**What happens.**

- `require_role("admin")` protects `POST /api/auth/users`.
- `_require_audit_access()` allows the owner or a privileged reviewer.
- `get_audit_history()` passes `user_id=None` for privileged reviewers, otherwise the caller's id.

**Where.**

- `api/deps.py` (`ROLE_HIERARCHY`, `has_min_role`, `require_role`).
- `api/audit.py` (`_is_privileged_reviewer`, `_require_audit_access`, `get_audit_history`, `submit_human_review`).

**Limit.** The hierarchy is a simple integer comparison. There is no per-firm tenancy and no object-level permission table.

### Feature 3 — Ticker/EDGAR intake

**What the user sees.** Quick-pick cards for AAPL, MSFT, TSLA, NVDA; a free-text ticker field; year and filing type selectors.

**What happens.**

- `POST /api/audit/create` calls `execute_audit()`.
- Only AAPL, MSFT, and TSLA for 2023 exist in `FILING_FIXTURES`.
- An unknown ticker/year returns a clear `ValueError`, which FastAPI converts into an error response.

**Where.** `api/audit.py` (`create_audit`), `services/audit_service.py` (`execute_audit`), `services/mock_data.py` (`FILING_FIXTURES`).

**Limit.** This is **not** a live EDGAR document download. It is curated fixture data. The UI label "Direct EDGAR / Ticker Intake" describes the intent, but the implementation reads a local fixture dictionary.

### Feature 4 — PDF upload and validation

**What the user sees.** A drag-and-drop area that accepts PDFs up to 50 MB, with explicit notes that scanned PDFs are rejected.

**What happens.**

- The client checks the extension and size.
- The server checks the extension again, reads the bytes, and calls `process_pdf_document_audit()`.
- `validate_pdf_file()` checks non-empty, size, and `%PDF-` magic bytes.
- The file is stored with a sanitized name and a UUID fragment.
- `extract_document()` reads text and tables.
- If no text is found, `pypdf` is tried; if still empty, the request fails with an explicit "scanned/image-only; OCR is not implemented" message.
- On any failure before the audit is committed, the stored file and document row are removed.

**Where.** `api/audit.py` (`upload_pdf_audit`), `services/audit_service.py` (`process_pdf_document_audit`), `services/document_parser.py` (`validate_pdf_file`, `sanitize_filename`, `extract_document`).

**Limit.** No OCR. No virus scanning. No PDF sandboxing. The parser is heuristic.

### Feature 5 — Financial metric extraction

**What the user sees.** Up to ten metric cards with values, units, periods, confidence badges, and source snippets.

**What happens.**

- `_extract_metrics_from_pages()` scans each line of each page.
- `METRIC_PATTERNS` finds label matches.
- `_select_value_token()` picks the most plausible number on the line using a scoring heuristic.
- `_detect_scale()` and `_apply_scale()` convert "in millions" style statements to absolute values.
- `_detect_period()` attaches a reporting period.
- The best candidate per metric is kept.
- Metrics that are not found are omitted, not invented.

**Where.** `services/document_parser.py`.

**Limit.** Complex multi-column tables, footnotes, and unusual layouts can defeat the regex approach. The parser is deliberately conservative and may return fewer metrics rather than wrong ones.

### Feature 6 — Confidence scoring

**What the user sees.** A badge such as "96% High", "78% Review", or "69% Flagged".

**What happens.**

- `_candidate_confidence()` starts at `0.88`.
- `+0.04` if the line contains a currency symbol.
- `+0.02` if the full document contains "consolidated".
- `−0.12` if the line contains "unaudited".
- `−0.12` if the line contains "estimated" or "footnote".
- Clamped to `0.50–0.99` and rounded to two decimals.
- `MetricCard` displays thresholds at 85% and 70%.

**Important distinction.** The badge thresholds in `MetricCard` are presentational. The *validation* threshold is exactly `0.85` in `audit_service.py`. A metric at 0.84 is flagged; a metric at 0.85 is not.

**Limit.** This is a heuristic, not a calibrated probability. Do not describe it as "the model is 96% confident" in a statistical sense. It is a rule-based score.

### Feature 7 — Balance-sheet identity validation

**What the user sees.** A validation note such as "Balance Sheet Imbalance: Assets != Liabilities + Equity (variance > 5%)."

**What happens.**

- Only the `Total Liabilities` metric triggers the check (once per filing).
- Equity is resolved by `_resolve_equity()` in this order:
  1. a dedicated `Shareholders' Equity` metric;
  2. an `equity` hint on the liabilities metric;
  3. an `equity` hint on any other metric.
- If assets and equity are available:

```text
difference_ratio = |assets − (liabilities + equity)| / assets
flag if difference_ratio > 0.05
```

- If equity is missing, the code adds "Balance Sheet identity not verified: equity data is unavailable." It does not substitute a constant.

**Where.** `services/audit_service.py` (`_resolve_equity`, `run_validation_checks`).

**Limit.** If the filing does not contain equity, the identity cannot be checked. That is reported honestly.

### Feature 8 — YoY anomaly detection

**What the user sees.** A note such as "YoY variance of 283.0% exceeds 30% volatility threshold."

**What happens.**

- Only metrics with a `prior_year_value` are checked.
- If the prior value is zero, the code records that the variance could not be computed.
- Otherwise:

```text
pct_change = |(current − prior) / prior| × 100
flag if pct_change > 30
```

**Where.** `services/audit_service.py` (`run_validation_checks`).

**Limit.** The PDF path does not currently extract two years into `prior_year_value`; the curated fixtures do. So this rule is exercised mainly by ticker intake and tests.

### Feature 9 — SEC XBRL reconciliation

**What the user sees.** A table with extracted value, SEC fact, variance, and status; an overall accuracy badge; an explicit "SEC XBRL data unavailable" banner when appropriate.

**What happens.**

- `reconcile_metrics_with_xbrl()` calls `get_xbrl_facts()`.
- `get_xbrl_facts()` uses the cache when present and `SEC_XBRL_REFRESH` is not `1`.
- Otherwise it resolves the CIK and calls the SEC Company Facts API with a 5-second timeout and a descriptive User-Agent.
- Each metric is compared:

```text
difference = |extracted − xbrl|
percentage_diff = difference / |xbrl| × 100
```

- Score bands:

| Percentage difference | Status | Score | Verified |
| --- | --- | --- | --- |
| < 0.1% | `EXACT_MATCH` | 100 | true |
| < 2.0% | `WITHIN_TOLERANCE` | 95 | true |
| < 10.0% | `MINOR_DISCREPANCY` | 75 | false |
| ≥ 10.0% | `DISCREPANCY` | 40 | false |
| XBRL value is 0 | `NOT_COMPARABLE` | none | false |
| No XBRL fact for metric | `NO_XBRL_REFERENCE` | none | false |

- `overall_accuracy_percentage` is the mean of the scores for comparable metrics, rounded to one decimal. If no metric is comparable, it is `null`.

**Where.** `services/xbrl_service.py`.

**Limit.** The live SEC path is **not verified** in the current environment. The tested path is the curated cache. The cache covers AAPL (2022, 2023), MSFT (2023), TSLA (2023), NVDA (2024), AMZN (2023), META (2023), and GOOGL (2023). An unknown ticker returns `UNAVAILABLE` and `xbrl_accuracy = null`.

### Feature 10 — Human review checkpoint and metric correction

**What the user sees.** An amber banner when the filing is `PENDING_REVIEW` and has flagged metrics; a "Modify" button on each metric; an "Approve & Finalize" and "Reject Filing" pair; a notes field.

**What happens.**

- `ReviewModal` edits the value and notes locally.
- `buildApprovePayload()` sends `EDIT` for `MANUALLY_EDITED` metrics and `APPROVE` for the rest.
- `AuditRepository.update_review()`:
  - sets `status`, `requires_human_review = 0`, `reviewed_at`, `reviewer_id`;
  - for a corrected metric, updates `value`, `status = MANUALLY_EDITED`, `validation_notes`, and `original_value = COALESCE(original_value, old_value)`;
  - logs `METRIC_CORRECTED`;
  - for unchanged approved metrics, sets `status = APPROVED` and logs `METRIC_APPROVED`;
  - for rejected metrics, logs `METRIC_REJECTED`;
  - logs the overall `AUDIT_<STATUS>`.
- `MetricCard` shows "Original: …" when `original_value !== value`.

**Where.** `api/audit.py` (`submit_human_review`), `database.py` (`update_review`), `components/audit/ReviewModal.jsx`, `components/audit/MetricCard.jsx`, `utils/review.js`.

**Limit.** There is no optimistic concurrency control. Two reviewers could overwrite each other; the trail would show both actions, but the last write wins.

### Feature 11 — Append-only trail, history, and dashboard

**What the user sees.** A chronological trail tab; a history table; dashboard cards for total audits, pending, average XBRL accuracy, and approved/finalized.

**What happens.**

- Every intake and review writes to `audit_logs`.
- `GET /api/audit/{id}/logs` returns the trail.
- `GET /api/audit/history` returns up to 50 newest audits, owner-filtered unless privileged.
- `summarizeAudits()` derives the dashboard numbers.
- `StatusBadge` and `statusLabel` keep status wording consistent.

**Where.** `database.py` (`AuditLogRepository`, `list_history`), `api/audit.py`, `pages/HistoryPage.jsx`, `pages/DashboardPage.jsx`, `utils/dashboard.js`, `utils/status.js`, `components/common/StatusBadge.jsx`.

**Limit.** History is capped at 50 rows and has no pagination, search, or date filter. The trail has no export.

---

## 14. Workflow diagrams

The six workflow diagrams below use Mermaid. The system, frontend/backend, database ER, and end-to-end diagrams are in `docs/PROJECT_ARCHITECTURE.md`; together the two documents contain the ten required diagrams.

### 14.1 Registration and login (Diagram 3)

```mermaid
sequenceDiagram
    participant U as User
    participant UI as React UI
    participant API as FastAPI
    participant DB as SQLite

    U->>UI: Submit registration form
    UI->>API: POST /api/auth/register
    API->>DB: Check email and insert auditor with PBKDF2 hash
    DB-->>API: User row
    API-->>UI: 201 user profile
    UI->>API: POST /api/auth/login
    API->>DB: Load user by email
    DB-->>API: Salt and hash
    API->>API: Verify password and sign HS256 JWT
    API-->>UI: access_token
    UI->>UI: Store token in localStorage
    UI->>API: GET /api/auth/me with Bearer token
    API-->>UI: Profile
    UI-->>U: Dashboard
```

### 14.2 PDF upload and extraction (Diagram 4)

```mermaid
flowchart TD
    A["User selects a PDF"] --> B["Client checks .pdf and 50 MB"]
    B --> C["POST /api/audit/upload-pdf"]
    C --> D{"JWT valid?"}
    D -- No --> E["401 Unauthorized"]
    D -- Yes --> F["Validate magic bytes and size"]
    F --> G["Save to UPLOAD_DIR with sanitized UUID name"]
    G --> H["pdfplumber text and tables"]
    H --> I{"Text found?"}
    I -- No --> J["pypdf fallback"]
    J --> K{"Still no text?"}
    K -- Yes --> L["400 scanned or corrupt; delete file"]
    I -- Yes --> M["Regex metric extraction"]
    M --> N{"Metrics found?"}
    N -- No --> O["400 no metrics; cleanup"]
    N -- Yes --> P["Create document row"]
    P --> Q["execute_audit validation and XBRL"]
    Q --> R["Persist audit, metrics, and intake log"]
    R --> S["201 AuditResponse"]
```

### 14.3 Ticker audit (Diagram 5)

```mermaid
flowchart TD
    A["POST /api/audit/create"] --> B{"Curated fixture for ticker and year?"}
    B -- No --> C["400 choose PDF or supported ticker"]
    B -- Yes --> D["Copy fixture metrics"]
    D --> E["Attach period FY year"]
    E --> F["run_validation_checks"]
    F --> G["reconcile_metrics_with_xbrl"]
    G --> H{"Any metric flagged?"}
    H -- Yes --> I["status PENDING_REVIEW"]
    H -- No --> J["status APPROVED"]
    I --> K["AuditRepository.create_audit"]
    J --> K
    K --> L["Append intake log"]
    L --> M["201 AuditResponse"]
```

### 14.4 Validation engine (Diagram 6)

```mermaid
flowchart TD
    A["Metric list"] --> B["For each metric"]
    B --> C{"confidence below 0.85?"}
    C -- Yes --> D["FLAGGED and review"]
    C -- No --> E{"prior_year_value present?"}
    D --> E
    E -- Yes --> F{"absolute change above 30 percent?"}
    F -- Yes --> G["FLAGGED and review"]
    F -- No --> H{"metric is Total Liabilities?"}
    E -- No --> H
    G --> H
    H -- Yes --> I{"assets and equity known?"}
    I -- Yes --> J{"difference above 5 percent of assets?"}
    J -- Yes --> K["FLAGGED and review"]
    J -- No --> L["keep current status"]
    I -- No --> M["note equity unavailable"]
    H -- No --> L
    L --> N["Next metric"]
    K --> N
    M --> N
    N --> O["Average confidence"]
    O --> P{"requires_review?"}
    P -- Yes --> Q["PENDING_REVIEW"]
    P -- No --> R["APPROVED"]
```

### 14.5 XBRL reconciliation (Diagram 7)

```mermaid
flowchart TD
    A["reconcile_metrics_with_xbrl"] --> B["get_xbrl_facts"]
    B --> C{"Cached ticker and year and refresh off?"}
    C -- Yes --> D["source SEC_EDGAR_CACHED"]
    C -- No --> E{"CIK known?"}
    E -- Yes --> F["GET data.sec.gov companyfacts"]
    F --> G{"HTTP 200 and annual facts?"}
    G -- Yes --> H["source SEC_EDGAR_LIVE"]
    G -- No --> I["Record reason"]
    E -- No --> I
    I --> J{"Cache exists?"}
    J -- Yes --> D
    J -- No --> K["source UNAVAILABLE with empty facts"]
    D --> L["Compare each metric"]
    H --> L
    K --> L
    L --> M{"XBRL value exists?"}
    M -- No --> N["NO_XBRL_REFERENCE"]
    M -- Yes --> O["percentage difference and score band"]
    O --> P["Average matched scores or null"]
    N --> P
    P --> Q["Return report with data_available and source"]
```

### 14.6 Review and approval (Diagram 8)

```mermaid
sequenceDiagram
    participant U as Reviewer
    participant UI as Review page
    participant API as FastAPI
    participant DB as SQLite

    U->>UI: Open audit id
    UI->>API: GET audit, logs, and XBRL
    API->>DB: Ownership check and reads
    API-->>UI: Audit, metrics, logs, reconciliation
    U->>UI: Edit metric value and notes
    UI->>UI: Mark MANUALLY_EDITED locally
    U->>UI: Approve and Finalize
    UI->>API: POST /api/audit/id/review with metric_updates
    API->>DB: Update status and metrics
    API->>DB: Append METRIC_CORRECTED, METRIC_APPROVED, AUDIT_APPROVED
    API-->>UI: Updated audit
    UI-->>U: Success message and refreshed trail
```

---

## 15. API reference

All endpoints are under the `/api` prefix except `/` and `/health`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/` | No | Service message |
| GET | `/health` | No | Health check |
| POST | `/api/auth/register` | No | Create a regular auditor |
| POST | `/api/auth/users` | Admin | Create a user with an explicit role |
| POST | `/api/auth/login` | No | Obtain a JWT |
| GET | `/api/auth/me` | Bearer | Current profile |
| POST | `/api/audit/create` | Bearer | Ticker/year intake |
| POST | `/api/audit/upload-pdf` | Bearer | PDF intake |
| GET | `/api/audit/sample` | Bearer | Newest own audit or a new AAPL sample |
| GET | `/api/audit/history` | Bearer | Up to 50 audits, owner-filtered |
| GET | `/api/audit/{audit_id}` | Bearer + access | Audit detail |
| GET | `/api/audit/{audit_id}/logs` | Bearer + access | Audit trail |
| GET | `/api/audit/{audit_id}/xbrl-reconciliation` | Bearer + access | XBRL comparison |
| POST | `/api/audit/{audit_id}/review` | Bearer + access | Approve, edit, or reject |

### 15.1 Illustrative request and response

> **Illustrative only.** The values below are simplified examples meant to show shape. They are not a claim about a specific stored row.

Create an audit:

```http
POST /api/audit/create
Authorization: Bearer <token>
Content-Type: application/json

{
  "ticker": "AAPL",
  "year": 2023,
  "filing_type": "10-K"
}
```

Illustrative response (`201`):

```json
{
  "id": 101,
  "ticker": "AAPL",
  "year": 2023,
  "filing_type": "10-K",
  "status": "PENDING_REVIEW",
  "requires_human_review": true,
  "confidence_overall": 0.89,
  "xbrl_accuracy": 100.0,
  "document_id": null,
  "metrics": [
    {
      "name": "Total Revenue",
      "value": 383285000000.0,
      "original_value": 383285000000.0,
      "unit": "USD",
      "period": "FY2023",
      "confidence_score": 0.96,
      "source_snippet": "Total net sales were $383,285 million in fiscal 2023.",
      "status": "AUTO_VERIFIED",
      "validation_notes": null
    }
  ],
  "logs": [
    {
      "action": "AUDIT_PAUSED_FOR_REVIEW",
      "reviewer_email": "auditor@example.com",
      "comments": "Automated filing intake and validation completed with confidence 89%."
    }
  ]
}
```

Submit a review:

```http
POST /api/audit/101/review
Authorization: Bearer <token>
Content-Type: application/json

{
  "overall_decision": "APPROVE",
  "metric_updates": [
    {
      "metric_name": "Net Income",
      "decision": "EDIT",
      "corrected_value": 97000000000,
      "reviewer_notes": "Corrected against the consolidated statement of operations."
    }
  ],
  "comments": "Verified against the filing."
}
```

XBRL reconciliation response shape (illustrative):

```json
{
  "ticker": "AAPL",
  "year": 2023,
  "overall_accuracy_percentage": 100.0,
  "total_metrics_compared": 9,
  "matched_metrics_count": 9,
  "items": [
    {
      "metric_name": "Total Revenue",
      "extracted_value": 383285000000.0,
      "xbrl_value": 383285000000.0,
      "difference": 0.0,
      "percentage_diff": 0.0,
      "variance_percentage": 0.0,
      "status": "EXACT_MATCH",
      "verified": true,
      "unit": "USD"
    }
  ],
  "data_available": true,
  "source": "SEC_EDGAR_CACHED",
  "unavailable_reason": null
}
```

### 15.2 Error behaviour

| Situation | Status | Body shape |
| --- | --- | --- |
| Missing/invalid token | 401 | `{"detail": "Could not validate credentials."}` |
| Insufficient role | 403 | `{"detail": "Access denied: Requires '<role>' role or higher."}` |
| Another owner's audit | 403 | `{"detail": "You do not have permission to access this audit."}` |
| Audit not found | 404 | `{"detail": "Audit with ID <id> not found."}` |
| Bad PDF / no metrics | 400 | `{"detail": "<explanatory message>"}` |
| Duplicate email | 400 | `{"detail": "A user with this email already exists."}` |
| Unexpected PDF failure | 500 | `{"detail": "Error processing PDF document: ..."}` |

---

## 16. The rules and formulas

### 16.1 Confidence threshold

```text
flag if confidence_score < 0.85
```

### 16.2 YoY variance

```text
pct_change = abs((current − prior) / prior) * 100
flag if pct_change > 30
```

Guard: if `prior == 0`, do not divide; record that variance could not be computed.

### 16.3 Balance-sheet identity

```text
calc_assets = total_liabilities + equity
diff_pct = abs(total_assets − calc_assets) / total_assets
flag if diff_pct > 0.05
```

Guard: if equity is unknown, do not guess; add a note.

### 16.4 Overall confidence

```text
avg_confidence = round(sum(metric confidence) / number of metrics, 2)
```

If there are no metrics, the code returns `1.0`. In practice, `execute_audit()` rejects an empty metric list before this point.

### 16.5 XBRL percentage difference

```text
difference = abs(extracted − xbrl)
percentage_diff = round(difference / abs(xbrl) * 100, 2)
```

### 16.6 XBRL overall accuracy

```text
overall_accuracy = round(sum(score for comparable metrics) / count, 1)
```

If `count == 0`, `overall_accuracy = None`.

### 16.7 Role hierarchy

```text
auditor = 1
senior_auditor = 2
admin = 3
allowed if user_level >= required_level
unknown user role = 0
unknown required role = 99
```

---

## 17. Security: what is real and what is not

### 17.1 Implemented controls

| Control | Reality |
| --- | --- |
| Password hashing | PBKDF2-HMAC-SHA256, 100,000 iterations, 16-byte random salt |
| Password comparison | `hmac.compare_digest` to reduce timing leakage |
| Token signing | HS256 with a server-side secret |
| Token expiry | 24 hours by default, checked on every request |
| Token verification | Manual HMAC verification; no anonymous fallback |
| Authorization | Role hierarchy plus per-audit ownership checks |
| SQL injection | Parameterized SQL throughout `database.py` |
| Path traversal | `sanitize_filename()` strips directories and control characters; ticker is sanitized before use in a filename |
| Upload size | 50 MB limit enforced in the parser |
| PDF type | Extension check plus `%PDF-` magic bytes |
| Production secret guard | `APP_ENV=production` refuses the development fallback secret |
| CORS | Explicit allowed-origin list from `ALLOWED_ORIGINS` |
| Audit trail | Append-only by application design; no update/delete endpoint |
| Secrets in docs | Not printed; `.env` is gitignored |

### 17.2 Not implemented

| Missing control | Consequence |
| --- | --- |
| Email verification | Anyone can register with any unused email |
| Password policy | A one-character password is accepted |
| Account lockout / rate limiting | Brute-force attempts are not slowed by the app |
| MFA | No second factor |
| Refresh tokens / revocation | A stolen token is valid until expiry; logout only clears the client |
| Server-side session store | The server is stateless; it cannot revoke a single device |
| CSRF protection | Bearer tokens are not sent automatically by browsers, so classic CSRF is limited, but there is no explicit token |
| HTTPS enforcement | Not enforced by the app; deployment must provide TLS |
| File content antivirus scan | Not implemented |
| PDF sandboxing | Parsing happens in-process |
| Encryption at rest | SQLite file is plaintext |
| Audit-log tamper evidence | No hash chain or signature; a filesystem user could edit rows |
| Least-privilege DB user | SQLite has no per-table user model here |
| Dependency pinning | Requirements use `>=`, not exact hashes |

### 17.3 Token storage trade-off

The frontend stores the JWT in `localStorage`. This is simple and survives refresh, but it is readable by any JavaScript running on the origin. A production system would consider HttpOnly secure cookies with CSRF protection, or a short-lived access token plus a refresh token. This project does not implement that.

### 17.4 Honest security statement

> The application implements real password hashing, signed tokens, role checks, ownership checks, parameterized SQL, and upload validation. It is suitable for a local academic demonstration. It is not hardened for public internet exposure without TLS, rate limiting, secret rotation, dependency review, and a production database.

---

## 18. Testing: fresh results and historical results

### 18.1 Fresh results run on 2026-12-02

These commands were run against the current working tree during this documentation task.

#### Backend

```powershell
cd E:\financial-filing-auditor
$env:PYTHONPATH = "$env:TEMP\ffa-deps;backend"
python -m pytest -q
```

Result:

```text
102 passed, 137 warnings in 11.78s
```

The warnings are pre-existing `datetime.utcnow()` deprecation warnings in `models/audit.py`, `models/user.py`, and `core/security.py`. They are not failures.

Why `PYTHONPATH` includes `%TEMP%\ffa-deps`: the machine does not have the project dependencies installed in the default interpreter, so the verification used the scratch dependency directory created during earlier stabilization work. This is an environment workaround, not a repository change. `pytest.ini` supplies `pythonpath = backend` for the `app.*` imports.

#### Frontend

```powershell
cd E:\financial-filing-auditor\frontend
npm test -- --reporter=basic
```

Result:

```text
Test Files  12 passed (12)
Tests       53 passed (53)
Duration    14.60s
```

#### Production build

```powershell
cd E:\financial-filing-auditor\frontend
npm run build
```

Result:

```text
vite v5.4.21 building for production...
✓ 1490 modules transformed.
dist/index.html                 0.73 kB │ gzip:  0.43 kB
dist/assets/index-*.css        23.81 kB │ gzip:  4.85 kB
dist/assets/index-*.js        235.91 kB │ gzip: 69.00 kB
✓ built in 3.56s
```

`frontend/dist/` is gitignored. The build does not change tracked source.

#### Database integrity

Read-only inspection:

```text
PRAGMA integrity_check = ok
users = 14, filing_audits = 35, extracted_metrics = 300,
documents = 21, audit_logs = 92
```

### 18.2 Historical results (from `PRE_PHASE5_STABILIZATION_REPORT.md`)

These are quoted, not re-run during this documentation task:

| Area | Historical result |
| --- | --- |
| Backend tests | 102 passed (same total as fresh) |
| Frontend tests | 53 passed, 12 files (same total as fresh) |
| Production build | success, 235.91 kB JS / 69.00 kB gzip |
| Live API workflow | 39/39 PASS through the Vite proxy |
| Browser workflow | 17/17 PASS main + 4/4 PASS follow-up |
| Database integrity | `PRAGMA integrity_check = ok`, `foreign_key_check = []` |
| Documented startup | verified on port 8011 with `--reload` |

The historical API and browser workflows are the strongest end-to-end evidence available. They were **not** repeated during documentation because the task is documentation-only and the services were already verified. They should be repeated after any code change.

### 18.3 What the tests cover

The backend suite covers:

- authentication, token rejection, role escalation attempts;
- per-audit ownership and cross-owner denial;
- PDF validation and extraction;
- confidence, YoY, and balance-sheet rules;
- XBRL reconciliation, cached facts, and unavailable data;
- metric correction and original-value preservation;
- append-only trail behaviour;
- stabilization regressions B1–B8.

The frontend suite covers:

- protected routes;
- auth context and API client;
- login and registration flows;
- dashboard statistics, including NULL accuracy exclusion;
- history status labels;
- metric card formatting and confidence badges;
- review payload construction;
- status label mapping.

### 18.4 What is not covered by automated tests

- Live SEC network calls (mocked only).
- Real OCR (not implemented).
- Docker/Nginx (Phase 5 WIP, unverified).
- Multi-user concurrency.
- Long-running token expiry and refresh rotation.
- Load and performance.
- Browser compatibility beyond the tested Chromium/Playwright environment.

---

## 19. Implementation honesty matrix

| Capability | Status | Evidence / caveat |
| --- | --- | --- |
| Registration and login | **Implemented** | API + UI + tests |
| JWT session restore | **Implemented** | `/auth/me`, `AuthContext` |
| Role hierarchy | **Implemented** | `ROLE_HIERARCHY`, 403 tests |
| Cross-owner review | **Implemented** | `_is_privileged_reviewer`, browser test |
| Ticker intake | **Implemented (curated only)** | AAPL/MSFT/TSLA 2023 fixtures |
| Live EDGAR document download | **Not implemented** | The ticker path reads local fixtures, not EDGAR |
| PDF upload | **Implemented** | multipart endpoint, size/magic checks |
| PDF text extraction | **Implemented** | pdfplumber + pypdf fallback |
| OCR for scanned PDFs | **Not implemented** | Rejected with an explicit message |
| Metric extraction | **Implemented** | Ten regex-defined metrics |
| Confidence scoring | **Implemented (heuristic)** | `_candidate_confidence` |
| Balance-sheet check | **Implemented** | 5% tolerance |
| YoY check | **Implemented** | 30% threshold; needs prior-year data |
| SEC XBRL cached reconciliation | **Implemented** | Curated official facts |
| Live SEC XBRL fetch | **Implemented but unverified** | Code exists; network path not exercised |
| XBRL honest unavailability | **Implemented** | `null` accuracy, `UNAVAILABLE` |
| Human review | **Implemented** | Approve/reject/correct |
| Original value preservation | **Implemented** | `original_value` + `COALESCE` |
| Append-only trail | **Implemented (application level)** | No update/delete endpoint |
| Dashboard and history | **Implemented** | Real backend data |
| Pagination/search | **Not implemented** | History limit 50 |
| Email verification | **Not implemented** | — |
| Password reset | **Not implemented** | — |
| MFA | **Not implemented** | — |
| Rate limiting | **Not implemented** | — |
| Docker/Nginx deployment | **Unverified WIP** | Files exist; not built or run in this task |
| CI pipeline | **Not implemented** | Manual commands only |
| Alembic-style migrations | **Not implemented** | Additive `init_db()` migrations |
| Multi-tenancy | **Not implemented** | Single deployment |
| Load testing | **Not done** | — |
| Accessibility audit | **Not done** | — |

---

## 20. Limitations and risks

### 20.1 Functional limitations

1. **Ticker intake is not live EDGAR.** It is a curated fixture set. The UI wording can mislead; the code is explicit.
2. **PDF parsing is heuristic.** Complex tables, multi-column layouts, and footnotes can defeat the regexes. The system prefers omission over invention, so a filing may yield fewer than ten metrics.
3. **No OCR.** Scanned PDFs are rejected. This is honest but limits real-world use.
4. **YoY is rarely exercised on PDFs.** The PDF path does not extract two years; the fixtures do.
5. **XBRL coverage is limited.** Only seven tickers/years are cached. Unknown companies return `UNAVAILABLE`.
6. **History is capped at 50.** No pagination.
7. **No concurrency control.** Two reviewers can overwrite each other.
8. **No export.** The trail is viewable only in the UI/API.

### 20.2 Security and operational risks

1. **SQLite single-writer.** Concurrent writes can block; the 30-second timeout reduces but does not remove contention.
2. **Plaintext database.** Anyone with file access can read or edit it.
3. **localStorage token.** XSS would expose the token.
4. **No rate limiting.** Credential stuffing is not slowed.
5. **No dependency pinning.** `>=` ranges can pull breaking changes.
6. **Default development secret.** Safe for local use, refused in production by the guard.
7. **Unused dependencies.** SQLAlchemy, python-jose, passlib, email-validator, and requests are declared but unused; they enlarge the attack surface and confuse onboarding.
8. **Phase 5 files are unverified.** Docker/Nginx may not work as written; do not present them as deployed.

### 20.3 Data-honesty risks

1. **Legacy accuracy rows.** Audits 8–11 predate periods but carry `100.0` from a genuine cached MSFT reconciliation. The migration left them because they cannot be proven to be placeholders. This is disclosed in the stabilization report.
2. **Confidence is not probability.** Do not describe the score as a calibrated model probability.
3. **Demo data is additive.** The local database contains verification accounts and audits. Do not present row counts as production usage.

---

## 21. How to run the project

These commands match `README.md` and the verified stabilization report.

### 21.1 Prerequisites

- Python 3.11 or newer.
- Node.js 18 or newer.
- PowerShell on Windows (commands below are PowerShell).

### 21.2 Setup

```powershell
cd E:\financial-filing-auditor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

cd frontend
npm install
cd ..
```

### 21.3 Optional configuration

```powershell
Copy-Item .env.example .env
```

Edit `.env` if needed. Key points:

- process environment wins over `.env`;
- `<repo>/.env` is loaded before `<repo>/backend/.env`;
- relative `DATABASE_PATH` and `UPLOAD_DIR` resolve against the repository root;
- `APP_ENV=production` refuses the development secret.

### 21.4 Optional demo data

```powershell
python backend\seed_data.py
```

The seeder is idempotent: it reuses an existing demo account and skips filings that already exist.

### 21.5 Start the backend

```powershell
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

The command must run from `backend/` because imports are `app.*`.

- API: `http://localhost:8000/api`
- Docs: `http://localhost:8000/docs`
- Health: `http://localhost:8000/health`

### 21.6 Start the frontend

```powershell
cd frontend
npm run dev
```

- UI: `http://localhost:5173`
- Vite proxies `/api` to `http://localhost:8000`; override with `VITE_PROXY_TARGET`.

### 21.7 Tests

```powershell
# Backend
cd E:\financial-filing-auditor
python -m pytest -q

# Frontend
cd frontend
npm test
npm run build
```

### 21.8 Docker (Phase 5 WIP — unverified)

`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, and `frontend/nginx.conf` exist but were not built or run during this task. Do not claim they work. The compose file also contains a placeholder secret and does not set `APP_ENV=production`; rotate the secret before any real deployment.

---

## 22. Explaining the project in 5 minutes

Use this when someone asks, "What did you build?"

> I built a web application that audits the numbers in company financial filings. A user signs in, chooses a ticker or uploads a 10-K PDF, and the system extracts up to ten standard metrics such as revenue, net income, assets, liabilities, and EPS. It scores its confidence in each extraction, checks three things: whether confidence is below 85%, whether a value moved more than 30% year over year, and whether Assets equals Liabilities plus Equity within 5%. It also compares each number with official SEC XBRL facts.
>
> If nothing is flagged, the filing is approved automatically. If anything is flagged, it goes to a human review queue. The reviewer sees the exact source snippet, can correct a value while keeping the original, and can approve or reject. Every intake and decision is written to an append-only audit trail.
>
> The backend is FastAPI with SQLite, the frontend is React with Vite and Tailwind, and authentication uses PBKDF2 password hashing and signed JWTs. The honest limitations are: ticker intake uses curated fixtures rather than live EDGAR downloads, PDF parsing is regex-based and cannot handle scanned documents, and the live SEC network path is coded but not verified in this environment.

That is about 200 words and fits comfortably in five minutes with a short demo.

---

## 23. Explaining the project in 15 minutes

### Minute 0–2: Problem and scope

- Financial filings are long and easy to misread.
- Manual entry causes transcription, consistency, and traceability errors.
- Full automation is not trustworthy enough to be the final word.
- The project automates extraction and cross-checking, but a human controls uncertain results.
- Scope: filing data verification, not a statutory audit.

### Minute 2–5: Architecture

- React SPA → FastAPI → SQLite.
- Five tables: users, documents, filing_audits, extracted_metrics, audit_logs.
- Two intake paths: curated ticker fixture or PDF upload.
- Services: parser, validation engine, XBRL reconciliation.
- Auth: PBKDF2 + HS256 JWT; roles auditor, senior_auditor, admin.

Show the system diagram from `docs/PROJECT_ARCHITECTURE.md`.

### Minute 5–8: The workflow

1. Register/login.
2. Start an audit.
3. Extract metrics.
4. Validate confidence, YoY, balance sheet.
5. Reconcile with SEC XBRL.
6. Auto-approve or pause.
7. Human review: inspect, correct, approve/reject.
8. Trail, history, dashboard.

Show the end-to-end diagram and the review sequence diagram.

### Minute 8–11: The rules

- Confidence < 0.85 → flag.
- |YoY| > 30% → flag.
- |Assets − (Liabilities + Equity)| / Assets > 5% → flag.
- Any flag → `PENDING_REVIEW`; no flag → `APPROVED`.
- XBRL score bands: <0.1% = 100, <2% = 95, <10% = 75, else 40.
- No XBRL data → `null`, never a fake score.

### Minute 11–13: Honest engineering

- Heuristic confidence, not ML.
- Curated XBRL cache, live path unverified.
- Regex parser, no OCR.
- SQLite, single writer.
- Application-level append-only trail.
- Phase 5 Docker/Nginx unverified.
- Tests: 102 backend, 53 frontend, build OK, historical 39 API checks and 17+4 browser checks.

### Minute 13–15: Demo and close

- Sign in.
- Create a ticker audit; show the pending-review banner and low-confidence metric.
- Open the XBRL tab; show exact matches and the cash `NO_XBRL_REFERENCE` gap.
- Correct a metric; show "Original" preserved.
- Approve; show the trail entries.
- Reject another filing; show status.
- Close with: "The system is deliberately honest about what it does not know."

---

## 24. Team explanation: who owns what

This is a suggested division for a project presentation. Adjust names to the actual team.

| Area | Responsibility | Main files |
| --- | --- | --- |
| Backend API and auth | Endpoints, JWT, roles, ownership | `api/auth.py`, `api/audit.py`, `api/deps.py`, `core/security.py` |
| Persistence | Schema, repositories, migrations, trail | `database.py`, `models/*` |
| PDF and extraction | Validation, parsing, confidence, metric patterns | `services/document_parser.py` |
| Validation and orchestration | Rules, approval policy, PDF workflow | `services/audit_service.py` |
| SEC/XBRL | Cache, live fetch, reconciliation | `services/xbrl_service.py` |
| Frontend shell | Routes, layout, auth context, API client | `App.jsx`, `context/AuthContext.jsx`, `services/api.js` |
| Review UI | Metric cards, modal, approve/reject, trail | `pages/AuditReviewPage.jsx`, `components/audit/*` |
| Dashboard and history | Aggregates, status labels, tables | `pages/DashboardPage.jsx`, `pages/HistoryPage.jsx`, `utils/*` |
| Testing | Backend and frontend suites | `backend/tests/*`, `frontend/src/**/*.test.jsx` |
| Documentation | This set of documents | `docs/*`, `README.md` |

A useful narrative for a team presentation:

1. One person explains the problem and the honest scope.
2. One person walks the architecture and data model.
3. One person demonstrates the PDF path and the validation rules.
4. One person demonstrates the review path and the audit trail.
5. One person states the limitations and the test evidence.

---

## 25. Glossary

| Term | Meaning |
| --- | --- |
| **10-K** | Annual report filed with the SEC |
| **10-Q** | Quarterly report filed with the SEC |
| **Append-only** | Only new rows are added; the app exposes no update/delete for the trail |
| **Audit** | In this project, one verification run for one filing |
| **Audit trail** | Chronological record of intake and human decisions |
| **CIK** | Central Index Key, the SEC's identifier for a company |
| **Confidence score** | Heuristic 0–1 score for an extracted metric |
| **EDGAR** | SEC's public filing database |
| **Equity** | Owners' residual interest: assets minus liabilities |
| **FastAPI** | Python web framework used for the backend |
| **Filing** | A formal document submitted to a regulator |
| **HITL** | Human-in-the-loop; a person participates in decisions |
| **JWT** | JSON Web Token; a signed identity token |
| **Metric** | A standard financial quantity such as revenue or net income |
| **OCR** | Optical Character Recognition; not implemented |
| **PBKDF2** | Password-based key derivation function used for hashing |
| **PENDING_REVIEW** | Status for a filing with at least one flag |
| **Reconciliation** | Comparison of extracted values with official XBRL facts |
| **SEC** | U.S. Securities and Exchange Commission |
| **SQLite** | File-based relational database used by the project |
| **Vite** | Frontend build tool and dev server |
| **XBRL** | eXtensible Business Reporting Language, a machine-readable financial format |
| **YoY** | Year over year; current versus prior period |

---

*End of `PROJECT_FULL_DOCUMENTATION.md`.*
