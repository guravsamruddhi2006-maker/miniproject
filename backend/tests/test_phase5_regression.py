"""
Phase 5 Comprehensive Regression and Hardening Tests.
Verifies:
1. Secure filename sanitization & path traversal mitigation.
2. Configurable CORS origins & absolute directory resolution.
3. Role-based authorization enforcement.
4. Expanded SEC XBRL ground truth facts (AMZN, META, GOOGL, NVDA, TSLA, MSFT, AAPL).
5. Shareholders' Equity extraction and balance sheet identity verification.
"""
import pytest
from app.core.config import BASE_DIR, DATABASE_FILE, ALLOWED_ORIGINS, MAX_UPLOAD_SIZE_MB
from app.services.document_parser import sanitize_filename, validate_pdf_file
from app.services.xbrl_service import (
    fetch_xbrl_company_facts,
    reconcile_metrics_with_xbrl,
    CIK_MAPPING,
    XBRL_GROUND_TRUTH_CACHE,
)
from app.api.deps import require_role
from app.models.user import User
from fastapi import HTTPException


def test_configuration_environment_defaults():
    assert BASE_DIR.exists()
    assert "auditor.db" in str(DATABASE_FILE)
    assert len(ALLOWED_ORIGINS) >= 1
    assert any("5173" in origin for origin in ALLOWED_ORIGINS)
    assert MAX_UPLOAD_SIZE_MB == 50


def test_sanitize_filename_prevents_path_traversal():
    malicious_inputs = [
        "../../etc/passwd.pdf",
        "..\\..\\windows\\system32\\cmd.pdf",
        "nested/path/to/annual_report.pdf",
        "../../../hack.pdf",
        "/absolute/root/file.pdf",
    ]
    for inp in malicious_inputs:
        cleaned = sanitize_filename(inp)
        assert "/" not in cleaned
        assert "\\" not in cleaned
        assert not cleaned.startswith("..")
        assert cleaned.endswith(".pdf")

    # Empty and special characters
    assert sanitize_filename("   ").endswith(".pdf")
    assert sanitize_filename("my report (1).pdf") == "my_report__1_.pdf"


def test_role_hierarchy_authorization():
    auditor_user = User(
        id=1, email="staff@auditor.com", hashed_password="pw", full_name="Auditor", role="auditor"
    )
    senior_user = User(
        id=2, email="senior@auditor.com", hashed_password="pw", full_name="Senior", role="senior_auditor"
    )
    admin_user = User(
        id=3, email="admin@auditor.com", hashed_password="pw", full_name="Admin", role="admin"
    )

    # 1. require_role("auditor") passes for all
    checker_auditor = require_role("auditor")
    assert checker_auditor(auditor_user).role == "auditor"
    assert checker_auditor(senior_user).role == "senior_auditor"
    assert checker_auditor(admin_user).role == "admin"

    # 2. require_role("senior_auditor") forbids "auditor", allows "senior_auditor" and "admin"
    checker_senior = require_role("senior_auditor")
    with pytest.raises(HTTPException) as exc_info:
        checker_senior(auditor_user)
    assert exc_info.value.status_code == 403

    assert checker_senior(senior_user).role == "senior_auditor"
    assert checker_senior(admin_user).role == "admin"

    # 3. require_role("admin") forbids "auditor" and "senior_auditor", allows "admin"
    checker_admin = require_role("admin")
    with pytest.raises(HTTPException):
        checker_admin(auditor_user)
    with pytest.raises(HTTPException):
        checker_admin(senior_user)
    assert checker_admin(admin_user).role == "admin"


def test_expanded_xbrl_coverage():
    expected_tickers = ["AAPL", "MSFT", "TSLA", "NVDA", "AMZN", "META", "GOOGL"]
    for ticker in expected_tickers:
        assert ticker in CIK_MAPPING, f"{ticker} missing from CIK_MAPPING"
        assert ticker in XBRL_GROUND_TRUTH_CACHE, f"{ticker} missing from XBRL_GROUND_TRUTH_CACHE"

    # Verify Amazon 2023 ground truth
    amzn_facts = fetch_xbrl_company_facts("AMZN", 2023)
    assert amzn_facts["Total Revenue"] == 574785000000.0
    assert amzn_facts["Shareholders' Equity"] == 201764000000.0

    # Verify Meta 2023 ground truth
    meta_facts = fetch_xbrl_company_facts("META", 2023)
    assert meta_facts["Net Income"] == 39098000000.0
    assert meta_facts["Total Assets"] == 229623000000.0

    # Verify Google 2023 ground truth
    googl_facts = fetch_xbrl_company_facts("GOOGL", 2023)
    assert googl_facts["Total Revenue"] == 307394000000.0
    assert googl_facts["Operating Income"] == 84293000000.0


def test_xbrl_reconciliation_with_equity():
    extracted = [
        {"name": "Total Revenue", "value": 574785000000.0},
        {"name": "Net Income", "value": 30425000000.0},
        {"name": "Total Assets", "value": 527854000000.0},
        {"name": "Total Liabilities", "value": 326090000000.0},
        {"name": "Shareholders' Equity", "value": 201764000000.0},
    ]
    report = reconcile_metrics_with_xbrl(extracted, "AMZN", 2023)
    assert report["matched_metrics_count"] == 5
    assert report["overall_accuracy_percentage"] == 100.0
    for item in report["itemized_reconciliation"]:
        assert item["status"] == "EXACT_MATCH"
        assert item["variance_percentage"] == 0.0
