# Project Architecture — Human-in-the-Loop Financial Filing Auditor

**Repository:** `E:\financial-filing-auditor`
**Document date:** 2026-12-02
**Companion documents:** `PROJECT_FULL_DOCUMENTATION.md`, `PROJECT_FEATURE_CODE_MAPPING.md`, `PROJECT_VIVA_QUESTIONS.md`

---

## Table of contents

1. [Purpose and reading guide](#1-purpose-and-reading-guide)
2. [Architecture at a glance](#2-architecture-at-a-glance)
3. [System context (Diagram 1)](#3-system-context-diagram-1)
4. [Frontend and backend interaction (Diagram 2)](#4-frontend-and-backend-interaction-diagram-2)
5. [Layered view](#5-layered-view)
6. [Module dependency map](#6-module-dependency-map)
7. [Request lifecycle](#7-request-lifecycle)
8. [Data model and ER diagram (Diagram 9)](#8-data-model-and-er-diagram-diagram-9)
9. [End-to-end workflow (Diagram 10)](#9-end-to-end-workflow-diagram-10)
10. [Deployment topology: development vs Docker WIP](#10-deployment-topology-development-vs-docker-wip)
11. [Trust boundaries and threat model](#11-trust-boundaries-and-threat-model)
12. [Design decisions and trade-offs](#12-design-decisions-and-trade-offs)
13. [Failure modes and recovery](#13-failure-modes-and-recovery)
14. [Scalability and performance](#14-scalability-and-performance)
15. [What the architecture deliberately avoids](#15-what-the-architecture-deliberately-avoids)
16. [Architecture verification checklist](#16-architecture-verification-checklist)

---

## 1. Purpose and reading guide

This document explains **how the pieces fit together**. It is aimed at:

- a new developer who needs to change the code safely;
- a reviewer who needs to judge whether the design is honest and coherent;
- a viva examiner who wants to probe architecture decisions.

The detailed feature walkthrough is in `PROJECT_FULL_DOCUMENTATION.md`. The file/function mapping is in `PROJECT_FEATURE_CODE_MAPPING.md`. This document focuses on boundaries, data flow, and trade-offs.

**Diagram set.** This document contains diagrams 1, 2, 9, and 10. `PROJECT_FULL_DOCUMENTATION.md` contains diagrams 3–8 (registration/login, PDF upload, ticker audit, validation, XBRL, review/approval). Together they form the ten required diagrams.

---

## 2. Architecture at a glance

The system is a three-tier web application:

```text
Browser (React SPA)
        │  JSON / multipart over HTTP
        ▼
FastAPI application (Python)
        │  parameterized SQL
        ▼
SQLite database file  +  uploaded PDF files
        │
        └── optional outbound HTTPS to data.sec.gov
```

There is no separate microservice, no message queue, no cache server, and no background worker. A request performs its work synchronously and returns.

**Key architectural facts**

| Fact | Detail |
| --- | --- |
| Frontend | React 18 SPA built with Vite 5 |
| Backend | FastAPI on Uvicorn |
| Persistence | SQLite via Python's `sqlite3` module |
| Auth | PBKDF2 password hashing + manually implemented HS256 JWT |
| File storage | Local filesystem under `UPLOAD_DIR` |
| External dependency | SEC EDGAR Company Facts API (optional, cached) |
| Deployment (verified) | Local dev: Vite on 5173, Uvicorn on 8000 |
| Deployment (WIP) | Docker Compose + Nginx, unverified |

---

## 3. System context (Diagram 1)

```mermaid
flowchart LR
    User["Auditor in a browser"] --> SPA["React single-page application"]
    SPA -->|"JSON and multipart over HTTP"| API["FastAPI application"]

    subgraph Server["FastAPI process"]
        API --> AUTH["Auth router"]
        API --> AUDIT["Audit router"]
        AUDIT --> PARSER["PDF parser"]
        AUDIT --> VALIDATOR["Validation engine"]
        AUDIT --> XBRL["XBRL reconciliation"]
        AUTH --> DB
        AUDIT --> DB
        PARSER --> FILES[("Uploaded PDFs")]
    end

    DB[("SQLite database")] --> API
    XBRL --> SEC["SEC EDGAR Company Facts API"]
    XBRL --> CACHE[("Curated XBRL cache in code")]

    classDef external fill:#fff4e6,stroke:#d97706,color:#7c2d12;
    classDef storage fill:#eef2ff,stroke:#4f46e5,color:#312e81;
    class SEC external;
    class DB,FILES,CACHE storage;
```

**What this diagram says**

- The browser never talks to SQLite or the SEC directly. All access is mediated by FastAPI.
- The upload directory is separate from the database. The database stores the path, not the PDF bytes.
- The XBRL service has two sources: an in-code curated cache and the live SEC API.
- The "external" actor is the human auditor; the "external system" is the SEC.

---

## 4. Frontend and backend interaction (Diagram 2)

```mermaid
flowchart TD
    subgraph FE["Frontend (browser)"]
        ROUTER["React Router"]
        PAGES["Pages: Login, Register, Dashboard, AuditNew, AuditReview, History"]
        CTX["AuthContext"]
        CLIENT["services/api.js"]
    end

    subgraph BE["Backend (FastAPI)"]
        MAIN["main.py: app, CORS, routers"]
        AUTHR["/api/auth/*"]
        AUDITR["/api/audit/*"]
        DEPS["deps.py: JWT and roles"]
        SERVICE["services: parser, validation, XBRL"]
        REPO["database.py repositories"]
    end

    ROUTER --> PAGES
    PAGES --> CTX
    PAGES --> CLIENT
    CTX --> CLIENT
    CLIENT -->|"Authorization: Bearer token"| AUTHR
    CLIENT -->|"Authorization: Bearer token"| AUDITR
    MAIN --> AUTHR
    MAIN --> AUDITR
    AUTHR --> DEPS
    AUDITR --> DEPS
    AUDITR --> SERVICE
    SERVICE --> REPO
    REPO --> SQLITE[("SQLite")]
```

**Contract boundary**

The frontend and backend share only HTTP and JSON. There is no server-side rendering and no shared type package. The contract is defined by Pydantic models in `backend/app/schemas/` and consumed by plain JavaScript objects in `frontend/src/services/api.js`.

**Consequences**

- A schema change can break the frontend silently at runtime. The Vitest tests mock the API, so they do not catch a real contract drift; the historical 39-check API workflow does.
- Error shapes are normalized by `buildErrorMessage()` in `api.js`, so Pydantic validation arrays render as readable text.
- A 401 triggers a global event (`financial-auditor:unauthorized`) instead of a hard redirect inside the API client. The `AuthContext` owns the session state.

---

## 5. Layered view

```text
┌──────────────────────────────────────────────────────────────┐
│ Presentation                                                 │
│ React pages, components, Tailwind styling, React Router      │
├──────────────────────────────────────────────────────────────┤
│ Client state and transport                                   │
│ AuthContext, services/api.js, localStorage token             │
├──────────────────────────────────────────────────────────────┤
│ HTTP boundary                                                │
│ FastAPI routers, Pydantic schemas, CORS                      │
├──────────────────────────────────────────────────────────────┤
│ Application services                                         │
│ execute_audit, run_validation_checks, extract_document,      │
│ reconcile_metrics_with_xbrl                                  │
├──────────────────────────────────────────────────────────────┤
│ Domain models                                                │
│ User, FilingAudit, ExtractedMetricModel, AuditLogModel,      │
│ DocumentModel                                                │
├──────────────────────────────────────────────────────────────┤
│ Persistence                                                  │
│ UserRepository, DocumentRepository, AuditLogRepository,      │
│ AuditRepository, SQLite connection and schema                │
├──────────────────────────────────────────────────────────────┤
│ Infrastructure                                               │
│ Filesystem uploads, SEC HTTPS, environment configuration     │
└──────────────────────────────────────────────────────────────┘
```

**Layering discipline observed in the code**

- Routers do not execute SQL directly; they call repositories or services.
- Services do not build HTTP responses; they return domain objects or dictionaries.
- The repository layer does not import FastAPI.
- The parser does not import the database.
- This is a clean separation for a project of this size, with one exception: `database.py` calls `init_db()` at import time, which couples module import to schema creation. That is convenient for a prototype but makes tests depend on import order (`conftest.py` sets environment variables before importing the app).

---

## 6. Module dependency map

```text
main.py
 ├── core.config (ALLOWED_ORIGINS)
 ├── api.auth
 │    ├── api.deps
 │    │    ├── core.security
 │    │    └── database.UserRepository
 │    ├── core.security
 │    ├── database.UserRepository
 │    └── schemas.user
 └── api.audit
      ├── api.deps
      ├── database (AuditRepository, AuditLogRepository)
      ├── models.audit
      ├── schemas.audit
      ├── services.audit_service
      │    ├── database (AuditRepository, DocumentRepository)
      │    ├── core.config (UPLOAD_DIR)
      │    ├── services.mock_data
      │    ├── services.document_parser
      │    └── services.xbrl_service
      └── services.xbrl_service
```

**Cycle check.** There is no import cycle among these modules. `database.py` imports models and schemas, not services. `audit_service.py` imports database, not routers. This makes the service layer testable without HTTP.

---

## 7. Request lifecycle

### 7.1 Authenticated JSON request

Example: `POST /api/audit/create`.

```text
1. Uvicorn receives the HTTP request.
2. CORS middleware evaluates the Origin (if present).
3. FastAPI routes to api.audit.create_audit.
4. Dependency get_current_user:
   a. OAuth2PasswordBearer extracts the Bearer token.
   b. decode_access_token verifies HMAC and expiry.
   c. UserRepository.get_by_email loads the user.
   d. Missing/invalid token or missing user -> 401.
5. Pydantic validates AuditCreate (ticker length, year range).
6. create_audit calls execute_audit.
7. execute_audit selects fixture/custom metrics, validates, reconciles, persists.
8. AuditResponse serializes the result.
9. JSON response returns with 201.
```

### 7.2 Multipart PDF request

Example: `POST /api/audit/upload-pdf`.

```text
1. FastAPI parses multipart with python-multipart.
2. get_current_user runs as above.
3. upload_pdf_audit checks the filename suffix.
4. await file.read() loads the bytes into memory.
5. process_pdf_document_audit:
   a. validate_pdf_file: non-empty, size, magic bytes.
   b. sanitize_filename and UUID-prefixed storage name.
   c. write bytes to UPLOAD_DIR.
   d. extract_document: pdfplumber -> pypdf fallback -> reject if no text.
   e. reject if no metrics.
   f. DocumentRepository.create_document.
   g. execute_audit with custom metrics.
   h. on exception: delete document row and file, then re-raise.
6. ValueError -> 400; other exception -> 500.
```

**Memory note.** The entire PDF is read into memory (`file_bytes`) before processing. The 50 MB limit bounds this, but concurrent uploads multiply memory use.

### 7.3 Read request with ownership check

Example: `GET /api/audit/{id}`.

```text
1. get_current_user resolves the caller.
2. _get_audit_or_404 loads the audit or returns 404.
3. _require_audit_access:
   - owner -> allowed;
   - senior_auditor/admin -> allowed;
   - otherwise -> 403.
4. AuditResponse serializes metrics, logs, and document metadata.
```

The ownership check is repeated on every read and review endpoint. There is no middleware that silently grants access.

---

## 8. Data model and ER diagram (Diagram 9)

```mermaid
erDiagram
    USERS ||--o{ FILING_AUDITS : owns
    USERS ||--o{ AUDIT_LOGS : reviews
    FILING_AUDITS ||--o{ EXTRACTED_METRICS : contains
    FILING_AUDITS ||--o{ AUDIT_LOGS : records
    FILING_AUDITS }o--|| DOCUMENTS : references

    USERS {
        int id PK
        string email UK
        string hashed_password
        string full_name
        string role
        timestamp created_at
    }

    DOCUMENTS {
        int id PK
        int audit_id
        string filename
        string file_path
        int file_size
        string mime_type
        int page_count
        text text_preview
        timestamp uploaded_at
    }

    FILING_AUDITS {
        int id PK
        int user_id FK
        string ticker
        int year
        string filing_type
        string status
        boolean requires_human_review
        float confidence_overall
        float xbrl_accuracy
        int document_id FK
        timestamp created_at
        timestamp reviewed_at
        int reviewer_id
    }

    EXTRACTED_METRICS {
        int id PK
        int audit_id FK
        string name
        float value
        float original_value
        string unit
        string period
        float confidence_score
        text source_snippet
        string status
        text validation_notes
    }

    AUDIT_LOGS {
        int id PK
        int audit_id FK
        string action
        string metric_name
        float previous_value
        float new_value
        string previous_status
        string new_status
        int reviewer_id
        string reviewer_email
        text comments
        timestamp created_at
    }
```

### 8.1 Cardinality in words

- One user owns zero or many filing audits.
- One filing audit contains zero or many extracted metrics (in practice, one to ten).
- One filing audit produces zero or many audit-log rows (at least one on creation).
- One filing audit references zero or one document.
- One user may appear as the reviewer on many audit-log rows.

### 8.2 The document link is one-directional

`documents.audit_id` exists but is **not populated** (observed: 0 rows have a non-NULL value). The real link is `filing_audits.document_id → documents.id`. Any new query should use the real link.

### 8.3 Why SQLite was acceptable

- Zero setup: the file is created automatically.
- Deterministic tests: `conftest.py` points at a temp file.
- Easy backup: copy one file.
- Adequate for a single-user academic demo.

**Why it is not production-grade here**

- Single writer; concurrent writes serialize.
- No network access for multiple app instances.
- No row-level security.
- Plaintext at rest.
- No built-in migration framework.

The stabilization work added a 30-second lock timeout and `check_same_thread=False` to reduce concurrency pain, but that is mitigation, not a scaling strategy.

---

## 9. End-to-end workflow (Diagram 10)

```mermaid
flowchart TD
    A["Visitor"] --> B["Register or Login"]
    B --> C["JWT stored in localStorage"]
    C --> D["Dashboard"]
    D --> E{"Intake choice"}
    E -- Ticker --> F["Curated fixture"]
    E -- PDF --> G["Upload, validate, extract"]
    F --> H["Validation engine"]
    G --> H
    H --> I["XBRL reconciliation"]
    I --> J{"Any metric flagged?"}
    J -- Yes --> K["PENDING_REVIEW"]
    J -- No --> L["APPROVED"]
    K --> M["Human review"]
    M --> N{"Decision"}
    N -- Approve --> O["APPROVED"]
    N -- Edit --> P["COMPLETED"]
    N -- Reject --> Q["REJECTED"]
    L --> R["Append-only audit trail"]
    O --> R
    P --> R
    Q --> R
    R --> S["History and dashboard"]
```

### 9.1 Why there are two approval-looking branches

- The intake engine writes `APPROVED` when no flag exists.
- A human can also approve a `PENDING_REVIEW` filing.
- The API maps a human overall `EDIT` decision to `COMPLETED`, which is a distinct stored status even though the frontend currently sends `APPROVE` for edited metrics.

This is intentionally visible in the data model: `APPROVED` and `COMPLETED` both mean "not pending", but they record how the terminal state was reached. The frontend displays them as "Approved" and "Completed".

### 9.2 What is not in the diagram

- No background retry if the SEC call fails. The audit is still created with `xbrl_accuracy = null`.
- No notification/email when a filing enters review.
- No scheduled re-reconciliation.

---

## 10. Deployment topology: development vs Docker WIP

### 10.1 Verified development topology

```text
┌─────────────────────┐        ┌─────────────────────────────┐
│ Browser             │        │ Windows host                │
│ localhost:5173      │───────▶│ Vite dev server (proxy /api)│
└─────────────────────┘        │        │                    │
                               │        ▼                    │
                               │ Uvicorn localhost:8000      │
                               │        │                    │
                               │        ├── backend/auditor.db│
                               │        └── backend/uploads/  │
                               └─────────────────────────────┘
```

Verified facts:

- Vite proxies `/api` to `http://localhost:8000` (`vite.config.js`).
- The backend must run from `backend/` so that `app.*` imports resolve.
- Default paths are `backend/auditor.db` and `backend/uploads`, resolved against the repository root by `config.py`.
- CORS defaults allow `localhost:5173`, `127.0.0.1:5173`, `localhost:3000`, and `127.0.0.1:3000`.

### 10.2 Unverified Docker topology (Phase 5 WIP)

The working tree contains:

- `backend/Dockerfile` — `python:3.11-slim`, installs requirements, copies `app/`, runs Uvicorn on 8000.
- `frontend/Dockerfile` — Node 18 build stage, Nginx runtime stage.
- `frontend/nginx.conf` — serves the SPA with `try_files`, proxies `/api/` to `http://backend:8000/api/`.
- `docker-compose.yml` — backend and frontend services, named volumes for data and uploads.

**Do not present this as working.** It was not built or run during stabilization or documentation. Known concerns visible in the files:

1. The compose file sets a literal placeholder `SECRET_KEY` and does not set `APP_ENV=production`, so the production secret guard would not trigger.
2. `DATABASE_PATH=/app/data/auditor.db` and `UPLOAD_DIR=/app/uploads` are absolute, which is correct for the container but must be backed by the named volumes (they are).
3. The backend image copies only `app/`, not `seed_data.py` or tests. That is fine for runtime, but the seeder is unavailable inside the container.
4. The frontend image runs `npm install` rather than `npm ci`, so builds are not lockfile-reproducible.
5. No healthchecks, no restart policy for the frontend, no TLS, no non-root user.

These are observations, not confirmed failures.

### 10.3 Production recommendation (not implemented)

If this were to be deployed:

- use PostgreSQL instead of SQLite;
- set a strong `SECRET_KEY` and `APP_ENV=production`;
- terminate TLS at a reverse proxy;
- add rate limiting and account lockout;
- store tokens in HttpOnly cookies or add refresh rotation;
- move PDF parsing to a background worker with a queue;
- add structured logging, metrics, and error tracking;
- pin dependencies and run a vulnerability scan;
- run the full API and browser suites against the deployed stack.

---

## 11. Trust boundaries and threat model

### 11.1 Boundaries

```text
Untrusted: browser input, uploaded bytes, ticker/year, review payloads
    │
    ▼
Boundary 1: HTTP validation (Pydantic, file checks, auth dependency)
    │
    ▼
Trusted-ish: application code and SQLite
    │
    ▼
Boundary 2: outbound SEC HTTPS (external, untrusted response)
```

### 11.2 Threats considered

| Threat | Current mitigation | Residual risk |
| --- | --- | --- |
| SQL injection | Parameterized queries | Low if new code follows the pattern |
| Path traversal in uploads | `sanitize_filename`, sanitized ticker, UUID prefix | Low |
| Malicious PDF | Size/magic checks; parser errors handled | Medium: parser runs in-process |
| Stolen JWT | Short-ish 24h expiry | Medium: no revocation |
| XSS stealing token | React escapes by default | Medium: token in localStorage |
| Privilege escalation | Role hierarchy and server-side checks | Low for the implemented roles |
| Cross-owner data leak | `_require_audit_access` on every read/review | Low |
| Brute force | None | High for public deployment |
| Fake XBRL data | Cache is curated; live data parsed from SEC; unavailable is explicit | Low |
| Tampered audit trail | App has no update/delete endpoint | Medium: filesystem access |
| Oversized upload DoS | 50 MB limit | Medium: in-memory read |
| SEC API outage | Timeout and explicit `UNAVAILABLE` | Low: audit still completes |

### 11.3 What the system does not try to defend against

- A malicious administrator with database access.
- A compromised host.
- A malicious SEC response that is structurally valid but factually wrong.
- Denial of service at the network layer.
- Supply-chain attacks in dependencies.

Stating this is part of an honest security posture review.

---

## 12. Design decisions and trade-offs

### 12.1 Monolith instead of microservices

**Decision:** one FastAPI process containing auth, audit, parsing, validation, and XBRL.

**Why:** the domain is small, the team is small, and a monolith is easier to run, test, and explain. A microservice split would add network failure modes, deployment complexity, and observability requirements without a demonstrated scaling need.

**Trade-off:** the parser and SEC call run in the request path. A slow PDF or a slow SEC response increases latency for that request.

### 12.2 SQLite instead of PostgreSQL

**Decision:** a single SQLite file.

**Why:** zero setup, deterministic tests, easy backup, adequate for a demo.

**Trade-off:** single writer, no network access, no row-level security. The migration path to PostgreSQL would require replacing `sqlite3` calls with a DB-API/SQLAlchemy layer and adjusting `?` placeholders.

### 12.3 Manual JWT instead of python-jose

**Decision:** implement HS256 signing/verification with `hmac` and `hashlib`.

**Why:** removes an external dependency and makes the mechanics explicit for a learning project.

**Trade-off:** the implementation must be correct. It is simple and always verifies HS256, but it does not support key rotation, `kid`, `aud`, or `iss` validation. A production system should use a maintained library.

### 12.4 Curated XBRL cache instead of live-only

**Decision:** ship official figures in code, use live SEC as a fallback/refresh.

**Why:** tests and demos must work offline and deterministically. Live SEC calls can time out, rate-limit, or change shape.

**Trade-off:** coverage is limited to seven tickers/years. A user may see "unavailable" for a valid company. The cache must be updated manually.

### 12.5 Regex extraction instead of an ML model

**Decision:** deterministic patterns and scoring.

**Why:** explainable, testable, no training data, no model drift, no false claims of AI capability.

**Trade-off:** brittle on unusual layouts. The project mitigates this by omitting missing metrics rather than guessing.

### 12.6 Flag-driven HITL instead of mandatory review

**Decision:** auto-approve clean filings; pause only flagged ones.

**Why:** avoids burdening reviewers with clean documents and makes the human step meaningful.

**Trade-off:** a clean-looking but wrong filing can be auto-approved. The confidence heuristic is not a guarantee. The README documents this policy explicitly.

### 12.7 Append-only trail at the application layer

**Decision:** expose no update/delete endpoint for logs.

**Why:** simple, auditable, and adequate for the project's threat model.

**Trade-off:** not tamper-evident. A hash chain or signed log would be stronger.

---

## 13. Failure modes and recovery

| Failure | Behaviour | Recovery |
| --- | --- | --- |
| Bad credentials | 401, no token | User retries |
| Expired token | 401, frontend clears session | User signs in again |
| Database locked | SQLite waits up to 30 s, then raises | Retry the request |
| Corrupt PDF | `ValueError` → 400, file removed | User uploads a valid PDF |
| Scanned PDF | Explicit 400, OCR not implemented | User uploads a text-based PDF |
| No metrics found | 400, document row not created | User checks the filing format |
| SEC timeout | Audit still created, `xbrl_accuracy = null`, reason recorded | Re-run reconciliation later |
| SEC 429/403/404 | Explicit reason, no fake data | Fix User-Agent or try later |
| Unknown ticker | `UNAVAILABLE`, null accuracy | Upload the PDF instead |
| Duplicate email | 400 | User signs in or uses another email |
| Cross-owner access | 403 | Use the owner account or a privileged role |
| Frontend API down | `request()` throws "Unable to reach the server" | Start the backend |

**Important:** a failed upload does not leave an orphaned audit. `process_pdf_document_audit()` creates the document row only after parsing succeeds, and deletes the file/row if a later step fails.

---

## 14. Scalability and performance

### 14.1 Current characteristics

- Synchronous request handling for audit creation.
- Entire PDF read into memory.
- PDF parsing is CPU-bound and can take seconds on large documents.
- XBRL live call has a 5-second timeout.
- SQLite serializes writes.
- History query is capped at 50, no pagination.
- No caching of rendered pages or API responses.

### 14.2 Likely bottlenecks

1. Large PDF parsing (pdfplumber is thorough but not fast).
2. SEC network latency when the cache misses.
3. SQLite write contention under concurrent reviews.
4. In-memory upload buffering.

### 14.3 Sensible next steps (not implemented)

- Move PDF parsing to a background job with a queue and a `PROCESSING` status.
- Store the PDF in object storage and keep only metadata in the database.
- Replace SQLite with PostgreSQL.
- Add pagination and indexes on `filing_audits(user_id, created_at)`.
- Cache SEC facts with a TTL and a persistent table.
- Add structured logs and request IDs.

Do not claim these are done.

---

## 15. What the architecture deliberately avoids

- **No hidden AI service.** There is no external LLM call. The "agentic" label describes the automated multi-step workflow, not an autonomous LLM agent.
- **No fabricated fallbacks.** Missing metrics are omitted; missing XBRL is `null`; missing equity is reported as unverified.
- **No client-side business rules.** The approval decision is made on the server. The frontend only builds a review payload.
- **No silent auto-correction.** A human correction is explicit and logged.
- **No claim that Docker is ready.** Phase 5 artifacts are labelled WIP.

---

## 16. Architecture verification checklist

Use this checklist when reviewing a change:

- [ ] Does the change keep routers free of direct SQL?
- [ ] Does every new read/review endpoint call `_require_audit_access`?
- [ ] Does every new sensitive mutation write an audit log?
- [ ] Are SQL values parameterized?
- [ ] Are new settings loaded through `config.py` rather than `os.getenv` scattered in code?
- [ ] Does a failed upload still clean up its file and document row?
- [ ] Does a missing XBRL fact stay `None` rather than becoming `0` or `95.0`?
- [ ] Does the frontend avoid inventing metrics or accuracy values?
- [ ] Are status labels still centralized in `utils/status.js`?
- [ ] Do the backend and frontend suites still pass?
- [ ] Is the README still accurate about the start command and approval policy?

---

*End of `PROJECT_ARCHITECTURE.md`.*
