"""
Export report tests (PDF + CSV) for approved financial audits.

Covers:
1. PDF generation: real PDF bytes, metadata, approved values, page numbering.
2. CSV generation: exact columns, numeric precision, Excel compatibility.
3. Manually corrected metrics export both the original and approved value.
4. Pending, flagged, and rejected metrics are never exported.
5. Partially approved audits are labelled and named as partial.
6. Audits with no approved values, pending audits, and rejected audits are blocked.
7. Authentication and ownership/role authorization.
8. Multi-page reports for large filings.
9. CSV formula-injection protection and negative-value preservation.
10. Export is read-only (audit state and trail unchanged).
"""
import csv
import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.security import hash_password
from app.database import UserRepository
from app.main import app
from app.services.audit_service import execute_audit
from app.services.report_service import (
    SCOPE_FULL,
    SCOPE_PARTIAL,
    format_amount,
    sanitize_csv_text,
)

client = TestClient(app)

PASSWORD = "Password123!"

EXPECTED_CSV_HEADERS = [
    "Audit ID",
    "Company Name",
    "Filing Name",
    "Reporting Period",
    "Metric Name",
    "Original Extracted Value",
    "Approved Value",
    "Unit / Currency",
    "Approval Status",
    "Auditor",
    "Approval Date",
    "Report Scope",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _register_and_login(email, full_name="Export Test Auditor"):
    client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": full_name},
    )
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _provision_and_login(email, role):
    """Simulates trusted out-of-band provisioning of a privileged account."""
    if UserRepository.get_by_email(email) is None:
        UserRepository.create(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name=f"{role} export user",
            role=role,
        )
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_audit(headers, ticker="MSFT", year=2023, filing_type="10-K"):
    res = client.post(
        "/api/audit/create",
        json={"ticker": ticker, "year": year, "filing_type": filing_type},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _review(headers, audit_id, decision, metric_updates=None, comments=None):
    res = client.post(
        f"/api/audit/{audit_id}/review",
        json={
            "overall_decision": decision,
            "metric_updates": metric_updates or [],
            "comments": comments,
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()


def _approve_every_metric(audit, corrections=None):
    corrections = corrections or {}
    updates = []
    for metric in audit["metrics"]:
        name = metric["name"]
        if name in corrections:
            updates.append(
                {
                    "metric_name": name,
                    "decision": "EDIT",
                    "corrected_value": corrections[name],
                    "reviewer_notes": "Corrected against filing evidence.",
                }
            )
        else:
            updates.append({"metric_name": name, "decision": "APPROVE"})
    return updates


def _csv_rows(response):
    text = response.content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def _pdf_text(response):
    reader = PdfReader(io.BytesIO(response.content))
    return "\n".join(page.extract_text() or "" for page in reader.pages), reader


def _custom_audit(email, metrics, ticker="CUST", year=2023):
    """Creates an audit directly through the service with bespoke metrics."""
    user = UserRepository.get_by_email(email)
    assert user is not None
    return execute_audit(
        user_id=user.id,
        ticker=ticker,
        year=year,
        custom_metrics=metrics,
    )


def _approve_model_audit(headers, audit, corrections=None):
    """Approves an audit returned as a model by ``execute_audit``."""
    payload_audit = audit.to_dict()
    return _review(
        headers,
        audit.id,
        "APPROVE",
        _approve_every_metric(payload_audit, corrections),
    )


# ---------------------------------------------------------------------------
# PDF generation
# ---------------------------------------------------------------------------


def test_pdf_report_is_a_professional_pdf_with_expected_content():
    headers = _register_and_login("export_pdf_basic@firm.com")
    audit = _create_audit(headers, ticker="MSFT")
    # Phase 6: every filing starts pending and must be approved by a human.
    assert audit["status"] == "PENDING_REVIEW"
    _review(headers, audit["id"], "APPROVE", _approve_every_metric(audit))

    res = client.get(f"/api/audit/{audit['id']}/export/pdf", headers=headers)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("application/pdf")
    assert res.headers["content-disposition"] == (
        f'attachment; filename="financial-audit-report-{audit["id"]}-MSFT-2023.pdf"'
    )
    assert res.content.startswith(b"%PDF-")
    assert len(res.content) > 3000

    text, reader = _pdf_text(res)
    assert len(reader.pages) >= 1
    assert "Financial Audit Report" in text
    assert "MICROSOFT CORPORATION" in text
    assert f"AUD-{audit['id']:05d}" in text
    assert "FY2023" in text
    assert "Total Revenue" in text
    assert "211,915,000,000.00" in text
    assert "Verified" in text
    assert "Page 1 of" in text
    # Header and footer chrome are present on every page.
    assert "Financial Filing Auditor" in text
    assert "Confidential" in text


def test_pdf_report_includes_observations_and_approval_details():
    headers = _register_and_login("export_pdf_details@firm.com")
    audit = _create_audit(headers, ticker="TSLA")
    assert audit["status"] == "PENDING_REVIEW"
    _review(
        headers,
        audit["id"],
        "APPROVE",
        _approve_every_metric(audit),
        comments="Reviewed against the 10-K and signed off.",
    )

    res = client.get(f"/api/audit/{audit['id']}/export/pdf", headers=headers)
    assert res.status_code == 200
    text, _reader = _pdf_text(res)

    assert "Audit Observations and Validation Results" in text
    assert "Approval and Certification" in text
    assert "Report scope" in text
    assert "Validation engine confidence" in text
    assert "Reviewed against the 10-K and signed off." in text


# ---------------------------------------------------------------------------
# CSV generation
# ---------------------------------------------------------------------------


def test_csv_report_columns_values_and_scope():
    headers = _register_and_login("export_csv_basic@firm.com")
    audit = _create_audit(headers, ticker="MSFT")
    _review(headers, audit["id"], "APPROVE", _approve_every_metric(audit))

    res = client.get(f"/api/audit/{audit['id']}/export/csv", headers=headers)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert res.headers["content-disposition"] == (
        f'attachment; filename="financial-audit-metrics-{audit["id"]}-MSFT-2023.csv"'
    )

    # Excel-friendly BOM so the file opens with the correct encoding.
    assert res.content.startswith(b"\xef\xbb\xbf")

    rows = _csv_rows(res)
    assert len(rows) == len(audit["metrics"]) == 8
    assert list(rows[0].keys()) == EXPECTED_CSV_HEADERS

    revenue = next(row for row in rows if row["Metric Name"] == "Total Revenue")
    assert revenue["Audit ID"] == str(audit["id"])
    assert revenue["Company Name"] == "Microsoft Corporation"
    assert revenue["Reporting Period"] == "FY2023"
    assert revenue["Original Extracted Value"] == "211915000000.00"
    assert revenue["Approved Value"] == "211915000000.00"
    assert revenue["Unit / Currency"] == "USD"
    assert revenue["Approval Status"] == "APPROVED"
    assert revenue["Report Scope"] == SCOPE_FULL

    # Every value stays numeric (no thousands separators, no currency symbols).
    for row in rows:
        float(row["Original Extracted Value"])
        float(row["Approved Value"])


# ---------------------------------------------------------------------------
# Corrections, exclusions, partial reports
# ---------------------------------------------------------------------------


def test_corrected_value_exports_original_and_approved_side_by_side():
    headers = _register_and_login("export_corrected@firm.com")
    audit = _create_audit(headers, ticker="AAPL")
    original = next(m for m in audit["metrics"] if m["name"] == "Net Income")["value"]
    corrected = original + 1_000_000.0

    _review(
        headers,
        audit["id"],
        "APPROVE",
        _approve_every_metric(audit, corrections={"Net Income": corrected}),
        comments="Net income tied to the consolidated statement of operations.",
    )

    res = client.get(f"/api/audit/{audit['id']}/export/csv", headers=headers)
    rows = _csv_rows(res)
    net_income = next(row for row in rows if row["Metric Name"] == "Net Income")
    assert net_income["Original Extracted Value"] == f"{original:.2f}"
    assert net_income["Approved Value"] == f"{corrected:.2f}"
    assert net_income["Approval Status"] == "APPROVED (CORRECTED)"
    assert net_income["Report Scope"] == SCOPE_FULL
    assert net_income["Approval Date"]
    assert "export_corrected@firm.com" in net_income["Auditor"]

    pdf = client.get(f"/api/audit/{audit['id']}/export/pdf", headers=headers)
    assert pdf.status_code == 200
    text, _reader = _pdf_text(pdf)
    assert format_amount(original) in text
    assert format_amount(corrected) in text
    assert "Corrected" in text
    assert "1 value(s) were corrected by the reviewer" in text


def test_flagged_metrics_are_excluded_and_report_is_marked_partial():
    headers = _register_and_login("export_partial@firm.com")
    audit = _create_audit(headers, ticker="AAPL")
    assert audit["status"] == "PENDING_REVIEW"
    flagged = {m["name"] for m in audit["metrics"] if m["status"] == "FLAGGED"}
    assert flagged  # AAPL has low-confidence metrics in the curated fixture

    _review(
        headers,
        audit["id"],
        "APPROVE",
        [{"metric_name": "Total Revenue", "decision": "APPROVE"}],
    )

    res = client.get(f"/api/audit/{audit['id']}/export/csv", headers=headers)
    assert res.status_code == 200
    rows = _csv_rows(res)
    exported = {row["Metric Name"] for row in rows}

    assert "Total Revenue" in exported
    for name in flagged:
        assert name not in exported
    assert len(rows) == len(audit["metrics"]) - len(flagged)
    assert {row["Report Scope"] for row in rows} == {SCOPE_PARTIAL}

    # The download name advertises the partial scope.
    assert res.headers["content-disposition"].endswith(
        f'financial-audit-metrics-{audit["id"]}-AAPL-2023-partial.csv"'
    )

    pdf = client.get(f"/api/audit/{audit['id']}/export/pdf", headers=headers)
    assert pdf.status_code == 200
    assert "partial" in pdf.headers["content-disposition"]
    text, _reader = _pdf_text(pdf)
    assert "PARTIALLY APPROVED" in text
    for name in flagged:
        assert name not in text.split("Approved Financial Metrics")[1].split(
            "Audit Observations"
        )[0]


def test_metric_rejected_during_review_is_never_exported():
    headers = _register_and_login("export_rejected_metric@firm.com")
    audit = _create_audit(headers, ticker="MSFT")

    updates = [
        {"metric_name": "Total Revenue", "decision": "REJECT", "reviewer_notes": "Wrong line."}
    ] + [
        {"metric_name": metric["name"], "decision": "APPROVE"}
        for metric in audit["metrics"]
        if metric["name"] != "Total Revenue"
    ]
    _review(headers, audit["id"], "APPROVE", updates)

    res = client.get(f"/api/audit/{audit['id']}/export/csv", headers=headers)
    assert res.status_code == 200
    rows = _csv_rows(res)
    names = {row["Metric Name"] for row in rows}
    assert "Total Revenue" not in names
    assert "Net Income" in names
    assert len(rows) == len(audit["metrics"]) - 1
    assert {row["Report Scope"] for row in rows} == {SCOPE_PARTIAL}


# ---------------------------------------------------------------------------
# Blocked exports
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["export/pdf", "export/csv"])
def test_pending_audit_cannot_be_exported(path):
    headers = _register_and_login(f"export_pending_{path.replace('/', '_')}@firm.com")
    audit = _create_audit(headers, ticker="AAPL")
    assert audit["status"] == "PENDING_REVIEW"

    res = client.get(f"/api/audit/{audit['id']}/{path}", headers=headers)
    assert res.status_code == 409
    assert "not approved" in res.json()["detail"].lower()


@pytest.mark.parametrize("path", ["export/pdf", "export/csv"])
def test_rejected_audit_cannot_be_exported(path):
    headers = _register_and_login(f"export_rejected_{path.replace('/', '_')}@firm.com")
    audit = _create_audit(headers, ticker="MSFT")
    _review(headers, audit["id"], "REJECT", comments="Discrepancy found.")

    res = client.get(f"/api/audit/{audit['id']}/{path}", headers=headers)
    assert res.status_code == 409
    assert "not approved" in res.json()["detail"].lower()


def test_audit_with_no_approved_values_cannot_be_exported():
    headers = _register_and_login("export_no_approved@firm.com")
    audit = _create_audit(headers, ticker="MSFT")

    # Reject every metric individually but approve the filing overall: nothing
    # is left that qualifies as an approved value.
    updates = [
        {"metric_name": metric["name"], "decision": "REJECT"}
        for metric in audit["metrics"]
    ]
    _review(headers, audit["id"], "APPROVE", updates)

    for path in ("export/pdf", "export/csv"):
        res = client.get(f"/api/audit/{audit['id']}/{path}", headers=headers)
        assert res.status_code == 409
        assert "no approved financial values" in res.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Authentication and authorization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["export/pdf", "export/csv"])
def test_export_requires_authentication(path):
    headers = _register_and_login(f"export_auth_{path.replace('/', '_')}@firm.com")
    audit = _create_audit(headers, ticker="MSFT")

    anonymous = TestClient(app)
    res = anonymous.get(f"/api/audit/{audit['id']}/{path}")
    assert res.status_code == 401


@pytest.mark.parametrize("path", ["export/pdf", "export/csv"])
def test_other_users_cannot_export_a_filing(path):
    owner = _register_and_login(f"export_owner_{path.replace('/', '_')}@firm.com")
    audit = _create_audit(owner, ticker="MSFT")

    stranger = _register_and_login(f"export_stranger_{path.replace('/', '_')}@firm.com")
    res = client.get(f"/api/audit/{audit['id']}/{path}", headers=stranger)
    assert res.status_code == 403


def test_senior_auditor_can_export_another_users_filing():
    owner = _register_and_login("export_owner_senior@firm.com")
    audit = _create_audit(owner, ticker="MSFT")
    _review(owner, audit["id"], "APPROVE", _approve_every_metric(audit))

    senior = _provision_and_login("export_senior@firm.com", "senior_auditor")
    for path in ("export/pdf", "export/csv"):
        res = client.get(f"/api/audit/{audit['id']}/{path}", headers=senior)
        assert res.status_code == 200, res.text


def test_export_of_missing_audit_returns_404():
    headers = _register_and_login("export_missing@firm.com")
    res = client.get("/api/audit/999999/export/pdf", headers=headers)
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# Large filings, numeric edge cases, injection protection
# ---------------------------------------------------------------------------


def test_large_report_spans_multiple_pages_without_losing_metrics():
    headers = _register_and_login("export_large@firm.com")
    metrics = [
        {
            "name": f"Line Item {index:02d}",
            "value": float(index) * 1_250_000.0,
            "unit": "USD",
            "confidence_score": 0.99,
            "source_snippet": f"Line item {index} from the consolidated statements.",
        }
        for index in range(1, 61)
    ]
    audit = _custom_audit("export_large@firm.com", metrics, ticker="BIGCO")
    assert audit.status == "PENDING_REVIEW"
    _approve_model_audit(headers, audit)

    res = client.get(f"/api/audit/{audit.id}/export/pdf", headers=headers)
    assert res.status_code == 200
    text, reader = _pdf_text(res)

    assert len(reader.pages) >= 3
    assert "Line Item 01" in text
    assert "Line Item 60" in text
    assert f"Page 1 of {len(reader.pages)}" in text
    assert f"Page {len(reader.pages)} of {len(reader.pages)}" in text


def test_negative_values_are_preserved_and_stay_numeric():
    headers = _register_and_login("export_negative@firm.com")
    metrics = [
        {
            "name": "Net Loss",
            "value": -1_234_567.89,
            "unit": "USD",
            "confidence_score": 0.99,
        }
    ]
    audit = _custom_audit("export_negative@firm.com", metrics, ticker="LOSSCO")
    _approve_model_audit(headers, audit)

    res = client.get(f"/api/audit/{audit.id}/export/csv", headers=headers)
    rows = _csv_rows(res)
    assert rows[0]["Approved Value"] == "-1234567.89"
    assert float(rows[0]["Approved Value"]) < 0
    # The minus sign is a real sign, not an escaped text cell.
    assert not rows[0]["Approved Value"].startswith("'")


def test_csv_formula_injection_is_neutralised():
    headers = _register_and_login("export_injection@firm.com")
    metrics = [
        {
            "name": '=HYPERLINK("http://example.invalid","click")',
            "value": 10.0,
            "unit": "@SUM(A1:A2)",
            "confidence_score": 0.99,
        },
        {
            "name": "+cmd|' /C calc'!A0",
            "value": 20.0,
            "unit": "-2+3",
            "confidence_score": 0.99,
        },
    ]
    audit = _custom_audit("export_injection@firm.com", metrics, ticker="INJECT")
    _approve_model_audit(headers, audit)

    res = client.get(f"/api/audit/{audit.id}/export/csv", headers=headers)
    rows = _csv_rows(res)
    names = [row["Metric Name"] for row in rows]
    units = [row["Unit / Currency"] for row in rows]

    assert names[0].startswith("'=")
    assert names[1].startswith("'+")
    assert units[0].startswith("'@")
    assert units[1].startswith("'-")
    for cell in names + units:
        assert not cell.startswith(("=", "+", "@"))


def test_sanitize_csv_text_unit_behaviour():
    assert sanitize_csv_text(None) == ""
    assert sanitize_csv_text("Revenue") == "Revenue"
    assert sanitize_csv_text("=1+1") == "'=1+1"
    assert sanitize_csv_text("-1+1") == "'-1+1"
    assert sanitize_csv_text("@cmd") == "'@cmd"
    assert sanitize_csv_text("line\r\nbreak") == "line  break"


def test_format_amount_keeps_precision_and_signs():
    assert format_amount(383_285_000_000.0) == "383,285,000,000.00"
    assert format_amount(-96_995_000_000.0) == "-96,995,000,000.00"
    assert format_amount(6.13) == "6.13"
    assert format_amount(None) == "-"


# ---------------------------------------------------------------------------
# Read-only guarantee
# ---------------------------------------------------------------------------


def test_export_does_not_modify_audit_metrics_or_trail():
    headers = _register_and_login("export_readonly@firm.com")
    audit = _create_audit(headers, ticker="AAPL")
    _review(headers, audit["id"], "APPROVE", _approve_every_metric(audit))

    before = client.get(f"/api/audit/{audit['id']}", headers=headers).json()

    for path in ("export/pdf", "export/csv"):
        assert client.get(f"/api/audit/{audit['id']}/{path}", headers=headers).status_code == 200

    after = client.get(f"/api/audit/{audit['id']}", headers=headers).json()

    assert after["status"] == before["status"]
    assert after["requires_human_review"] is False
    assert len(after["logs"]) == len(before["logs"])
    assert [log["action"] for log in after["logs"]] == [
        log["action"] for log in before["logs"]
    ]
    assert [(m["name"], m["value"], m["original_value"], m["status"]) for m in after["metrics"]] == [
        (m["name"], m["value"], m["original_value"], m["status"]) for m in before["metrics"]
    ]
