"""
Regression tests for the pre-Phase-5 stabilisation fixes.

Covers:
* B1 - database/upload paths resolve to the repository, independently of CWD.
* B2 - .env loading precedence and production secret fail-safe.
* B5 - legacy 95.0 placeholders become NULL while genuine scores survive, and
  unavailable SEC data is never stored as a fabricated score.
* B6 - both intake pathways share one validation/approval policy.
"""
import os
import subprocess
import sys

from fastapi.testclient import TestClient

import app.database as database
from app.core import config
from app.main import app
from app.services.audit_service import execute_audit, run_validation_checks

client = TestClient(app)


# --------------------------------------------------------------------------- #
# B1 - path resolution
# --------------------------------------------------------------------------- #

def test_backend_dir_and_base_dir_point_at_the_repository():
    assert config.BASE_DIR == config.BACKEND_DIR.parent
    assert (config.BACKEND_DIR / "app" / "main.py").is_file()
    assert (config.BASE_DIR / "frontend" / "package.json").is_file()


def test_relative_storage_paths_resolve_against_repository_root():
    resolved_db = config._resolve_storage_path(
        "backend/auditor.db", config.BACKEND_DIR / "auditor.db"
    )
    assert resolved_db == str(config.BASE_DIR / "backend" / "auditor.db")

    resolved_uploads = config._resolve_storage_path(
        "backend/uploads", config.BACKEND_DIR / "uploads"
    )
    assert resolved_uploads == str(config.BASE_DIR / "backend" / "uploads")


def test_absolute_storage_paths_are_kept_verbatim(tmp_path):
    absolute = str(tmp_path / "custom.db")
    assert (
        config._resolve_storage_path(absolute, config.BACKEND_DIR / "auditor.db")
        == absolute
    )


def test_empty_storage_path_falls_back_to_default():
    default = config.BACKEND_DIR / "auditor.db"
    assert config._resolve_storage_path("", default) == str(default)
    assert config._resolve_storage_path("   ", default) == str(default)


# --------------------------------------------------------------------------- #
# B2 - environment loading
# --------------------------------------------------------------------------- #

def test_env_file_does_not_override_process_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# comment line",
                "FFA_STAB_NEW_VALUE=from-file",
                "FFA_STAB_KEPT_VALUE=from-file",
                "export FFA_STAB_EXPORTED=exported-value",
                'FFA_STAB_QUOTED="quoted value"',
                "MALFORMED_LINE_WITHOUT_EQUALS",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("FFA_STAB_NEW_VALUE", raising=False)
    monkeypatch.delenv("FFA_STAB_EXPORTED", raising=False)
    monkeypatch.delenv("FFA_STAB_QUOTED", raising=False)
    monkeypatch.setenv("FFA_STAB_KEPT_VALUE", "from-process")

    config._load_env_file(env_file)

    assert os.environ["FFA_STAB_NEW_VALUE"] == "from-file"
    assert os.environ["FFA_STAB_KEPT_VALUE"] == "from-process"
    assert os.environ["FFA_STAB_EXPORTED"] == "exported-value"
    assert os.environ["FFA_STAB_QUOTED"] == "quoted value"


def test_missing_env_file_is_ignored(tmp_path):
    config._load_env_file(tmp_path / "does-not-exist.env")


