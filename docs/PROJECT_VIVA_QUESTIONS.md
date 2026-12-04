# Project Viva Questions and Answers

**Project:** Human-in-the-Loop Financial Filing Auditor
**Purpose:** Prepare for a viva, review, or demo. Answers are short enough to say aloud and precise enough to defend.
**Rule:** If an answer says "not implemented" or "unverified", do not upgrade it during the viva. Honesty scores better than invented claims.

---

## How to use this document

- **Q1–Q12** cover the problem, scope, and basics.
- **Q13–Q24** cover architecture and technology choices.
- **Q25–Q38** cover features and business rules.
- **Q39–Q48** cover database and data integrity.
- **Q49–Q58** cover security.
- **Q59–Q70** cover testing, limitations, and project management.
- **Q71–Q75** are curveball questions.

Each answer includes a file path when that helps you point to evidence.

---

## A. Problem, scope, and basics

### Q1. What does this project do?

It is a web application that verifies the numbers in company financial filings. A user chooses a ticker or uploads a 10-K/10-Q PDF. The backend extracts up to ten standard financial metrics, scores its confidence, applies three validation rules, compares the values with official SEC XBRL facts, and either auto-approves the filing or sends it to a human reviewer. Every step is logged.

### Q2. What problem does it solve?

Reading and re-keying financial statements is slow and error-prone. The three risks are transcription errors, internal consistency errors, and decisions that cannot be reconstructed later. The project automates the repetitive extraction and cross-checking while keeping a human in control of uncertain results.

### Q3. Is this a full financial audit?

No. It is a filing data verification assistant. A statutory audit involves professional judgment, materiality, sampling, and legal responsibilities that this project does not implement. Calling it an "audit assistant" is accurate; calling it a replacement for an auditor is not.

### Q4. What is a 10-K and a 10-Q?

A 10-K is a company's annual report filed with the SEC. A 10-Q is a quarterly report, usually unaudited and shorter. The project stores `filing_type` as `10-K` or `10-Q` and defaults to `10-K`.

### Q5. What is XBRL?

XBRL is eXtensible Business Reporting Language. It is a machine-readable format for financial facts: each fact has a concept, value, unit, period, and form type. The project uses official XBRL facts as ground truth to compare against its own extracted values.

### Q6. What is SEC EDGAR?

EDGAR is the SEC's public filing database. The project can call the Company Facts API at `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`. It also ships a curated cache so tests and demos work offline.

### Q7. What is human-in-the-loop here?

A human can inspect the source snippet, correct a value, and approve or reject a filing that the system flagged. The human is not required for clean filings; the checkpoint is flag-driven.

### Q8. Why is the human checkpoint not mandatory?

Because the product rule is: auto-approve only when no metric is flagged. This avoids wasting reviewer time on clean filings. It is documented in `README.md` and in the `execute_audit()` docstring in `backend/app/services/audit_service.py`. The trade-off is that a clean-looking but wrong filing can be auto-approved.

### Q9. What is a confidence score in this project?

A heuristic number between 0 and 1 that estimates how trustworthy an extraction looks. It is produced by `_candidate_confidence()` in `backend/app/services/document_parser.py`. It is **not** a calibrated machine-learning probability.

### Q10. What are the three validation rules?

1. Confidence below **0.85** → flag.
2. Absolute year-over-year change above **30%** → flag.
3. Balance-sheet identity `Assets = Liabilities + Equity` differs by more than **5%** of assets → flag.

Any flag sets `requires_human_review = True`.

### Q11. What happens if no metric is flagged?

The audit is stored as `APPROVED` and keeps its audit trail. No human step is required.

### Q12. What happens if a metric is flagged?

The audit is stored as `PENDING_REVIEW`. The reviewer can inspect the evidence, correct values, and approve or reject. The decision is logged.

---

## B. Architecture and technology

### Q13. What is the overall architecture?

A three-tier application: React SPA → FastAPI backend → SQLite database and local PDF storage. The backend optionally calls the SEC EDGAR API. There is no message queue, no microservice, and no background worker.

### Q14. Why did you choose FastAPI?

It gives typed request/response models, automatic OpenAPI documentation, and dependency injection for authentication with very little code. Pydantic validates inputs, which reduces boilerplate. For a prototype of this size, it is a good fit.

### Q15. Why Python rather than Java, C++, or Node.js?

