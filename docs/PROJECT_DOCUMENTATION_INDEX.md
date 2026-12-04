# Project Documentation Index

**Project:** Human-in-the-Loop Financial Filing Auditor
**Repository:** `E:\financial-filing-auditor`
**Document set version:** 1.0
**Date:** 2026-12-02

---

## 1. What this index is for

This file is the map of the documentation set. Use it to:

- decide which document to read first;
- find where a topic is explained;
- locate every diagram, path, and symbol referenced by the documentation;
- see what was verified and what was not;
- confirm that no source code was changed.

---

## 2. The documentation set

| File | Length / role | Read it when you need… |
| --- | --- | --- |
| `README.md` | Short operational guide | To run the application quickly |
| `docs/PROJECT_FULL_DOCUMENTATION.md` | Main reference | The complete explanation of problem, features, code, database, security, testing, and explanations for presentations |
| `docs/PROJECT_ARCHITECTURE.md` | Architecture reference | Component boundaries, data flow, deployment view, ER diagram, trade-offs |
| `docs/PROJECT_VIVA_QUESTIONS.md` | 75 Q&A | To prepare for a viva or review |
| `docs/PROJECT_FEATURE_CODE_MAPPING.md` | Traceability tables | To find the exact file/function/endpoint/test for a feature |
| `docs/PROJECT_DOCUMENTATION_INDEX.md` | This file | To navigate the set |
| `PROJECT_DOCUMENTATION_COMPLETION_REPORT.md` | Completion report | What was produced, how it was checked, and the exact Git state |
| `PRE_PHASE5_STABILIZATION_REPORT.md` | Historical | The B1–B8 stabilization work and its verified results |
| `PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md` | Historical | The original prototype test campaign and findings |

---

## 3. Recommended reading order

### 3.1 For a first-time reader (about 90 minutes)

1. `README.md` — get the app running.
2. `PROJECT_FULL_DOCUMENTATION.md` §1–§9 — problem, basics, workflow, stack.
3. `PROJECT_ARCHITECTURE.md` §2–§9 — diagrams and data flow.
4. `PROJECT_FULL_DOCUMENTATION.md` §10–§13 — backend, frontend, database, features.
5. `PROJECT_FULL_DOCUMENTATION.md` §16–§20 — rules, security, testing, honesty matrix.
6. `PROJECT_VIVA_QUESTIONS.md` — self-check.

### 3.2 For a code reviewer (about 45 minutes)

1. `PROJECT_FEATURE_CODE_MAPPING.md` §2 — master table.
2. `PROJECT_ARCHITECTURE.md` §5–§7 — layering and request lifecycle.
3. `PROJECT_FEATURE_CODE_MAPPING.md` §3 — detailed traces.
4. `PROJECT_FEATURE_CODE_MAPPING.md` §12 — known gaps.

### 3.3 For a viva candidate (about 60 minutes)

1. `PROJECT_VIVA_QUESTIONS.md` — all sections.
2. `PROJECT_FULL_DOCUMENTATION.md` §22–§24 — 5-minute, 15-minute, and team explanations.
3. `PROJECT_ARCHITECTURE.md` — be ready to draw the system and ER diagrams.
4. Re-read the "numbers to remember" table at the end of the viva document.

### 3.4 For a project guide or examiner (about 30 minutes)

1. `PROJECT_DOCUMENTATION_COMPLETION_REPORT.md` — what was done and verified.
2. `PROJECT_FULL_DOCUMENTATION.md` §19 — implementation honesty matrix.
3. `PROJECT_FULL_DOCUMENTATION.md` §18 — fresh vs historical test results.
4. `PROJECT_ARCHITECTURE.md` §12 — design trade-offs.

---

## 4. Topic finder