def _import_config(extra_env):
    env = os.environ.copy()
    env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-c", "import app.core.config"],
        cwd=str(config.BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_production_rejects_the_development_secret_value():
    result = _import_config(
        {"APP_ENV": "production", "SECRET_KEY": config.DEFAULT_SECRET_KEY}
    )
    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
    # The failure message must never echo the secret itself.
    assert config.DEFAULT_SECRET_KEY not in result.stderr


def test_production_accepts_an_explicit_secret():
    result = _import_config(
        {
            "APP_ENV": "production",
            "SECRET_KEY": "stabilisation-test-only-secret-value-32chars",
        }
    )
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------- #
# B5 - accuracy provenance and migration
# --------------------------------------------------------------------------- #

def _insert_user(cursor, email):
    cursor.execute(
        "INSERT INTO users (email, hashed_password, full_name, role) "
        "VALUES (?, ?, ?, ?)",
        (email, "salt$hash", "Migration Tester", "auditor"),
    )
    return cursor.lastrowid


def _insert_audit(cursor, user_id, xbrl_accuracy, with_period):
    cursor.execute(
        """
        INSERT INTO filing_audits
        (user_id, ticker, year, filing_type, status, requires_human_review,
         confidence_overall, xbrl_accuracy, document_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, "AAPL", 2023, "10-K", "APPROVED", 0, 0.95, xbrl_accuracy, None),
    )
    audit_id = cursor.lastrowid
    cursor.execute(
        """
        INSERT INTO extracted_metrics
        (audit_id, name, value, original_value, unit, period,
         confidence_score, source_snippet, status, validation_notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_id,
            "Total Revenue",
            383285000000.0,
            383285000000.0,
            "USD",
            "FY2023" if with_period else None,
            0.97,
            "Total net sales",
            "AUTO_VERIFIED",
            None,
        ),
    )
    return audit_id


def test_legacy_placeholder_accuracy_is_reset_but_genuine_scores_survive(
    tmp_path, monkeypatch
):
    isolated_db = tmp_path / "migration-auditor.db"
    monkeypatch.setattr(database, "DATABASE_FILE", str(isolated_db))
    database.init_db()

    conn = database.get_db_connection()
    cursor = conn.cursor()
    user_id = _insert_user(cursor, "migration-tester@test.local")
    # Pre-Phase-4 placeholder: 95.0, no reporting period on its metrics.
    legacy_id = _insert_audit(cursor, user_id, 95.0, with_period=False)
    # Genuine Phase 4 reconciliation that happens to score exactly 95.0.
    genuine_id = _insert_audit(cursor, user_id, 95.0, with_period=True)
    # Reconciled filing with a different score.
    genuine_100_id = _insert_audit(cursor, user_id, 100.0, with_period=True)
    conn.commit()
    conn.close()

    # init_db runs the additive migration; run it twice to prove idempotency.
    database.init_db()
    database.init_db()

    conn = database.get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, xbrl_accuracy FROM filing_audits ORDER BY id"
    )
    values = {row["id"]: row["xbrl_accuracy"] for row in cursor.fetchall()}
    # Audit rows and their metrics are preserved, only the placeholder changes.
    cursor.execute("SELECT COUNT(*) AS c FROM extracted_metrics")
    metric_count = cursor.fetchone()["c"]
    conn.close()

    assert values[legacy_id] is None
    assert values[genuine_id] == 95.0
    assert values[genuine_100_id] == 100.0
    assert metric_count == 3


def test_unavailable_sec_data_is_stored_as_null_not_a_fabricated_score():
    user = database.UserRepository.create(
        email=f"stabilisation-null-{os.getpid()}@test.local",
        hashed_password="salt$hash",
        full_name="Null Accuracy Tester",
    )
    audit = execute_audit(
        user_id=user.id,
        ticker="ZZZZ",
        year=2023,
        custom_metrics=_clean_metrics(),
    )
    assert audit.xbrl_accuracy is None


# --------------------------------------------------------------------------- #
# B6 - one validation/approval policy for every intake pathway
# --------------------------------------------------------------------------- #

def _clean_metrics():
    return [
        {"name": "Total Revenue", "value": 383285000000.0, "confidence_score": 0.99},
        {"name": "Net Income", "value": 96995000000.0, "confidence_score": 0.99},
        {"name": "Operating Cash Flow", "value": 110543000000.0, "confidence_score": 0.99},
        {"name": "Total Assets", "value": 352583000000.0, "confidence_score": 0.99},
        {"name": "Total Liabilities", "value": 290437000000.0, "confidence_score": 0.99},
        {"name": "Shareholders' Equity", "value": 62146000000.0, "confidence_score": 0.99},
        {"name": "Gross Profit", "value": 169148000000.0, "confidence_score": 0.99},
        {"name": "Operating Income", "value": 114301000000.0, "confidence_score": 0.99},
        {"name": "Diluted EPS", "value": 6.13, "confidence_score": 0.99, "unit": "USD/share"},
    ]