Python has convenient PDF libraries (`pdfplumber`, `pypdf`), a productive edit-run loop, and FastAPI's typed API layer. Java would add Spring/PDFBox configuration; C++ would slow delivery without a CPU-bound need; Node would be a reasonable alternative, but the PDF and data-cleaning tooling was more convenient in Python. This is a trade-off, not a claim that Python is universally better.

### Q16. Why SQLite?

Zero setup, one-file backup, deterministic tests, and enough capacity for a single-user academic demo. The trade-off is a single writer, no network access for multiple instances, plaintext storage, and no row-level security.

### Q17. Why not PostgreSQL?

PostgreSQL would be the right choice for production, but it adds a service to install and configure. The project is designed to run on a student laptop with no external database. The migration path would require replacing direct `sqlite3` calls and `?` placeholders.

### Q18. Why is there no ORM?

`database.py` uses Python's built-in `sqlite3` with parameterized SQL. This keeps the queries explicit and avoids an ORM learning curve. The cost is more manual mapping code. SQLAlchemy is declared in `requirements.txt` but is **not imported**; that is an honest cleanup item.

### Q19. Why is the JWT implementation manual?

`core/security.py` uses `hmac` and `hashlib` to create and verify HS256 tokens. This removes an external dependency and makes the mechanics visible for a learning project. The trade-off is no key rotation, `kid`, `aud`, or `iss` support; production should use a maintained library.

### Q20. How does the frontend talk to the backend?

Through `frontend/src/services/api.js`. It uses `fetch`, injects the Bearer token from `localStorage`, and exposes methods such as `api.audit.create()` and `api.audit.uploadPdf()`. In development, Vite proxies `/api` to `http://localhost:8000`.

### Q21. How is the frontend structured?

React Router handles routes. `App.jsx` defines public and protected routes. `AuthContext` owns session state. Pages under `src/pages/` compose components under `src/components/`. Utility functions under `src/utils/` hold review payloads, dashboard statistics, and status labels.

### Q22. What is the role of `ProtectedRoute`?

It checks `isAuthenticated` from `AuthContext`. While the session is loading, it shows a spinner. If the user is not authenticated, it redirects to `/login` and preserves the original location in router state.

### Q23. How does the frontend handle an expired token?

Any API response with status 401 dispatches the `financial-auditor:unauthorized` event. `AuthContext` listens for it, clears the token, and resets the user. The next protected render redirects to login.

### Q24. Why is there a Vite proxy?

So the browser can call `/api` on the same origin (`localhost:5173`) during development. Vite forwards those requests to the backend on port 8000. This avoids CORS complexity in development and matches the production Nginx proxy shape.

---

## B2. Data flow and design

### Q25. Walk me through the PDF upload path.

Client checks `.pdf` and 50 MB → `POST /api/audit/upload-pdf` → JWT check → server checks extension, size, and `%PDF-` magic bytes → file saved with a sanitized UUID name → `pdfplumber` extracts text/tables → `pypdf` fallback if no text → reject if still empty → reject if no metrics → create document row → `execute_audit()` validates, reconciles, persists → return `201` with the audit.

### Q26. What happens to the file if parsing fails?

`process_pdf_document_audit()` creates the document row only after parsing succeeds. If a later step fails, it deletes the document row and removes the saved file. A failed upload does not leave an orphaned audit or document.

### Q27. What happens if the PDF is scanned?

The parser finds no extractable text, tries `pypdf`, and then raises a clear `ValueError`: the document may be scanned/image-only and OCR is not implemented. The API returns `400`. The project does not pretend to read it.

### Q28. How are metrics extracted from a PDF?

`_extract_metrics_from_pages()` scans each line, matches labels using `METRIC_PATTERNS`, selects the most plausible number with `_select_value_token()`, applies scale detection, attaches a period, and keeps the best candidate per metric. Only metrics that are actually found are returned.

### Q29. How does the parser choose the right number on a line?

`_token_score()` gives points for currency symbols, thousands separators, accounting parentheses, decimals, signs, and position after the label. It subtracts points for bare years. `_select_value_token()` sorts candidates and picks the highest score.

### Q30. How is "in millions" handled?

`_detect_scale()` looks for phrases such as "in millions", "in thousands", or "in billions". `_apply_scale()` multiplies the value by the detected scale. If no scale is found and the value is below one million, it applies the default multiplier (millions). EPS is never multiplied because it is a per-share amount.

### Q31. What if a metric is missing from the PDF?

It is omitted. The system does not invent a value. If no supported metrics are found at all, the upload is rejected with a clear message.

### Q32. How does the ticker intake differ from PDF intake?

