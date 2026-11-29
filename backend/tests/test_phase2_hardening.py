"""
Phase 2 hardening regression tests.

Covers the Phase 2 boundaries (JWT authentication, SQLite persistence, the
validation engine, and the review-console API):

1. Protected endpoints reject missing and invalid JWTs (no demo fallback).
2. The static ``/api/audit/history`` route is not shadowed by ``/api/audit/{id}``.
3. The balance-sheet rule uses the filing's real equity instead of a global constant.
4. Validation rules do not crash on zero prior-year or zero-asset values.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.audit import MetricStatus
from app.services.audit_service import run_validation_checks


client = TestClient(app)


def _auth_headers():
    email = "phase2_hardening@firm.com"
    password = "Password123!"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "Phase 2 Auditor"},
    )
    assert reg.status_code in (201, 400)
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.parametrize(
    "path",
    ["/api/auth/me", "/api/audit/history", "/api/audit/sample", "/api/audit/1"],
)
def test_protected_endpoints_reject_missing_token(path):
    res = client.get(path)
    assert res.status_code == 401
    assert res.headers.get("www-authenticate") == "Bearer"


def test_protected_endpoints_reject_invalid_token():
    res = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.token"})
    assert res.status_code == 401


def test_history_route_is_not_shadowed_by_audit_id():
    headers = _auth_headers()
    res = client.get("/api/audit/history", headers=headers)
    assert res.status_code == 200, res.text
    assert isinstance(res.json(), list)


def test_balance_sheet_uses_real_equity_metric():
    metrics = [
        {"name": "Total Assets", "value": 100_000_000.0, "confidence_score": 0.95},
        {"name": "Total Liabilities", "value": 80_000_000.0, "confidence_score": 0.95},
        {"name": "Shareholders' Equity", "value": 10_000_000.0, "confidence_score": 0.95},
    ]
    validated, requires_review, _ = run_validation_checks(metrics)
    liabilities = next(m for m in validated if m["name"] == "Total Liabilities")
    assert requires_review is True
    assert liabilities["status"] == MetricStatus.FLAGGED.value
    assert "Balance Sheet Imbalance" in liabilities["validation_notes"]


def test_balance_sheet_accepts_balanced_filing():
    metrics = [
        {"name": "Total Assets", "value": 100_000_000.0, "confidence_score": 0.95},
        {"name": "Total Liabilities", "value": 80_000_000.0, "confidence_score": 0.95},
        {"name": "Shareholders' Equity", "value": 20_000_000.0, "confidence_score": 0.95},
    ]
    validated, requires_review, _ = run_validation_checks(metrics)
    liabilities = next(m for m in validated if m["name"] == "Total Liabilities")
    assert requires_review is False
    assert liabilities["status"] == MetricStatus.AUTO_VERIFIED.value


def test_balance_sheet_does_not_borrow_another_companys_equity():
    # Microsoft-like figures. Apple's 62.146B equity would create a false
    # imbalance; with no equity data the rule must decline to verify rather
    # than substitute another company's balance sheet.
    metrics = [
        {"name": "Total Assets", "value": 411_976_000_000.0, "confidence_score": 0.95},
        {"name": "Total Liabilities", "value": 205_753_000_000.0, "confidence_score": 0.95},
    ]
    validated, requires_review, _ = run_validation_checks(metrics)
    liabilities = next(m for m in validated if m["name"] == "Total Liabilities")
    assert requires_review is False
    assert liabilities["status"] == MetricStatus.AUTO_VERIFIED.value
    assert "Balance Sheet Imbalance" not in (liabilities["validation_notes"] or "")
    assert "equity data is unavailable" in liabilities["validation_notes"]


def test_equity_hint_on_another_metric_is_used():
    # The curated AAPL fixture stores the equity hint on Total Revenue.
    metrics = [
        {
            "name": "Total Revenue",
            "value": 383_285_000_000.0,
            "equity": 62_146_000_000.0,
            "confidence_score": 0.95,
        },
        {"name": "Total Assets", "value": 352_583_000_000.0, "confidence_score": 0.95},
        {"name": "Total Liabilities", "value": 290_437_000_000.0, "confidence_score": 0.95},
    ]
    validated, requires_review, _ = run_validation_checks(metrics)
    liabilities = next(m for m in validated if m["name"] == "Total Liabilities")
    assert requires_review is False
    assert liabilities["status"] == MetricStatus.AUTO_VERIFIED.value


def test_zero_prior_year_does_not_crash():
    metrics = [
        {
            "name": "Net Income",
            "value": 10_000_000.0,
            "prior_year_value": 0,
            "confidence_score": 0.95,
        },
    ]
    validated, requires_review, _ = run_validation_checks(metrics)
    assert requires_review is False
    assert validated[0]["status"] == MetricStatus.AUTO_VERIFIED.value
    assert "prior-year value is zero" in validated[0]["validation_notes"]