def _make_user(prefix):
    return database.UserRepository.create(
        email=f"stabilisation-{prefix}-{os.getpid()}@test.local",
        hashed_password="salt$hash",
        full_name="Policy Tester",
    )


def test_identical_metrics_are_always_queued_for_human_review_on_both_paths():
    user = _make_user("policy")

    first = execute_audit(
        user_id=user.id,
        ticker="AAPL",
        year=2023,
        custom_metrics=_clean_metrics(),
    )
    second = execute_audit(
        user_id=user.id,
        ticker="AAPL",
        year=2023,
        custom_metrics=_clean_metrics(),
    )

    # Phase 6: clean extractions are no longer auto-approved.
    assert first.status == second.status == "PENDING_REVIEW"
    assert first.requires_human_review is True
    assert second.requires_human_review is True


def test_low_confidence_metric_forces_review():
    metrics = _clean_metrics()
    metrics[0]["confidence_score"] = 0.60

    _validated, requires_review, _confidence = run_validation_checks(metrics)
    assert requires_review is True

    audit = execute_audit(
        user_id=_make_user("low-confidence").id,
        ticker="AAPL",
        year=2023,
        custom_metrics=metrics,
    )
    assert audit.status == "PENDING_REVIEW"


def test_balance_sheet_imbalance_forces_review():
    metrics = _clean_metrics()
    liabilities = next(
        metric for metric in metrics if metric["name"] == "Total Liabilities"
    )
    liabilities["value"] = 200000000000.0

    audit = execute_audit(
        user_id=_make_user("imbalance").id,
        ticker="AAPL",
        year=2023,
        custom_metrics=metrics,
    )
    assert audit.status == "PENDING_REVIEW"


def test_yoy_anomaly_forces_review():
    metrics = _clean_metrics()
    metrics[0]["prior_year_value"] = 100000000000.0  # +283% YoY

    audit = execute_audit(
        user_id=_make_user("yoy").id,
        ticker="AAPL",
        year=2023,
        custom_metrics=metrics,
    )
    assert audit.status == "PENDING_REVIEW"


def _auth_headers(email):
    password = "Password123!"
    client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "PDF Policy"},
    )
    login = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _make_pdf(lines):
    import io

    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    y = 760
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 20
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


CLEAN_PDF_LINES = [
    "Apple Inc. Form 10-K Annual Report (Consolidated)",
    "Amounts in millions",
    "Fiscal year ended September 30, 2023",
    "Total net sales: $383,285",
    "Gross profit: $169,148",
    "Operating income: $114,301",
    "Net income: $96,995",
    "Total assets: $352,583",
    "Total liabilities: $290,437",
    "Total stockholders' equity: $62,146",
    "Cash and cash equivalents: $29,965",
    "Cash generated by operating activities: $110,543",
    "Earnings per share - diluted: $6.13",
]

IMBALANCED_PDF_LINES = [
    line.replace("Total liabilities: $290,437", "Total liabilities: $200,000")
    for line in CLEAN_PDF_LINES
]


def _upload_pdf(pdf_bytes, headers):
    return client.post(
        "/api/audit/upload-pdf",
        files={"file": ("filing.pdf", pdf_bytes, "application/pdf")},
        data={"ticker": "AAPL", "year": "2023", "filing_type": "10-K"},
        headers=headers,
    )


def test_pdf_intake_uses_the_same_approval_policy():
    headers = _auth_headers(f"stabilisation-pdf-{os.getpid()}@test.local")

    clean = _upload_pdf(_make_pdf(CLEAN_PDF_LINES), headers)
    assert clean.status_code == 201, clean.text
    # Phase 6: even a clean, fully reconciled filing awaits a human decision.
    assert clean.json()["status"] == "PENDING_REVIEW"
    assert clean.json()["requires_human_review"] is True
    assert "AUDIT_AUTO_APPROVED" not in [
        log["action"] for log in clean.json()["logs"]
    ]

    flagged = _upload_pdf(_make_pdf(IMBALANCED_PDF_LINES), headers)
    assert flagged.status_code == 201, flagged.text
    assert flagged.json()["status"] == "PENDING_REVIEW"
    assert flagged.json()["requires_human_review"] is True