Ticker intake reads `FILING_FIXTURES` in `backend/app/services/mock_data.py` for AAPL, MSFT, or TSLA in 2023. It does **not** download a filing from EDGAR. PDF intake performs real extraction. Both paths then call the same `execute_audit()` and the same validation rules.

### Q33. Why can the same company/year be approved via PDF but pending via ticker?

Because the input data differs. The curated fixtures intentionally include low-confidence metrics (0.69–0.78) and prior-year values, which trip the rules. A clean PDF extracts high-confidence values and may not trip any rule. The policy is identical; the data is not. This is documented as B6 in the stabilization report.

### Q34. How does XBRL reconciliation work?

`reconcile_metrics_with_xbrl()` gets official facts from `get_xbrl_facts()`, then for each metric computes the absolute difference and percentage difference. It assigns `EXACT_MATCH`, `WITHIN_TOLERANCE`, `MINOR_DISCREPANCY`, `DISCREPANCY`, `NOT_COMPARABLE`, or `NO_XBRL_REFERENCE`. The overall score is the mean of comparable scores, or `null` if none are comparable.

### Q35. What score bands are used?

| Percentage difference | Status | Score |
| --- | --- | --- |
| < 0.1% | `EXACT_MATCH` | 100 |
| < 2% | `WITHIN_TOLERANCE` | 95 |
| < 10% | `MINOR_DISCREPANCY` | 75 |
| ≥ 10% | `DISCREPANCY` | 40 |

No XBRL fact → `NO_XBRL_REFERENCE`; XBRL value zero → `NOT_COMPARABLE`.

### Q36. What happens if the SEC API is down?

`_fetch_live_facts()` catches timeouts and request errors and returns a reason. If a cached value exists, it is used. If not, the source is `UNAVAILABLE`, the facts are empty, and `overall_accuracy_percentage` is `null`. The audit is still created. The system never substitutes a default accuracy.

### Q37. Is the live SEC path tested?

Not end to end. The tested path is the curated cache. The HTTP error handling is unit-tested with mocks. The stabilization report explicitly lists the live network path as unverified. Say that plainly.

### Q38. Why is `xbrl_accuracy` nullable?

Because `NULL` means "no reliable reconciliation exists". A numeric value would be indistinguishable from a real comparison. The schema and the API both allow `null`, and the UI renders `N/A`. The database also contains an idempotent migration that clears legacy `95.0` placeholders.

---

## C. Database and data integrity

### Q39. What tables exist?

`users`, `documents`, `filing_audits`, `extracted_metrics`, `audit_logs`, plus SQLite's internal `sqlite_sequence`.

### Q40. What is the relationship between audits and documents?

`filing_audits.document_id` references `documents.id`. The `documents.audit_id` column exists but is not populated; it is a legacy artefact. All current document links use the audit-side foreign key.

### Q41. How is the original extracted value preserved?

`extracted_metrics.original_value` stores the first value. When a reviewer corrects a metric, `AuditRepository.update_review()` runs:

```sql
original_value = COALESCE(original_value, ?)
```

where `?` is the old value. The first correction sets the original; later corrections keep it. `MetricCard` shows "Original: …" when the values differ.

### Q42. What statuses can an audit have?

`PENDING_REVIEW`, `APPROVED`, `COMPLETED`, `REJECTED`, and `FLAGGED`. The first four are used in practice. `FLAGGED` is defined in the enum but is not the stored overall status in the current flow; individual metrics use `FLAGGED`.

### Q43. What statuses can a metric have?

`AUTO_VERIFIED`, `FLAGGED`, `MANUALLY_EDITED`, and `APPROVED`.

### Q44. What log actions are written?

- `AUDIT_PAUSED_FOR_REVIEW`
- `AUDIT_AUTO_APPROVED`
- `METRIC_CORRECTED`
- `METRIC_APPROVED`
- `METRIC_REJECTED`
- `AUDIT_APPROVED`
- `AUDIT_COMPLETED`
- `AUDIT_REJECTED`

### Q45. How do you know the audit trail is append-only?

The application exposes no update or delete endpoint for `audit_logs`. `AuditLogRepository` only has `append_log()` and `get_logs_for_audit()`. This is application-level immutability, not cryptographic tamper evidence. A person with filesystem access could still edit the SQLite file.

### Q46. How are migrations handled?

`init_db()` creates tables with `CREATE TABLE IF NOT EXISTS` and applies additive `ALTER TABLE ... ADD COLUMN` statements inside `try/except`. There is no Alembic-style migration history. Migrations are idempotent and never drop data.

### Q47. What is the legacy `95.0` migration?