| Topic | Document | Section |
| --- | --- | --- |
| What a filing is | Full documentation | §3.1 |
| What XBRL is | Full documentation | §3.3 |
| What SEC EDGAR is | Full documentation | §3.4 |
| What HITL means | Full documentation | §3.5 |
| Problem statement | Full documentation | §4 |
| Objectives and non-goals | Full documentation | §5 |
| Roles | Full documentation | §6 |
| End-to-end workflow | Full documentation | §7 |
| Technology versions | Full documentation | §8 |
| Why Python | Full documentation | §8.2 |
| Repository map | Full documentation | §9 |
| Backend file walkthrough | Full documentation | §10 |
| Frontend file walkthrough | Full documentation | §11 |
| Database schema | Full documentation | §12 |
| Audit lifecycle | Full documentation | §12.3 |
| Eleven features | Full documentation | §13 |
| Mermaid diagrams 3–8 | Full documentation | §14 |
| API reference | Full documentation | §15 |
| Formulas | Full documentation | §16 |
| Security reality | Full documentation | §17 |
| Testing | Full documentation | §18 |
| Honesty matrix | Full documentation | §19 |
| Limitations | Full documentation | §20 |
| How to run | Full documentation | §21 |
| 5-minute explanation | Full documentation | §22 |
| 15-minute explanation | Full documentation | §23 |
| Team division | Full documentation | §24 |
| Glossary | Full documentation | §25 |
| System diagram | Architecture | §3 |
| Frontend/backend diagram | Architecture | §4 |
| Layered view | Architecture | §5 |
| Request lifecycle | Architecture | §7 |
| ER diagram | Architecture | §8 |
| End-to-end diagram | Architecture | §9 |
| Deployment topology | Architecture | §10 |
| Threat model | Architecture | §11 |
| Design trade-offs | Architecture | §12 |
| Failure modes | Architecture | §13 |
| Scalability | Architecture | §14 |
| Viva questions | Viva | all |
| Feature → code mapping | Mapping | §2 |
| API → handler mapping | Mapping | §4 |
| File → symbol inventory | Mapping | §5 |
| Status transitions | Mapping | §7 |
| Test coverage map | Mapping | §10 |
| Configuration keys | Mapping | §11 |
| Known gaps | Mapping | §12 |

---

## 5. Diagram index

The ten required Mermaid diagrams are distributed across two documents.

| # | Diagram | Document | Section | Type |
| --- | --- | --- | --- | --- |
| 1 | System context | `PROJECT_ARCHITECTURE.md` | §3 | `flowchart LR` |
| 2 | Frontend and backend interaction | `PROJECT_ARCHITECTURE.md` | §4 | `flowchart TD` |
| 3 | Registration and login | `PROJECT_FULL_DOCUMENTATION.md` | §14.1 | `sequenceDiagram` |
| 4 | PDF upload and extraction | `PROJECT_FULL_DOCUMENTATION.md` | §14.2 | `flowchart TD` |
| 5 | Ticker audit | `PROJECT_FULL_DOCUMENTATION.md` | §14.3 | `flowchart TD` |
| 6 | Validation engine | `PROJECT_FULL_DOCUMENTATION.md` | §14.4 | `flowchart TD` |
| 7 | XBRL reconciliation | `PROJECT_FULL_DOCUMENTATION.md` | §14.5 | `flowchart TD` |
| 8 | Review and approval | `PROJECT_FULL_DOCUMENTATION.md` | §14.6 | `sequenceDiagram` |
| 9 | Database ER | `PROJECT_ARCHITECTURE.md` | §8 | `erDiagram` |
| 10 | End-to-end workflow | `PROJECT_ARCHITECTURE.md` | §9 | `flowchart TD` |

**Rendering note.** The diagrams are valid Mermaid source. They render in GitHub, VS Code with a Mermaid extension, and the generated PDF. If a renderer does not support Mermaid, the source remains readable as text.

---

## 6. Path index

### 6.1 Backend paths

