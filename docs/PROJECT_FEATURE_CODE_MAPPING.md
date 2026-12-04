# Project Feature → Code Mapping

**Repository:** `E:\financial-filing-auditor`
**Document date:** 2026-12-02
**Purpose:** For every user-visible feature, name the exact files, functions, endpoints, tables, and tests that implement it. This is the traceability document for a code review or viva.

---

## Table of contents

1. [How to read this document](#1-how-to-read-this-document)
2. [Master feature mapping](#2-master-feature-mapping)
3. [Detailed feature traces](#3-detailed-feature-traces)
4. [API endpoint to handler to service to tables](#4-api-endpoint-to-handler-to-service-to-tables)
5. [File to responsibility to exact symbols](#5-file-to-responsibility-to-exact-symbols)
6. [Database column to writer to reader](#6-database-column-to-writer-to-reader)
7. [Status and log action map](#7-status-and-log-action-map)
8. [Validation rule to code to test](#8-validation-rule-to-code-to-test)
9. [Frontend route to page to API call](#9-frontend-route-to-page-to-api-call)
10. [Test file to behaviour covered](#10-test-file-to-behaviour-covered)
11. [Configuration key to consumer](#11-configuration-key-to-consumer)
12. [Known gaps and their code locations](#12-known-gaps-and-their-code-locations)

---

## 1. How to read this document

- **Feature** means something a user can see or do.
- **Endpoint** means an HTTP method plus path.
- **Symbol** means an exact class, function, constant, or component name.
- Paths are relative to `E:\financial-filing-auditor`.
- If a capability is not implemented, it is listed in §12 rather than given a fake trace.

---

## 2. Master feature mapping

| # | Feature | UI entry point | Backend entry point | Core logic | Primary tables | Tests |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Register | `/register` | `POST /api/auth/register` | `register()`, `_provision_user()`, `hash_password()` | `users` | `test_phase2_authorization.py`, `RegisterPage.test.jsx` |
| 2 | Login | `/login` | `POST /api/auth/login` | `login()`, `verify_password()`, `create_access_token()` | `users` | `test_security.py`, `test_phase2_hardening.py`, `LoginPage.test.jsx` |
| 3 | Session restore | any protected route | `GET /api/auth/me` | `get_me()`, `AuthContext` | `users` | `AuthContext.test.jsx`, `ProtectedRoute.test.jsx` |
| 4 | Logout | Navbar button | none (client only) | `logout()`, `clearSession()` | none | `AuthContext.test.jsx` |
| 5 | Protected routes | all app routes | none | `ProtectedRoute` | none | `ProtectedRoute.test.jsx` |
| 6 | Role hierarchy | Navbar role label | all protected endpoints | `ROLE_HIERARCHY`, `has_min_role()`, `require_role()` | `users` | `test_phase2_authorization.py` |
| 7 | Admin provisioning | API only | `POST /api/auth/users` | `create_user_with_role()`, `_provision_user()` | `users` | `test_phase2_authorization.py` |
| 8 | Ticker intake | `/audit/new` tab 1 | `POST /api/audit/create` | `create_audit()`, `execute_audit()`, `FILING_FIXTURES` | `filing_audits`, `extracted_metrics`, `audit_logs` | `test_audit_api.py`, `test_phase3_integration.py` |
| 9 | PDF upload | `/audit/new` tab 2 | `POST /api/audit/upload-pdf` | `upload_pdf_audit()`, `process_pdf_document_audit()` | `documents`, `filing_audits`, `extracted_metrics`, `audit_logs` | `test_phase4_document_processing.py`, `test_document_parser.py` |
| 10 | PDF validation | upload form | same | `validate_pdf_file()`, `sanitize_filename()` | none on failure | `test_phase4_document_processing.py` |
| 11 | Text extraction | upload form | same | `extract_text_and_tables_from_pdf()`, `extract_document()` | `documents` | `test_document_parser.py` |
| 12 | Metric extraction | `/audit/review?id=` | same | `_extract_metrics_from_pages()`, `METRIC_PATTERNS` | `extracted_metrics` | `test_document_parser.py` |
| 13 | Confidence scoring | metric cards | same | `_candidate_confidence()`, `_candidate_score()` | `extracted_metrics` | `test_document_parser.py`, `MetricCard.test.jsx` |
| 14 | Balance-sheet check | validation banner | same | `_resolve_equity()`, `run_validation_checks()` | `extracted_metrics` | `test_validation_engine.py` |
| 15 | YoY check | validation banner | same | `run_validation_checks()` | `extracted_metrics` | `test_validation_engine.py` |
| 16 | Auto-approval policy | status badge | same | `execute_audit()` | `filing_audits` | `test_stabilization_regressions.py` |
| 17 | XBRL reconciliation | XBRL tab | `GET /api/audit/{id}/xbrl-reconciliation` | `reconcile_metrics_with_xbrl()`, `get_xbrl_facts()` | none (computed) | `test_phase4_xbrl.py`, `test_xbrl_service.py` |
| 18 | Live SEC fetch | XBRL tab | same | `_fetch_live_facts()`, `_parse_sec_facts()` | none | mocked in `test_phase4_xbrl.py` |
| 19 | Human review banner | review page | `GET /api/audit/{id}` | `AuditReviewPage` | `filing_audits` | `AuditReviewPage.test.jsx` |
| 20 | Metric correction | Review modal | `POST /api/audit/{id}/review` | `submit_human_review()`, `update_review()` | `extracted_metrics`, `audit_logs` | `test_phase4_audit_trail.py` |
| 21 | Approve | review page | same | `submit_human_review()`, `update_review()` | `filing_audits`, `audit_logs` | `test_phase4_audit_trail.py` |
| 22 | Reject | review page | same | `submit_human_review()`, `update_review()` | `filing_audits`, `audit_logs` | `test_phase4_audit_trail.py` |
| 23 | Audit trail | trail tab | `GET /api/audit/{id}/logs` | `get_audit_logs()`, `get_logs_for_audit()` | `audit_logs` | `test_phase4_audit_trail.py` |
| 24 | History | `/history` | `GET /api/audit/history` | `get_audit_history()`, `list_history()` | `filing_audits` | `HistoryPage.test.jsx`, `test_phase3_integration.py` |
| 25 | Dashboard stats | `/dashboard` | `GET /api/audit/history` | `summarizeAudits()` | `filing_audits` | `DashboardPage.test.jsx`, `dashboard.test.js` |
| 26 | Status labels | all pages | none | `statusLabel()`, `StatusBadge` | none | `status.test.js` |
| 27 | Sample audit | `/audit/review` without id | `GET /api/audit/sample` | `get_sample_audit()` | `filing_audits` | `test_phase3_integration.py` |
| 28 | Cross-owner review | review queue | `GET /api/audit/history`, `POST /api/audit/{id}/review` | `_is_privileged_reviewer()`, `_require_audit_access()` | `filing_audits` | `test_phase2_authorization.py` |

---

## 3. Detailed feature traces

### 3.1 Registration

**User action:** fills the form at `/register` and submits.

**Frontend chain**

```text
RegisterPage.handleSubmit()
  -> useAuth().register(email, password, fullName)
  -> AuthContext.register()
  -> api.auth.register(email, password, full_name)
  -> request('/auth/register', { method: 'POST', body: ... })
```

**Backend chain**

```text
POST /api/auth/register
  -> api.auth.register(user_in: UserCreate)
  -> _provision_user(email, password, full_name, DEFAULT_ROLE)
       -> UserRepository.get_by_email(email)   # duplicate check
       -> hash_password(password)              # PBKDF2
       -> UserRepository.create(...)
  -> _user_response(user)
```

**Tables:** `users`.

**Notes:** `UserCreate` ignores extra fields (`model_config = ConfigDict(extra="ignore")`), so a client cannot choose a role by adding one to the JSON.

---

### 3.2 Login

**Frontend chain**

```text
LoginPage.handleSubmit()
  -> useAuth().login(email, password)
  -> AuthContext.login()
  -> api.auth.login(email, password)
  -> POST /auth/login
  -> localStorage.setItem('token', data.access_token)
  -> api.auth.me()
  -> setUser(profile)
```

**Backend chain**

```text
POST /api/auth/login
  -> api.auth.login(credentials: UserLogin)
  -> UserRepository.get_by_email(email)
  -> verify_password(plain, hashed)             # hmac.compare_digest
  -> create_access_token({sub, user_id, role}) # HS256, 24h
  -> Token(access_token=..., token_type="bearer")
```

**Failure:** invalid email or password → `401` with `"Invalid email or password."`.

---

### 3.3 Session restore and logout

**Restore**

```text
AuthContext useEffect
  -> savedToken = localStorage.getItem('token')
  -> api.auth.me()
  -> setUser(profile) or clearSession()
```

**Logout**

```text
Navbar.handleLogout()
  -> useAuth().logout()
  -> AuthContext.clearSession()
  -> localStorage.removeItem('token')
  -> navigate('/login')
```

There is no server-side logout endpoint because the JWT is stateless. The token remains valid until expiry if it was copied elsewhere. This is a documented limitation.

---

### 3.4 Protected route

```text
<Route element={<ProtectedRoute><AppLayout><Page/></AppLayout></ProtectedRoute>} />
  -> ProtectedRoute reads { isAuthenticated, loading }
  -> loading: spinner
  -> !isAuthenticated: <Navigate to="/login" state={{ from: location }} replace />
  -> authenticated: children
```

**File:** `frontend/src/components/common/ProtectedRoute.jsx`.

---

### 3.5 Ticker intake

**Frontend**

```text
AuditNewPage.activeTab === 'ticker'
  -> handleSubmit()
  -> api.audit.create(ticker, year, filingType)
  -> POST /audit/create
  -> navigate(`/audit/review?id=${audit.id}`)
```

**Backend**

```text
api.audit.create_audit(audit_in, current_user)
  -> execute_audit(user_id, ticker, year, filing_type)
       -> FILING_FIXTURES[ticker][year] if present
       -> else raise ValueError
       -> attach period if missing
       -> run_validation_checks(raw_metrics)
       -> reconcile_metrics_with_xbrl(validated, ticker, year)
       -> status = PENDING_REVIEW if requires_review else APPROVED
       -> AuditRepository.create_audit(...)
```

**Fixture coverage:** AAPL 2023, MSFT 2023, TSLA 2023 only.

**Important:** this path does not download a document from EDGAR.

---

### 3.6 PDF upload

**Frontend**

```text
AuditNewPage.activeTab === 'upload'
  -> handleFileChange() checks .pdf and 50 MB
  -> handleSubmit()
  -> FormData: file, ticker, year, filing_type
  -> api.audit.uploadPdf(formData)
  -> POST /audit/upload-pdf with isFormData: true
  -> navigate(`/audit/review?id=${audit.id}`)
```

**Backend**

```text
api.audit.upload_pdf_audit(file, ticker, year, filing_type, current_user)
  -> suffix check
  -> await file.read()
  -> process_pdf_document_audit(...)
       -> validate_pdf_file(file_bytes, filename)
       -> sanitize_filename(filename)
       -> safe_ticker = re.sub(r"[^A-Za-z0-9]", "", ticker.upper()) or "FILING"
       -> stored_name = f"{safe_ticker}_{year}_{uuid4[:8]}_{sanitized_name}"
       -> write to UPLOAD_DIR
       -> extract_document(saved_path, fiscal_year=year)
       -> reject if no metrics
       -> DocumentRepository.create_document(...)
       -> execute_audit(..., custom_metrics=extracted_metrics, document_id=doc.id)
       -> on exception: DocumentRepository.delete_document(doc.id), os.remove(saved_path), raise
```

**Failure mapping in the router**

| Exception | HTTP status |
| --- | --- |
| `ValueError` from validation/parsing | 400 with the message |
| Any other exception | 500 with `"Error processing PDF document: ..."` |

---

### 3.7 Metric extraction

**Entry points**

- PDF path: `extract_document()` → `_extract_metrics_from_pages()`.
- Ticker path: no extraction; fixtures are already metric dictionaries.

**Pattern table**

| Metric | Pattern intent |
| --- | --- |
| Total Revenue | total/net sales or revenues, revenue from operations |
| Net Income | net income/loss/earnings, excluding per-share |
| Operating Cash Flow | cash provided/generated/used in operating activities |
| Total Assets | total assets |
| Total Liabilities | total liabilities, excluding "and equity" |
| Shareholders' Equity | total stockholders'/shareholders' equity, total equity |
| Cash and Cash Equivalents | cash and cash equivalents |
| Gross Profit | gross profit/margin |
| Operating Income | operating income/profit/loss, income from operations |
| Diluted EPS | diluted earnings per share, per share diluted |

**Selection**

```text
for each page line:
  for each metric:
    for each pattern (priority order):
      if match:
        raw, value = _select_value_token(line, match.end())
        scale = _detect_scale(line, document_scale)
        final = _apply_scale(metric, value, scale, DEFAULT_SCALE)
        reject implausible magnitudes
        confidence = _candidate_confidence(line, full_text)
        score = _candidate_score(pattern_index, line, raw, page, line_no)
        keep candidate
keep best candidate per metric
```

**Implausibility guards**

- EPS above 10,000 is rejected.
- Non-EPS absolute value below 1,000 is rejected.
- Bare years are ignored.

---

### 3.8 Validation rules

**Function:** `run_validation_checks(metrics)` in `backend/app/services/audit_service.py`.

| Rule | Condition | Code | Result |
| --- | --- | --- | --- |
| Confidence | `score < CONFIDENCE_THRESHOLD` (0.85) | lines 80–84 | `status = FLAGGED`, note, `requires_human_review = True` |
| YoY | `prior is not None` and `abs((curr-prior)/prior)*100 > 30` | lines 86–97 | `status = FLAGGED`, note, review |
| YoY zero prior | `prior == 0` | lines 90–91 | note only; no division |
| Balance sheet | metric name is `Total Liabilities`, assets and equity available, `abs(assets-(liab+equity))/assets > 0.05` | lines 99–112 | `status = FLAGGED`, note, review |
| Missing equity | assets available, equity `None` | lines 113–116 | note "not verified"; no flag |
| Average | mean of all scores | line 122 | `avg_confidence` |

**Equity resolution order** (`_resolve_equity`):

1. `metric_map["Shareholders' Equity"]["value"]`;
2. `liabilities_metric["equity"]`;
3. any metric with an `equity` key.

Never a global constant.

---

### 3.9 Approval policy

**Function:** `execute_audit()`.

```python
status = AuditStatus.PENDING_REVIEW.value if requires_review else AuditStatus.APPROVED.value
```

**Consequences**

- Any flagged metric → `PENDING_REVIEW`.
- No flagged metric → `APPROVED`.
- The intake log is `AUDIT_PAUSED_FOR_REVIEW` or `AUDIT_AUTO_APPROVED`.

This is the same for ticker and PDF paths. The apparent channel difference comes from the input data (fixtures vs extracted PDF), not from the rule.

---

### 3.10 XBRL reconciliation

**Function:** `reconcile_metrics_with_xbrl(extracted_metrics, ticker, year)`.

```text
facts, source, reason = get_xbrl_facts(ticker, year)
for metric in extracted_metrics:
    xbrl_value = facts.get(metric.name)
    if xbrl_value is None:
        item = NO_XBRL_REFERENCE
    else:
        difference = abs(extracted - xbrl)
        if xbrl == 0:
            item = NOT_COMPARABLE
        else:
            pct = round(difference / abs(xbrl) * 100, 2)
            status, score = band(pct)
            item = ...
overall = round(sum(scores)/count, 1) if count else None
return {ticker, year, overall_accuracy_percentage, total_metrics_compared, matched_metrics_count, items, itemized_reconciliation, data_available, source, unavailable_reason}
```

**Source priority**

```text
cache present and SEC_XBRL_REFRESH != "1"  -> SEC_EDGAR_CACHED
else resolve_cik -> _fetch_live_facts       -> SEC_EDGAR_LIVE or reason
if cache present after failed live          -> SEC_EDGAR_CACHED
else                                        -> UNAVAILABLE
```

---

### 3.11 Human review

**Frontend chain**

```text
AuditReviewPage.handleEditClick(metric)
  -> ReviewModal
  -> handleSave() marks status MANUALLY_EDITED
  -> handleApprove() or handleReject()
  -> buildApprovePayload(metrics, comments) or buildRejectPayload(comments)
  -> api.audit.submitReview(audit.id, payload)
  -> POST /audit/{id}/review
```

**Payload rules** (`utils/review.js`)

- `MANUALLY_EDITED` metric → `decision: "EDIT"`, `corrected_value`, `reviewer_notes`.
- Other metric → `decision: "APPROVE"`, `reviewer_notes`.
- Overall → `APPROVE`.
- Reject → `overall_decision: "REJECT"`, empty `metric_updates`.

**Backend chain**

```text
api.audit.submit_human_review(audit_id, payload, current_user)
  -> _get_audit_or_404
  -> ownership check
  -> status_map[APPROVE] = APPROVED
     status_map[EDIT]    = COMPLETED
     status_map[REJECT]  = REJECTED
  -> AuditRepository.update_review(...)
       -> UPDATE filing_audits SET status, requires_human_review=0, reviewed_at, reviewer_id
       -> for each update:
            corrected value: UPDATE extracted_metrics
                             SET value, status=MANUALLY_EDITED, validation_notes,
                                 original_value=COALESCE(original_value, old)
                             append METRIC_CORRECTED
            APPROVE:         UPDATE status=APPROVED
                             append METRIC_APPROVED
            REJECT:          append METRIC_REJECTED
       -> append AUDIT_<STATUS>
       -> commit
  -> return updated AuditResponse
```

**Note:** a rejected metric's value is not changed; only a log row is written.

---

### 3.12 Audit trail, history, dashboard

**Trail**

```text
GET /api/audit/{id}/logs
  -> get_audit_logs()
  -> _get_audit_or_404()
  -> _require_audit_access()
  -> AuditLogRepository.get_logs_for_audit(id)
  -> List[AuditLogResponse]
```

**History**

```text
GET /api/audit/history
  -> get_audit_history()
  -> user_filter = None if privileged else current_user.id
  -> AuditRepository.list_history(limit=50, user_id=user_filter)
```

**Dashboard**

```text
DashboardPage.loadData()
  -> api.audit.history()
  -> summarizeAudits(history)
       totalAudits = history.length
       pendingCount = status === 'PENDING_REVIEW'
       approvedCount = status === 'APPROVED' or 'COMPLETED'
       avgXbrl = mean of finite numeric xbrl_accuracy, else null
```

---

## 4. API endpoint to handler to service to tables

| Method | Path | Handler | Service / repository | Tables touched |
| --- | --- | --- | --- | --- |
| GET | `/` | `main.root` | none | none |
| GET | `/health` | `main.health_check` | none | none |
| POST | `/api/auth/register` | `auth.register` | `_provision_user`, `UserRepository.create` | `users` |
| POST | `/api/auth/users` | `auth.create_user_with_role` | `require_role("admin")`, `_provision_user` | `users` |
| POST | `/api/auth/login` | `auth.login` | `verify_password`, `create_access_token` | `users` |
| GET | `/api/auth/me` | `auth.get_me` | `get_current_user` | `users` |
| POST | `/api/audit/create` | `audit.create_audit` | `execute_audit` | `filing_audits`, `extracted_metrics`, `audit_logs` |
| POST | `/api/audit/upload-pdf` | `audit.upload_pdf_audit` | `process_pdf_document_audit` | `documents`, `filing_audits`, `extracted_metrics`, `audit_logs` |
| GET | `/api/audit/sample` | `audit.get_sample_audit` | `list_history` or `execute_audit` | `filing_audits`, `extracted_metrics`, `audit_logs` |
| GET | `/api/audit/history` | `audit.get_audit_history` | `list_history` | `filing_audits`, `extracted_metrics`, `audit_logs` |
| GET | `/api/audit/{id}` | `audit.get_audit` | `get_audit` | `filing_audits`, `extracted_metrics`, `audit_logs`, `documents` |
| GET | `/api/audit/{id}/logs` | `audit.get_audit_logs` | `get_logs_for_audit` | `audit_logs` |
| GET | `/api/audit/{id}/xbrl-reconciliation` | `audit.get_xbrl_reconciliation` | `reconcile_metrics_with_xbrl` | none (computed) |
| POST | `/api/audit/{id}/review` | `audit.submit_human_review` | `update_review` | `filing_audits`, `extracted_metrics`, `audit_logs` |

---

## 5. File to responsibility to exact symbols

### 5.1 Backend

| File | Responsibility | Exact symbols |
| --- | --- | --- |
| `backend/app/__init__.py` | Package marker | none |
| `backend/app/main.py` | App creation, CORS, routers | `app`, `root`, `health_check` |
| `backend/app/api/auth.py` | Auth endpoints | `router`, `DEFAULT_ROLE`, `_provision_user`, `_user_response`, `register`, `create_user_with_role`, `login`, `get_me` |
| `backend/app/api/audit.py` | Audit endpoints | `router`, `PRIVILEGED_REVIEW_ROLE`, `_is_privileged_reviewer`, `_get_audit_or_404`, `_require_audit_access`, `create_audit`, `upload_pdf_audit`, `get_sample_audit`, `get_audit_history`, `get_audit`, `get_audit_logs`, `get_xbrl_reconciliation`, `submit_human_review` |
| `backend/app/api/deps.py` | JWT user and roles | `oauth2_scheme`, `get_current_user`, `ROLE_HIERARCHY`, `has_min_role`, `require_role`, `role_checker` |
| `backend/app/core/config.py` | Environment and paths | `BASE_DIR`, `BACKEND_DIR`, `DEFAULT_SECRET_KEY`, `_load_env_file`, `_resolve_storage_path`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `APP_ENV`, `IS_PRODUCTION`, `SECRET_KEY`, `DATABASE_FILE`, `UPLOAD_DIR`, `MAX_UPLOAD_SIZE_MB`, `MAX_FILE_SIZE_BYTES`, `ALLOWED_ORIGINS` |
| `backend/app/core/security.py` | Hashing and JWT | `hash_password`, `verify_password`, `_base64url_encode`, `_base64url_decode`, `create_access_token`, `decode_access_token` |
| `backend/app/models/user.py` | User entity | `User`, `User.to_dict` |
| `backend/app/models/audit.py` | Audit entities | `ExtractedMetricModel`, `AuditLogModel`, `DocumentModel`, `FilingAudit`, each with `to_dict` |
| `backend/app/schemas/user.py` | Auth contracts | `UserBase`, `UserCreate`, `AdminUserCreate`, `UserLogin`, `UserResponse`, `Token`, `TokenData` |
| `backend/app/schemas/audit.py` | Audit contracts | `AuditStatus`, `MetricStatus`, `ExtractedMetric`, `AuditCreate`, `HumanReviewDecision`, `MetricReviewItem`, `HumanReviewPayload`, `AuditLogResponse`, `DocumentResponse`, `XBRLReconciliationItem`, `XBRLReconciliationResponse`, `AuditResponse` |
| `backend/app/database.py` | Persistence | `get_db_connection`, `init_db`, `UserRepository`, `DocumentRepository`, `AuditLogRepository`, `AuditRepository` and their methods |
| `backend/app/services/audit_service.py` | Validation and orchestration | `CONFIDENCE_THRESHOLD`, `_resolve_equity`, `run_validation_checks`, `execute_audit`, `process_pdf_document_audit` |
| `backend/app/services/document_parser.py` | PDF parsing | `MAX_UPLOAD_SIZE_MB`, `MAX_FILE_SIZE_BYTES`, `DEFAULT_SCALE`, `NUMBER_TOKEN_RE`, `SCALE_PATTERNS`, `PERIOD_PATTERNS`, `CURRENCY_SYMBOLS`, `METRIC_PATTERNS`, `sanitize_filename`, `validate_pdf_file`, `extract_text_and_tables_from_pdf`, `_parse_financial_number`, `_is_bare_year`, `_iter_number_tokens`, `_token_score`, `_select_value_token`, `_detect_currency`, `_detect_scale`, `_detect_period`, `_apply_scale`, `_candidate_confidence`, `_candidate_score`, `_extract_metrics_from_pages`, `extract_document`, `extract_metrics_from_document` |
| `backend/app/services/mock_data.py` | Curated fixtures | `FILING_FIXTURES` |
| `backend/app/services/xbrl_service.py` | SEC facts and reconciliation | `SEC_TIMEOUT_SECONDS`, `SEC_USER_AGENT`, `SEC_HEADERS`, `CIK_MAPPING`, `XBRL_GROUND_TRUTH_CACHE`, `CONCEPT_MAP`, `SUPPORTED_ANNUAL_FORMS`, `resolve_cik`, `_unit_for_metric`, `_annual_fact_for_concept`, `_parse_sec_facts`, `_fetch_live_facts`, `get_xbrl_facts`, `fetch_xbrl_company_facts`, `reconcile_metrics_with_xbrl` |
| `backend/seed_data.py` | Demo data | `_existing_filings`, `seed` |

### 5.2 Frontend

| File | Responsibility | Exact symbols |
| --- | --- | --- |
| `frontend/src/main.jsx` | React root | none (default render) |
| `frontend/src/App.jsx` | Routes and layout | `AppLayout`, `App` |
| `frontend/src/services/api.js` | HTTP client | `AUTH_UNAUTHORIZED_EVENT`, `API_BASE_URL`, `buildErrorMessage`, `handleUnauthorized`, `request`, `api` |
| `frontend/src/context/AuthContext.jsx` | Session state | `AuthProvider`, `useAuth`; internal `clearSession`, `login`, `register`, `logout` |
| `frontend/src/components/common/Navbar.jsx` | Top bar | `Navbar`, `handleLogout` |
| `frontend/src/components/common/Sidebar.jsx` | Navigation | `LINKS`, `desktopLinkClass`, `mobileLinkClass`, `Sidebar` |
| `frontend/src/components/common/ProtectedRoute.jsx` | Auth gate | `ProtectedRoute` |
| `frontend/src/components/common/StatusBadge.jsx` | Status badge | `STATUS_STYLES`, `DEFAULT_STYLE`, `StatusIcon`, `StatusBadge` |
| `frontend/src/components/audit/MetricCard.jsx` | Metric display | `MetricCard`, internal `formatValue`, `getConfidenceBadge` |
| `frontend/src/components/audit/ReviewModal.jsx` | Correction modal | `ReviewModal`, `handleSave` |
| `frontend/src/pages/LoginPage.jsx` | Login | `LoginPage`, `handleSubmit`, `fillDemoCredentials` |
| `frontend/src/pages/RegisterPage.jsx` | Registration | `RegisterPage`, `handleSubmit` |
| `frontend/src/pages/DashboardPage.jsx` | Dashboard | `DashboardPage`, `loadData`, `stats` |
| `frontend/src/pages/AuditNewPage.jsx` | Intake | `AuditNewPage`, `quickPicks`, `handleFileChange`, `handleSubmit` |
| `frontend/src/pages/AuditReviewPage.jsx` | Review console | `AuditReviewPage`, `formatXbrlValue`, `formatVariance`, `formatAccuracy`, `handleEditClick`, `handleSaveMetric`, `handleApprove`, `handleReject` |
| `frontend/src/pages/HistoryPage.jsx` | History table | `HistoryPage`, `loadHistory`, `getStatusBadge` |
| `frontend/src/utils/review.js` | Review payloads | `buildApprovePayload`, `buildRejectPayload` |
| `frontend/src/utils/dashboard.js` | Dashboard stats | `summarizeAudits` |
| `frontend/src/utils/status.js` | Status labels | `STATUS_LABELS`, `humanizeStatus`, `statusLabel` |

---

## 6. Database column to writer to reader

| Column | Written by | Read by |
| --- | --- | --- |
| `users.email` | `UserRepository.create` | `get_by_email`, `get_by_id` |
| `users.hashed_password` | `UserRepository.create` | `verify_password` |
| `users.role` | `UserRepository.create` | `get_current_user`, `has_min_role` |
| `documents.filename` | `DocumentRepository.create_document` | `get_audit` (document metadata) |
| `documents.file_path` | `DocumentRepository.create_document` | not exposed in responses |
| `documents.page_count` | `DocumentRepository.create_document` | `get_audit` |
| `documents.text_preview` | `DocumentRepository.create_document` | `get_audit` |
| `filing_audits.user_id` | `create_audit` | `_require_audit_access`, `list_history` |
| `filing_audits.ticker` | `create_audit` | `get_audit`, `list_history`, XBRL |
| `filing_audits.status` | `create_audit`, `update_review` | `AuditResponse`, dashboard, history |
| `filing_audits.requires_human_review` | `create_audit`, `update_review` | `AuditResponse` |
| `filing_audits.confidence_overall` | `create_audit` | `AuditResponse`, dashboard |
| `filing_audits.xbrl_accuracy` | `create_audit` | `AuditResponse`, dashboard |
| `filing_audits.document_id` | `create_audit` | `get_audit` (metadata join) |
| `filing_audits.reviewed_at` | `update_review` | `AuditResponse` |
| `filing_audits.reviewer_id` | `update_review` | `AuditResponse` |
| `extracted_metrics.value` | `create_audit`, `update_review` | `get_audit`, XBRL |
| `extracted_metrics.original_value` | `create_audit`, `update_review` | `get_audit`, `MetricCard` |
| `extracted_metrics.status` | `create_audit`, `update_review` | `get_audit`, `MetricCard` |
| `extracted_metrics.validation_notes` | `create_audit`, `update_review` | `get_audit`, `MetricCard` |
| `audit_logs.*` | `append_log` | `get_logs_for_audit` |

---

## 7. Status and log action map

### 7.1 Audit status transitions

| From | Event | To | Where |
| --- | --- | --- | --- |
| none | create, no flags | `APPROVED` | `execute_audit` |
| none | create, flags | `PENDING_REVIEW` | `execute_audit` |
| `PENDING_REVIEW` | human APPROVE | `APPROVED` | `submit_human_review` |
| `PENDING_REVIEW` | human EDIT | `COMPLETED` | `submit_human_review` |
| `PENDING_REVIEW` | human REJECT | `REJECTED` | `submit_human_review` |

### 7.2 Metric status transitions

| From | Event | To |
| --- | --- | --- |
| `AUTO_VERIFIED` | rule flag | `FLAGGED` |
| `FLAGGED` | corrected value | `MANUALLY_EDITED` |
| `FLAGGED` | human approve without correction | `APPROVED` |
| `FLAGGED` | human reject | unchanged (`FLAGGED`); log only |

### 7.3 Log actions

| Action | Meaning | Written by |
| --- | --- | --- |
| `AUDIT_PAUSED_FOR_REVIEW` | Intake produced at least one flag | `create_audit` |
| `AUDIT_AUTO_APPROVED` | Intake produced no flags | `create_audit` |
| `METRIC_CORRECTED` | Reviewer changed a value | `update_review` |
| `METRIC_APPROVED` | Reviewer accepted a metric | `update_review` |
| `METRIC_REJECTED` | Reviewer rejected a metric | `update_review` |
| `AUDIT_APPROVED` | Overall approve | `update_review` |
| `AUDIT_COMPLETED` | Overall edit/complete | `update_review` |
| `AUDIT_REJECTED` | Overall reject | `update_review` |

### 7.4 Display labels

`frontend/src/utils/status.js`:

| Raw status | Label |
| --- | --- |
| `APPROVED` | Approved |
| `COMPLETED` | Completed |
| `PENDING_REVIEW` | Pending Review |
| `FLAGGED` | Flagged |
| `REJECTED` | Rejected |
| unknown | humanised |
| missing | Unknown |

---

## 8. Validation rule to code to test

| Rule | Code | Exact location | Test |
| --- | --- | --- | --- |
| Confidence < 0.85 | `if score < CONFIDENCE_THRESHOLD` | `services/audit_service.py` lines 80–84 | `test_validation_engine.py`, `test_stabilization_regressions.py` |
| YoY > 30% | `pct_change = abs((curr - prior) / prior) * 100` | lines 92–97 | `test_validation_engine.py` |
| YoY prior zero | `if prior == 0` | lines 90–91 | validation edge-case tests |
| Balance sheet > 5% | `diff_pct = abs(total_assets - calc_assets) / total_assets` | lines 104–112 | `test_validation_engine.py`, `test_stabilization_regressions.py` |
| Missing equity | `notes.append("... equity data is unavailable.")` | lines 113–116 | `test_stabilization_regressions.py` |
| Any flag → review | `requires_human_review = True` | throughout | `test_validation_engine.py` |
| No flag → approved | `status = ... if requires_review else APPROVED` | `execute_audit` line 176 | `test_stabilization_regressions.py` |

---

## 9. Frontend route to page to API call

| Route | Page component | API calls |
| --- | --- | --- |
| `/login` | `LoginPage` | `api.auth.login`, `api.auth.me` (via context) |
| `/register` | `RegisterPage` | `api.auth.register`, `api.auth.login` |
| `/dashboard` | `DashboardPage` | `api.audit.history` |
| `/audit/new` | `AuditNewPage` | `api.audit.create` or `api.audit.uploadPdf` |
| `/audit/review` | `AuditReviewPage` | `api.audit.get`, `api.audit.getSample`, `api.audit.getXbrlReconciliation`, `api.audit.submitReview` |
| `/history` | `HistoryPage` | `api.audit.history` |
| `/` | redirect | none |
| `*` | redirect | none |

---

## 10. Test file to behaviour covered

### 10.1 Backend

| Test file | Behaviour |
| --- | --- |
| `test_audit_api.py` | Audit creation and basic API responses |
| `test_document_parser.py` | Number parsing, filename sanitization, PDF extraction |
| `test_phase2_authorization.py` | Registration roles, ownership, cross-owner 403, privileged access |
| `test_phase2_hardening.py` | Token rejection, deleted users, role edge cases |
| `test_phase3_integration.py` | Dashboard/history contracts, sample audit |
| `test_phase4_audit_trail.py` | Correction preserves original, log append, approve/reject |
| `test_phase4_document_processing.py` | Upload, metadata, invalid/scanned/no-metric files |
| `test_phase4_xbrl.py` | Cached facts, variance, unavailable data |
| `test_phase5_regression.py` | Phase 5 WIP regressions |
| `test_security.py` | Hash/verify, JWT create/decode |
| `test_stabilization_regressions.py` | B1–B8 regressions |
| `test_validation_engine.py` | Confidence/YoY/balance-sheet rules |
| `test_xbrl_service.py` | SEC service helpers |

### 10.2 Frontend

| Test file | Behaviour |
| --- | --- |
| `services/api.test.js` | Request headers, errors, 401 event, JSON parsing |
| `context/AuthContext.test.jsx` | Login, restore, logout |
| `components/common/ProtectedRoute.test.jsx` | Redirect and authenticated rendering |
| `components/audit/MetricCard.test.jsx` | Formatting, confidence badge, correction display |
| `pages/LoginPage.test.jsx` | Submit and demo fill |
| `pages/RegisterPage.test.jsx` | Register and duplicate-email error |
| `pages/DashboardPage.test.jsx` | Stats, NULL accuracy exclusion, recent audits |
| `pages/HistoryPage.test.jsx` | Status labels and table |
| `pages/AuditReviewPage.test.jsx` | Loading, metrics, approve/reject, XBRL |
| `utils/dashboard.test.js` | Summaries and null handling |
| `utils/review.test.js` | Approve/reject payloads |
| `utils/status.test.js` | Canonical labels and unknown values |

---

## 11. Configuration key to consumer

| Key | Default | Read by | Effect |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | `config.py` | Enables production guard |
| `SECRET_KEY` | dev fallback | `security.py` | JWT signing |
| `ALGORITHM` | `HS256` | `security.py` | JWT header |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | `config.py` (declared) / `security.py` uses 24h default | Token lifetime |
| `DATABASE_PATH` | `backend/auditor.db` | `config.py` | SQLite file |
| `UPLOAD_DIR` | `backend/uploads` | `config.py`, `audit_service.py` | PDF storage |
| `MAX_UPLOAD_SIZE_MB` | `50` | `config.py`, `document_parser.py` | Upload limit |
| `ALLOWED_ORIGINS` | local ports | `main.py` | CORS |
| `SEC_XBRL_REFRESH` | `0` | `xbrl_service.py` | Force live SEC |
| `SEC_TIMEOUT_SECONDS` | `5` | `xbrl_service.py` | Live request timeout |
| `SEC_USER_AGENT` | descriptive default | `xbrl_service.py` | SEC etiquette |
| `VITE_API_BASE_URL` | `/api` | `services/api.js` | API base |
| `VITE_PROXY_TARGET` | `http://localhost:8000` | `vite.config.js` | Dev proxy target |

**Note:** `ACCESS_TOKEN_EXPIRE_MINUTES` is defined in `config.py`, but `create_access_token()` uses a hard-coded 24-hour default when no `expires_delta` is passed. The constant is not currently wired into the token call. Do not claim it is configurable end to end without fixing that.

---

## 12. Known gaps and their code locations

| Gap | Where it would be fixed | Current evidence |
| --- | --- | --- |
| Ticker path is not live EDGAR | `services/mock_data.py`, `services/audit_service.py` | `FILING_FIXTURES` only |
| No OCR | `services/document_parser.py` | Explicit rejection message |
| Live SEC unverified | `services/xbrl_service.py` | Cache path tested |
| No pagination | `database.py` `list_history`, `api/audit.py` | Limit 50 |
| No token revocation | `core/security.py`, `api/auth.py` | Stateless JWT |
| No rate limiting | deployment layer | none |
| No email validation | `schemas/user.py` | plain `str` |
| No password policy | `schemas/user.py`, `api/auth.py` | any non-empty string |
| `ACCESS_TOKEN_EXPIRE_MINUTES` not wired | `core/security.py` | hard-coded 24h default |
| Unused dependencies | `requirements.txt` | SQLAlchemy, python-jose, passlib, email-validator, requests |
| Docker/Nginx unverified | `Dockerfile`, `docker-compose.yml`, `nginx.conf` | not built/run |
| No concurrency control | `database.py` `update_review` | last write wins |
| Audit log not tamper-evident | `database.py` | no hash chain |
| `documents.audit_id` unused | `database.py` schema | 0 populated rows |

---

*End of `PROJECT_FEATURE_CODE_MAPPING.md`.*