Early rows received a schema default of `95.0` even when no reconciliation happened. `init_db()` sets `xbrl_accuracy = NULL` only when the value is `95.0`, `document_id IS NULL`, and no metric has a non-NULL `period`. Genuine reconciliations store periods, so they are untouched. The migration is idempotent and deletes nothing.

### Q48. How do you back up the application data?

Copy `backend/auditor.db` while the backend is stopped, and copy `backend/uploads/`. The stabilization work took backups before any record-changing operation. A SQLite backup should not be taken during an active write if consistency matters; stopping the server is the simple safe option.

---

## D. Security

### Q49. How are passwords stored?

PBKDF2-HMAC-SHA256 with a random 16-byte salt and 100,000 iterations, stored as `salt$hash`. Comparison uses `hmac.compare_digest`. Plain passwords are never stored.

### Q50. How are tokens created and verified?

`create_access_token()` builds a JWT header and payload, signs `header.payload` with HMAC-SHA256 using the server secret, and returns three base64url parts. `decode_access_token()` recomputes the signature, compares it, decodes the payload, and checks `exp`. Requests without a valid token get 401.

### Q51. What are the roles and how is privilege enforced?

`auditor` (1), `senior_auditor` (2), `admin` (3). `has_min_role()` compares integer levels. Unknown user roles get 0; unknown required roles get 99, so a typo cannot grant access. `require_role("admin")` protects user provisioning. `_require_audit_access()` protects per-audit reads and reviews.

### Q52. Can a regular auditor see another auditor's filing?

No. `get_audit_history()` filters by `user_id` for non-privileged users, and `_require_audit_access()` returns 403 for another owner's audit unless the caller is a senior auditor or admin.

### Q53. How is SQL injection prevented?

Every query in `database.py` uses parameter placeholders (`?`) and passes values separately. No user input is interpolated into SQL strings.

### Q54. How is path traversal prevented in uploads?

`sanitize_filename()` takes `os.path.basename`, replaces unusual characters with `_`, forces a `.pdf` suffix, and the stored name is prefixed with a sanitized ticker, year, and a UUID fragment. The ticker is also stripped to alphanumerics before use.

### Q55. What are the biggest security gaps?

No email verification, no password policy, no rate limiting or lockout, no MFA, no refresh/revocation, token in `localStorage`, plaintext SQLite, no antivirus scan, no TLS enforcement, and no tamper-evident log. These are documented, not hidden.

### Q56. Is CORS configured safely?

It uses an explicit allow-list from `ALLOWED_ORIGINS`, with local development origins by default. `allow_credentials=True` and wildcard methods/headers. For production, the origin list must be tightened and the app should sit behind TLS.

### Q57. What happens if the production secret is still the development default?

`config.py` raises a `RuntimeError` at import time when `APP_ENV=production` and `SECRET_KEY` equals the documented fallback. The message does not print the secret. This prevents accidentally signing production tokens with a public value.

### Q58. Why is the token in localStorage a risk?

Any JavaScript running on the origin, including an XSS payload, can read it. An HttpOnly cookie would not be readable by JavaScript, but it would require CSRF protection. The project chooses simplicity and documents the trade-off.

---

## E. Testing and evidence

### Q59. How many tests pass?

Fresh run on 2026-12-02:

- Backend: **102 passed**, 137 warnings, 11.78 s.
- Frontend: **12 files, 53 tests passed**, 14.60 s.
- Production build: **success**, 1490 modules, 235.91 kB JS / 69.00 kB gzip, 3.56 s.

### Q60. What were the historical end-to-end results?

From `PRE_PHASE5_STABILIZATION_REPORT.md`:

- 39/39 live API checks through the Vite proxy.
- 17/17 main browser checks and 4/4 follow-up checks with Playwright.
- Database integrity check `ok`.

These were not re-run during documentation. Present them as historical evidence, not fresh results.

### Q61. What do the backend tests cover?

Auth and token rejection, role escalation, ownership, PDF validation and extraction, confidence/YoY/balance-sheet rules, XBRL reconciliation and unavailability, metric correction, append-only trail, and B1–B8 stabilization regressions.

### Q62. What do the frontend tests cover?

Protected routes, auth context, API client, login/registration, dashboard statistics (including NULL accuracy exclusion), history status labels, metric cards, review payloads, and status mapping.

### Q63. What is not tested?

Live SEC network calls, OCR (not implemented), Docker/Nginx (WIP), concurrency, token expiry/refresh rotation, load/performance, and broad browser compatibility.