| Path | Role |
| --- | --- |
| `backend/app/main.py` | FastAPI app and health endpoints |
| `backend/app/api/auth.py` | Auth endpoints |
| `backend/app/api/audit.py` | Audit endpoints |
| `backend/app/api/deps.py` | JWT and role dependencies |
| `backend/app/core/config.py` | Environment and path configuration |
| `backend/app/core/security.py` | PBKDF2 and JWT |
| `backend/app/models/user.py` | User entity |
| `backend/app/models/audit.py` | Audit entities |
| `backend/app/schemas/user.py` | Auth schemas |
| `backend/app/schemas/audit.py` | Audit schemas |
| `backend/app/database.py` | SQLite schema and repositories |
| `backend/app/services/audit_service.py` | Validation and orchestration |
| `backend/app/services/document_parser.py` | PDF parsing |
| `backend/app/services/mock_data.py` | Ticker fixtures |
| `backend/app/services/xbrl_service.py` | SEC XBRL |
| `backend/seed_data.py` | Demo seeder |
| `backend/requirements.txt` | Python dependencies |
| `backend/auditor.db` | Runtime database (gitignored) |
| `backend/uploads/` | Runtime PDFs (gitignored) |
| `backend/tests/` | Pytest suite |
| `backend/Dockerfile` | Phase 5 WIP (unverified) |

### 6.2 Frontend paths

| Path | Role |
| --- | --- |
| `frontend/src/main.jsx` | React root |
| `frontend/src/App.jsx` | Routes and layout |
| `frontend/src/index.css` | Tailwind entry |
| `frontend/src/services/api.js` | API client |
| `frontend/src/context/AuthContext.jsx` | Session state |
| `frontend/src/components/common/Navbar.jsx` | Top bar |
| `frontend/src/components/common/Sidebar.jsx` | Navigation |
| `frontend/src/components/common/ProtectedRoute.jsx` | Auth gate |
| `frontend/src/components/common/StatusBadge.jsx` | Status badge |
| `frontend/src/components/audit/MetricCard.jsx` | Metric display |
| `frontend/src/components/audit/ReviewModal.jsx` | Correction modal |
| `frontend/src/pages/LoginPage.jsx` | Login |
| `frontend/src/pages/RegisterPage.jsx` | Registration |
| `frontend/src/pages/DashboardPage.jsx` | Dashboard |
| `frontend/src/pages/AuditNewPage.jsx` | Intake |
| `frontend/src/pages/AuditReviewPage.jsx` | Review console |
| `frontend/src/pages/HistoryPage.jsx` | History |
| `frontend/src/utils/review.js` | Review payloads |
| `frontend/src/utils/dashboard.js` | Dashboard stats |
| `frontend/src/utils/status.js` | Status labels |
| `frontend/vite.config.js` | Vite config and proxy |
| `frontend/tailwind.config.js` | Tailwind theme |
| `frontend/package.json` | Frontend dependencies |
| `frontend/Dockerfile` | Phase 5 WIP (unverified) |
| `frontend/nginx.conf` | Phase 5 WIP (unverified) |

### 6.3 Repository root

| Path | Role |
| --- | --- |
| `README.md` | Quickstart and approval policy |
| `.env.example` | Configuration template |
| `.gitignore` | Ignore rules |
| `pytest.ini` | Pytest import path and options |
| `docker-compose.yml` | Phase 5 WIP (unverified) |
| `docs/` | This documentation set |
| `PRE_PHASE5_STABILIZATION_REPORT.md` | Historical stabilization report |
| `PRE_DEPLOYMENT_PROTOTYPE_TEST_REPORT.md` | Historical prototype report |
| `PHASE2_*`, `PHASE3_*`, `PHASE4_*` | Historical phase reports |

---

## 7. Symbol index

This is a quick lookup for the most important exact names. See `PROJECT_FEATURE_CODE_MAPPING.md` §5 for the full inventory.

### 7.1 Backend symbols

| Symbol | File |
| --- | --- |
| `app`, `root`, `health_check` | `main.py` |
| `_load_env_file`, `_resolve_storage_path`, `DATABASE_FILE`, `UPLOAD_DIR` | `core/config.py` |
| `hash_password`, `verify_password`, `create_access_token`, `decode_access_token` | `core/security.py` |
| `get_current_user`, `has_min_role`, `require_role` | `api/deps.py` |
| `register`, `login`, `get_me`, `create_user_with_role` | `api/auth.py` |
| `create_audit`, `upload_pdf_audit`, `get_audit`, `get_audit_logs`, `get_xbrl_reconciliation`, `submit_human_review` | `api/audit.py` |
| `get_db_connection`, `init_db` | `database.py` |
| `UserRepository`, `DocumentRepository`, `AuditLogRepository`, `AuditRepository` | `database.py` |
| `run_validation_checks`, `execute_audit`, `process_pdf_document_audit` | `services/audit_service.py` |
| `validate_pdf_file`, `sanitize_filename`, `extract_document`, `_extract_metrics_from_pages` | `services/document_parser.py` |
| `FILING_FIXTURES` | `services/mock_data.py` |
| `get_xbrl_facts`, `reconcile_metrics_with_xbrl`, `_fetch_live_facts` | `services/xbrl_service.py` |
| `AuditStatus`, `MetricStatus`, `HumanReviewPayload`, `AuditResponse` | `schemas/audit.py` |
| `UserCreate`, `AdminUserCreate`, `UserResponse`, `Token` | `schemas/user.py` |

