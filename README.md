# Human-in-the-Loop Financial Filing Auditor Agent

An Agentic AI application designed for financial filing validation (SEC 10-K & 10-Q). It combines autonomous document extraction with confidence scoring, accounting balance rules, YoY volatility checks, SEC EDGAR XBRL reconciliation, and human-in-the-loop review checkpoints.

---

## Architecture Overview

```text
financial-filing-auditor/
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI endpoints (auth, audit, dependencies)
│   │   ├── core/            # Config/env loading, PBKDF2 hashing, HS256 JWTs
│   │   ├── models/          # SQLite User, FilingAudit, Metric, Document, Log
│   │   ├── schemas/         # Typed Pydantic v2 request/response schemas
│   │   ├── services/        # Parser, validation engine, XBRL, fixtures
│   │   ├── database.py      # SQLite connection & repository layer
│   │   └── main.py          # App initialization & CORS
│   ├── seed_data.py         # Idempotent demo-data seeder
│   ├── tests/               # Pytest suite (isolated temporary database)
│   ├── auditor.db           # Local SQLite database (gitignored, created at runtime)
│   ├── uploads/             # Uploaded PDFs (gitignored, created at runtime)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/      # Navbar, Sidebar, ProtectedRoute, MetricCard, StatusBadge
│   │   ├── context/         # AuthContext with token persistence
│   │   ├── pages/           # Dashboard, Login, Register, AuditNew, AuditReview, History
│   │   ├── services/        # API client with automatic JWT bearer interceptor
│   │   └── App.jsx
│   └── package.json
├── .env.example
├── pytest.ini
└── README.md
```

---

## Requirements

| Tool | Version |
| --- | --- |
| Python | 3.11 or newer |
| Node.js | 18 or newer (npm included) |

The commands below are PowerShell, run from the repository root unless stated otherwise.

---

## Quickstart (Windows PowerShell)

### 1. Get the code

```powershell
git clone <repository-url> financial-filing-auditor
cd financial-filing-auditor
```

### 2. Create and activate a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation scripts for this session, allow them once:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### 3. Install backend dependencies

```powershell
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

### 4. Configure environment variables (optional)

The application runs with safe development defaults, so this step is optional. To change ports, storage paths, CORS or secrets:

```powershell
Copy-Item .env.example .env
```

Then edit `.env`. Key points:

- The backend loads `<repo>/.env` and then `<repo>/backend/.env`.
- Variables already exported in the PowerShell session always take precedence over `.env`.
- Relative `DATABASE_PATH` / `UPLOAD_DIR` values are resolved against the **repository root**, so they work from any working directory.
- Defaults: `DATABASE_PATH=backend/auditor.db`, `UPLOAD_DIR=backend/uploads`.
- `.env` is gitignored. Never commit real secrets.
- With `APP_ENV=production`, the backend refuses to start if `SECRET_KEY` is still the development fallback.

Generate a strong key for production:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 5. Prepare the database (optional)

The SQLite schema is created automatically on first start. To also load the documented demo account and three sample filings:

```powershell
python backend\seed_data.py
```

This is idempotent: an existing demo account is reused and already-seeded filings are skipped, so re-running it never creates duplicates and never resets data.

### 6. Start the backend

```powershell
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

Run it from inside `backend\` (the application imports `app.*`). The README's old command `uvicorn backend.app.main:app` from the repository root does not work and has been removed.

- API base: http://localhost:8000/api
- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/health

### 7. Start the frontend (second terminal)

```powershell
cd frontend
npm install
npm run dev
```

- Web application: http://localhost:5173
- The Vite dev server proxies `/api` to `http://localhost:8000`. Override the backend target with `VITE_PROXY_TARGET` if needed.

### 8. Sign in

- **Email:** `auditor@example.com`
- **Password:** `Password123!` (senior auditor, seeded by step 5)

The login screen also has a "Fill Demo Credentials" button. New accounts can be registered directly; public registration always creates a regular `auditor`.

---

## Approval policy

A filing follows the same validation and approval rules no matter how it was submitted (ticker/EDGAR intake or PDF upload):

- A metric is flagged when its confidence score is below **0.85**, its year-over-year change exceeds **30%**, or the balance sheet does not satisfy **Assets = Liabilities + Equity** within **5%**.
- If **any** metric is flagged, the audit is stored as `PENDING_REVIEW` and enters the human-review checkpoint.
- If **no** metric is flagged, the audit is stored as `APPROVED` automatically and keeps its full append-only audit trail.
- A reviewer can edit a corrected value (the originally extracted value is preserved), approve, or reject a filing that is pending review.

The ticker intake path uses curated fixtures that intentionally include low-confidence metrics, so those filings normally require review. A clean PDF with high-confidence, balanced figures is auto-approved by design.

---

## Tests

```powershell
# Backend (uses an isolated temporary database; never touches the real one)
python -m pytest -q

# Frontend unit tests
cd frontend
npm test

# Production build + type check
npm run build
```

`pytest.ini` adds `backend` to the import path, so `python -m pytest` works from the repository root.

---

## Key Features

1. **Autonomous Financial Metric Extraction:** up to 10 metrics (Revenue, Net Income, Operating Cash Flow, Total Assets, Total Liabilities, Shareholders' Equity, Cash, Gross Profit, Operating Income, Diluted EPS) with units and reporting periods.
2. **Multi-layer Validation Engine:**
   - Confidence scoring threshold (below 85% is flagged).
   - Balance-sheet accounting identity (Assets ≈ Liabilities + Equity).
   - Year-over-year variance anomaly detection (above 30% is flagged).
3. **SEC XBRL Reconciliation:** compares extracted values against official SEC EDGAR company facts, reports per-metric variance, and explicitly reports unavailable data instead of inventing an accuracy score.
4. **Human-in-the-Loop Review Console:** reviewers inspect source snippets, modify values with audit justifications, approve, or reject inconsistent filings.
5. **Append-Only Audit Trail:** every intake decision, correction, approval, and rejection is recorded with the reviewer identity.
6. **Audit History & Dashboard:** per-auditor history, role-based cross-owner review for senior auditors, and accuracy statistics derived only from genuine reconciliations.