### Q64. Why do the backend tests need a special environment?

`conftest.py` creates a temporary database and uploads directory before importing `app.core.config`, because the config reads `DATABASE_PATH` once at import. This prevents tests from touching the real `backend/auditor.db`. The suite also needs the project dependencies; on the verification machine they were loaded from a scratch directory via `PYTHONPATH`.

### Q65. How do you know the tests do not touch the real database?

`conftest.py` sets `DATABASE_PATH` and `UPLOAD_DIR` to a `tempfile.mkdtemp()` location before any app import, and deletes that directory at session end. The stabilization report also confirms the real database row counts were unchanged except for the intentional migration.

---

## F. Limitations and project management

### Q66. What are the main limitations?

Ticker intake is curated, not live EDGAR. PDF parsing is regex-based. No OCR. XBRL coverage is seven tickers/years. History is capped at 50. SQLite is single-writer. No concurrency control. No rate limiting or MFA. Docker/Nginx are unverified WIP.

### Q67. What would you do first if you had two more weeks?

1. Replace SQLite with PostgreSQL and add a migration tool.
2. Add authentication hardening: rate limiting, lockout, password policy, refresh/revocation.
3. Move PDF parsing to a background job with a `PROCESSING` status.
4. Verify the live SEC path and expand the cache or persist fetched facts.
5. Add pagination and indexes.
6. Build and test the Docker/Nginx stack.

### Q68. Why is Phase 5 not finished?

Phase 5 was explicitly out of scope for the stabilization and documentation tasks. The Docker/Nginx files exist as uncommitted work in progress. They were not built or run, so claiming they work would be dishonest. The stabilization report records this boundary.

### Q69. What did the stabilization work fix?

B1: paths resolved one directory too deep (split-brain database/uploads). B2: `.env` was never loaded. B3: README start command failed. B4: seeder crashed on Windows and duplicated data. B5: legacy `95.0` accuracy placeholders. B6: investigated the intake-channel difference (no code defect; documented). B7: inconsistent status wording. B8: uploads were not gitignored.

### Q70. How is the project's honesty maintained?

By explicit rules: missing metrics are omitted, missing XBRL is `null`, missing equity is unverified, tests distinguish fresh from historical, Docker is labelled unverified, and confidence is described as a heuristic. The documentation repeats these boundaries rather than hiding them.

---

## G. Curveball questions

### Q71. Is this "agentic AI"?

It is an automated multi-step workflow: extract, validate, reconcile, decide, and pause for review. It does not use a large language model, planning loop, or autonomous tool selection. The word "agentic" is a product label; the implementation is deterministic. Be precise about that.

### Q72. Where is the machine learning model?

There is no trained model. The confidence score is a rule-based heuristic in `document_parser.py`. The "AI" label in the UI is marketing language for automation. Do not claim a model exists.

### Q73. What happens if two reviewers edit the same filing?

There is no optimistic locking or version check. Both requests can succeed; the last write wins for the metric value. The audit trail records both actions, so the history is visible, but the data is not conflict-free. This is a known limitation.

### Q74. Could the system approve a fraudulent filing?

Yes, if the extracted values are internally consistent, high-confidence, and match the XBRL facts. The system checks arithmetic and data fidelity, not management intent, related-party transactions, or disclosure quality. It is an assistant, not a fraud detector.

### Q75. If the SEC changes its API, what breaks?

`_fetch_live_facts()` and `_parse_sec_facts()` depend on the Company Facts JSON shape (`facts.us-gaap.<concept>.units.<unit>[].{end,val,form,filed}`). A schema change would make live parsing return no facts and the source would become `UNAVAILABLE`; the cache would still work. The error would be visible, not silent, because the report includes `unavailable_reason`.

---

## Quick reference: numbers to remember

| Item | Value |
| --- | --- |
| Confidence threshold | 0.85 |
| YoY threshold | 30% |
| Balance-sheet tolerance | 5% of total assets |
| Upload limit | 50 MB |
| Supported metrics | 10 |
| SEC timeout | 5 seconds |
| Default token lifetime | 24 hours (1440 minutes) |
| PBKDF2 iterations | 100,000 |
| Salt size | 16 bytes |
| Cached tickers | AAPL, MSFT, TSLA, NVDA, AMZN, META, GOOGL |
| Fresh backend tests | 102 passed |
| Fresh frontend tests | 53 passed, 12 files |
| History limit | 50 |
| Roles | auditor, senior_auditor, admin |

---

*End of `PROJECT_VIVA_QUESTIONS.md`.*