### 7.2 Frontend symbols

| Symbol | File |
| --- | --- |
| `App`, `AppLayout` | `App.jsx` |
| `AuthProvider`, `useAuth` | `context/AuthContext.jsx` |
| `request`, `api`, `AUTH_UNAUTHORIZED_EVENT` | `services/api.js` |
| `Navbar`, `Sidebar`, `ProtectedRoute`, `StatusBadge` | `components/common/*` |
| `MetricCard`, `ReviewModal` | `components/audit/*` |
| `LoginPage`, `RegisterPage`, `DashboardPage`, `AuditNewPage`, `AuditReviewPage`, `HistoryPage` | `pages/*` |
| `buildApprovePayload`, `buildRejectPayload` | `utils/review.js` |
| `summarizeAudits` | `utils/dashboard.js` |
| `STATUS_LABELS`, `statusLabel` | `utils/status.js` |

---

## 8. Verification summary

### 8.1 Fresh checks performed for this documentation

| Check | Result | Date |
| --- | --- | --- |
| Backend pytest | 102 passed, 137 warnings, 11.78 s | 2026-12-02 |
| Frontend Vitest | 12 files, 53 tests passed, 14.60 s | 2026-12-02 |
| Production build | success, 1490 modules, 3.56 s | 2026-12-02 |
| Database integrity | `PRAGMA integrity_check = ok` | 2026-12-02 |
| Source code unchanged by documentation | confirmed by `git status` comparison | 2026-12-02 |

### 8.2 Historical checks (not re-run)

| Check | Result | Source |
| --- | --- | --- |
| Live API workflow | 39/39 PASS | `PRE_PHASE5_STABILIZATION_REPORT.md` |
| Browser workflow | 17/17 + 4/4 PASS | `PRE_PHASE5_STABILIZATION_REPORT.md` |
| Documented startup | verified on port 8011 | `PRE_PHASE5_STABILIZATION_REPORT.md` |
| Postgres/Neon deployment | not applicable to this project | — |
| Docker/Nginx | unverified WIP | `PRE_PHASE5_STABILIZATION_REPORT.md` |

### 8.3 Honesty rules used in the set

1. A capability is "implemented" only if the code path exists and is exercised by a test or a verified manual run.
2. A capability is "unverified" if the code exists but the path was not exercised.
3. A number is quoted only if it came from a command output or a report.
4. "Illustrative" JSON is labelled.
5. No credential, hash, or secret is reproduced.

---

## 9. PDF edition

All five documentation files plus the completion report are combined into a single PDF:

```text
docs/PROJECT_DOCUMENTATION.pdf
```

The PDF is generated from the Markdown sources with rendered Mermaid diagrams. If the PDF and a Markdown file disagree, the Markdown file is the source of truth.

---

## 10. Maintenance notes

If the code changes:

1. Update `PROJECT_FULL_DOCUMENTATION.md` §10–§13 and §16.
2. Update `PROJECT_FEATURE_CODE_MAPPING.md` §2–§5.
3. Update `PROJECT_ARCHITECTURE.md` if a boundary or table changes.
4. Re-run the backend and frontend suites and update §18.
5. Regenerate the PDF.
6. Update this index if a new document or diagram is added.

Do not leave a stale claim in place. A wrong claim is worse than a missing one.

---

*End of `PROJECT_DOCUMENTATION_INDEX.md`.*
