"""
Phase 6 tests: mandatory human review, auditable corrections, and identity.

Covered:
 1. Every intake pathway (Direct EDGAR and PDF) starts PENDING_REVIEW.
 2. The intake log is AUDIT_PENDING_REVIEW, never AUDIT_AUTO_APPROVED.
 3. A clean, fully reconciled filing is still not auto-approved.
 4. Approval records the reviewer, timestamp, and final status.
 5. Rejection requires a written reason.
 6. Corrections require a reason; value edits are persisted immediately.
 7. Corrected values must be finite numbers.
 8. The originally extracted value is preserved across repeated corrections.
 9. Repeated corrections append to the immutable trail without overwriting it.
10. Terminal audits cannot be reviewed or modified again.
11. Unknown metric names are rejected.
12. Owners and privileged reviewers only; unauthenticated users are refused.
13. Correction logs carry SEC value and variance before/after when available.
14. Document identity (company, CIK, ticker, year, period, currency, scale)
    comes from the document and SEC enrichment is labelled separately.
15. An unknown document is never substituted with a known ticker.
16. Full-text identity is persisted with the document.
"""
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.core.security import hash_password
from app.database import UserRepository, get_db_connection
from app.main import app

client = TestClient(app)
PASSWORD = "Password123!"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_pdf(lines):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    y = 760
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 20
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _register_and_login(prefix="phase6"):
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"
    register = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "Phase 6 Reviewer",
        },
    )
    assert register.status_code == 201, register.text
    login = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200, me.text
    return {"Authorization": f"Bearer {token}"}, me.json()


def _provision_and_login(prefix, role):
    """Simulates trusted out-of-band role provisioning."""
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"
    if UserRepository.get_by_email(email) is None:
        UserRepository.create(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name=f"Phase 6 {role}",
            role=role,
        )
    login = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_audit(headers, ticker="MSFT", year=2023):
    response = client.post(
        "/api/audit/create",
        json={"ticker": ticker, "year": year, "filing_type": "10-K"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _upload(lines, headers, filename="phase6-filing.pdf"):
    response = client.post(
        "/api/audit/upload-pdf",
        files={"file": (filename, _make_pdf(lines), "application/pdf")},
        data={"filing_type": "10-K"},
        headers=headers,
    )
    return response


def _metric(audit, name):
    return next(metric for metric in audit["metrics"] if metric["name"] == name)


def _logs(headers, audit_id):
    response = client.get(f"/api/audit/{audit_id}/logs", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _approve_all(headers, audit, comments="Reviewed and approved."):
    updates = [
        {"metric_name": metric["name"], "decision": "APPROVE"}
        for metric in audit["metrics"]
    ]
    return client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": updates,
            "comments": comments,
        },
        headers=headers,
    )


APPLE_PDF_LINES = [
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

LABELLED_PDF_LINES = [
    "MICROSOFT CORPORATION",
    "Legal company name Microsoft Corporation",
    "Ticker symbol MSFT",
    "SEC CIK 0000789019",
    "Fiscal year FY2025",
    "Fiscal year end / balance sheet date June 30, 2025",
    "Reporting currency USD",
    "Presentation unit USD millions",
    "Amounts in millions",
    "Total Revenue: $281,724",
    "Net Income: $101,832",
    "Operating Cash Flow: $136,162",
    "Total Assets: $619,003",
    "Total Liabilities: $275,524",
    "Shareholders' Equity: $343,479",
    "Cash and Cash Equivalents: $30,242",
    "Gross Profit: $193,893",
]

UNKNOWN_PDF_LINES = [
    "NORTHSTAR COMPONENTS LTD.",
    "Reporting period: Year ended December 31, 2025",
    "Entity ID: NSC-TEST-025",
    "Currency: USD",
    "Total net sales: $12,500,000",
    "Net income: $1,500,000",
    "Total assets: $8,500,000",
    "Total liabilities: $4,500,000",
    "Total stockholders' equity: $4,000,000",
    "Cash and cash equivalents: $1,200,000",
    "Gross profit: $5,250,000",
    "Operating income: $2,150,000",
    "Cash generated by operating activities: $1,800,000",
]


# ---------------------------------------------------------------------------
# 1-3. Intake never auto-approves
# ---------------------------------------------------------------------------


def test_direct_intake_starts_pending_with_honest_log():
    headers, _ = _register_and_login("phase6-direct")
    audit = _create_audit(headers, ticker="MSFT")

    assert audit["status"] == "PENDING_REVIEW"
    assert audit["requires_human_review"] is True
    actions = [log["action"] for log in audit["logs"]]
    assert actions[0] == "AUDIT_PENDING_REVIEW"
    assert "AUDIT_AUTO_APPROVED" not in actions
    assert "AUDIT_PAUSED_FOR_REVIEW" not in actions


def test_pdf_intake_starts_pending_with_honest_log():
    headers, _ = _register_and_login("phase6-pdf")
    response = _upload(APPLE_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()

    assert audit["status"] == "PENDING_REVIEW"
    assert audit["requires_human_review"] is True
    actions = [log["action"] for log in audit["logs"]]
    assert actions[0] == "AUDIT_PENDING_REVIEW"
    assert "AUDIT_AUTO_APPROVED" not in actions


def test_perfect_sec_reconciliation_does_not_auto_approve():
    headers, _ = _register_and_login("phase6-reconciled")
    response = _upload(APPLE_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()

    report = client.get(
        f"/api/audit/{audit['id']}/xbrl-reconciliation", headers=headers
    )
    assert report.status_code == 200, report.text
    report = report.json()

    # The filing is genuinely reconciled, yet it is still awaiting a human.
    if report["comparison_status"] == "AVAILABLE":
        assert report["overall_accuracy_percentage"] is not None
    assert audit["status"] == "PENDING_REVIEW"
    assert audit["requires_human_review"] is True


# ---------------------------------------------------------------------------
# 4-5. Final human decisions
# ---------------------------------------------------------------------------


def test_approval_records_reviewer_and_final_state():
    headers, me = _register_and_login("phase6-approve")
    audit = _create_audit(headers)

    response = _approve_all(headers, audit, comments="Signed off by auditor.")
    assert response.status_code == 200, response.text
    updated = response.json()

    assert updated["status"] == "APPROVED"
    assert updated["requires_human_review"] is False
    assert updated["reviewer_id"] == me["id"]
    assert updated["reviewed_at"]
    assert all(metric["status"] == "APPROVED" for metric in updated["metrics"])

    logs = _logs(headers, audit["id"])
    assert "AUDIT_APPROVED" in [log["action"] for log in logs]
    approved_log = next(log for log in logs if log["action"] == "AUDIT_APPROVED")
    assert approved_log["reviewer_email"] == me["email"]
    assert approved_log["comments"] == "Signed off by auditor."


def test_rejection_requires_a_reason():
    headers, _ = _register_and_login("phase6-reject-reason")
    audit = _create_audit(headers)

    missing = client.post(
        f"/api/audit/{audit['id']}/review",
        json={"overall_decision": "REJECT", "metric_updates": [], "comments": "  "},
        headers=headers,
    )
    assert missing.status_code == 400, missing.text
    assert "reason" in missing.json()["detail"].lower()

    unchanged = client.get(f"/api/audit/{audit['id']}", headers=headers).json()
    assert unchanged["status"] == "PENDING_REVIEW"
    assert not any(
        log["action"] == "AUDIT_REJECTED" for log in unchanged["logs"]
    )

    rejected = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "REJECT",
            "metric_updates": [],
            "comments": "Revenue line does not match the filed statement.",
        },
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    updated = rejected.json()
    assert updated["status"] == "REJECTED"
    assert updated["requires_human_review"] is False
    assert "AUDIT_REJECTED" in [log["action"] for log in updated["logs"]]


# ---------------------------------------------------------------------------
# 6-9. Corrections and the append-only trail
# ---------------------------------------------------------------------------


def test_save_corrections_persists_value_and_keeps_pending():
    headers, me = _register_and_login("phase6-save")
    audit = _create_audit(headers)
    net_income = _metric(audit, "Net Income")
    original = net_income["value"]
    corrected = original + 1_000_000.0

    response = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": corrected,
                    "reviewer_notes": "Tied to footnote 12.",
                }
            ],
            "comments": "Correction staged for final approval.",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    updated = response.json()

    assert updated["status"] == "PENDING_REVIEW"
    assert updated["requires_human_review"] is True
    # Corrections alone never assign the final reviewer timestamp.
    assert updated["reviewed_at"] is None
    assert updated["reviewer_id"] is None

    saved = _metric(updated, "Net Income")
    assert saved["value"] == corrected
    assert saved["original_value"] == original
    assert saved["status"] == "MANUALLY_EDITED"
    assert saved["validation_notes"] == "Tied to footnote 12."

    logs = _logs(headers, audit["id"])
    correction = next(log for log in logs if log["action"] == "METRIC_CORRECTED")
    assert correction["previous_value"] == original
    assert correction["new_value"] == corrected
    assert correction["reviewer_id"] == me["id"]
    assert correction["reviewer_email"] == me["email"]
    assert correction["created_at"]
    assert "AUDIT_CORRECTIONS_SAVED" in [log["action"] for log in logs]
    assert "AUDIT_APPROVED" not in [log["action"] for log in logs]


def test_correction_requires_reason_and_finite_value():
    headers, _ = _register_and_login("phase6-correction-validation")
    audit = _create_audit(headers)
    original = _metric(audit, "Net Income")["value"]

    no_reason = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 5.0,
                }
            ],
        },
        headers=headers,
    )
    assert no_reason.status_code == 400, no_reason.text
    assert "reason" in no_reason.json()["detail"].lower()

    nan_value = client.post(
        f"/api/audit/{audit['id']}/review",
        content=(
            '{"overall_decision":"SAVE","metric_updates":['
            '{"metric_name":"Net Income","decision":"EDIT",'
            '"corrected_value":NaN,"reviewer_notes":"Invalid NaN attempt."}]}'
        ),
        headers={**headers, "Content-Type": "application/json"},
    )
    assert nan_value.status_code == 422, nan_value.text

    unchanged = client.get(f"/api/audit/{audit['id']}", headers=headers).json()
    assert _metric(unchanged, "Net Income")["value"] == original
    assert not any(
        log["action"] == "METRIC_CORRECTED" for log in unchanged["logs"]
    )


def test_repeated_corrections_preserve_original_and_append_history():
    headers, _ = _register_and_login("phase6-repeat")
    audit = _create_audit(headers)
    original = _metric(audit, "Net Income")["value"]

    first = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 1.0,
                    "reviewer_notes": "First correction.",
                }
            ],
        },
        headers=headers,
    )
    assert first.status_code == 200, first.text
    first_log_ids = {log["id"] for log in _logs(headers, audit["id"])}

    second = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 2.0,
                    "reviewer_notes": "Second correction.",
                }
            ],
        },
        headers=headers,
    )
    assert second.status_code == 200, second.text

    metric = _metric(second.json(), "Net Income")
    assert metric["value"] == original + 2.0
    assert metric["original_value"] == original

    logs = _logs(headers, audit["id"])
    assert first_log_ids.issubset({log["id"] for log in logs})
    corrections = [
        log for log in logs if log["action"] == "METRIC_CORRECTED"
    ]
    assert len(corrections) == 2
    assert corrections[0]["new_value"] == original + 1.0
    assert corrections[0]["previous_value"] == original
    assert corrections[1]["new_value"] == original + 2.0
    assert corrections[1]["previous_value"] == original + 1.0


def test_correction_log_records_sec_value_and_variance_when_available():
    headers, _ = _register_and_login("phase6-sec-context")
    audit = _create_audit(headers, ticker="MSFT")

    report = client.get(
        f"/api/audit/{audit['id']}/xbrl-reconciliation", headers=headers
    ).json()
    if report.get("comparison_status") != "AVAILABLE":
        pytest.skip("No comparable SEC fact is available for this fixture.")

    response = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Total Revenue",
                    "decision": "EDIT",
                    "corrected_value": 211_915_000_000.0,
                    "reviewer_notes": "Retyped from the income statement.",
                }
            ],
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text

    logs = _logs(headers, audit["id"])
    correction = next(log for log in logs if log["action"] == "METRIC_CORRECTED")
    assert "SEC XBRL value" in correction["comments"]
    assert "variance before correction" in correction["comments"]
    assert "variance after correction" in correction["comments"]


# ---------------------------------------------------------------------------
# 10-12. Terminal state, validation, and authorization
# ---------------------------------------------------------------------------


def test_terminal_audit_cannot_be_reviewed_again():
    headers, _ = _register_and_login("phase6-terminal")
    audit = _create_audit(headers)
    approved = _approve_all(headers, audit)
    assert approved.status_code == 200, approved.text

    logs_before = _logs(headers, audit["id"])
    retry = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": 1.0,
                    "reviewer_notes": "Late change.",
                }
            ],
        },
        headers=headers,
    )
    assert retry.status_code == 409, retry.text
    assert "already" in retry.json()["detail"].lower()

    after = client.get(f"/api/audit/{audit['id']}", headers=headers).json()
    assert after["status"] == "APPROVED"
    assert len(after["logs"]) == len(logs_before)


def test_unknown_metric_name_is_rejected():
    headers, _ = _register_and_login("phase6-unknown-metric")
    audit = _create_audit(headers)

    response = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Imaginary Metric",
                    "decision": "EDIT",
                    "corrected_value": 1.0,
                    "reviewer_notes": "Should not be accepted.",
                }
            ],
        },
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert "unknown metric" in response.json()["detail"].lower()


def test_review_requires_authentication_and_authorization():
    headers, _ = _register_and_login("phase6-owner")
    audit = _create_audit(headers)

    anonymous = TestClient(app).post(
        f"/api/audit/{audit['id']}/review",
        json={"overall_decision": "APPROVE", "metric_updates": []},
    )
    assert anonymous.status_code == 401

    stranger, _ = _register_and_login("phase6-stranger")
    forbidden = client.post(
        f"/api/audit/{audit['id']}/review",
        json={"overall_decision": "APPROVE", "metric_updates": []},
        headers=stranger,
    )
    assert forbidden.status_code == 403

    after = client.get(f"/api/audit/{audit['id']}", headers=headers).json()
    assert after["status"] == "PENDING_REVIEW"


def test_senior_auditor_can_review_another_users_filing():
    owner, _ = _register_and_login("phase6-owner-senior")
    audit = _create_audit(owner)

    senior = _provision_and_login("phase6-senior", "senior_auditor")
    response = _approve_all(senior, audit, comments="Cross-owner approval.")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "APPROVED"


# ---------------------------------------------------------------------------
# 13-16. Identity extraction and persistence
# ---------------------------------------------------------------------------


def test_identity_is_extracted_from_document_and_enrichment_is_labelled():
    headers, _ = _register_and_login("phase6-identity-labelled")
    response = _upload(LABELLED_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()
    identity = audit["document_identity"]

    assert identity["company_name"] == "Microsoft Corporation"
    assert identity["cik"] == "0000789019"
    assert identity["ticker"] == "MSFT"
    assert identity["reporting_year"] == 2025
    assert identity["period_end"] == "2025-06-30"
    assert identity["currency"] == "USD"
    assert identity["scale"] == "millions"
    # Ticker and CIK were printed by the document itself.
    assert identity["ticker_source"] == "DOCUMENT"
    assert identity["cik_source"] == "DOCUMENT"
    assert identity["reference_cik"] == "0000789019"
    assert identity["reference_source"] in {"DOCUMENT_TICKER", "DOCUMENT_CIK"}


def test_company_name_match_labels_sec_enrichment_as_resolved():
    headers, _ = _register_and_login("phase6-identity-enriched")
    response = _upload(APPLE_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    identity = response.json()["document_identity"]

    assert identity["company_name"] == "Apple Inc."
    assert identity["ticker"] is None  # no ticker printed in the PDF
    assert identity["cik"] is None
    assert identity["reporting_year"] == 2023
    assert identity["period_end"] == "2023-09-30"
    assert identity["currency"] == "USD"
    assert identity["scale"] == "millions"
    assert identity["reference_ticker"] == "AAPL"
    assert identity["ticker_source"] == "SEC_RESOLVED"
    assert identity["cik_source"] == "SEC_RESOLVED"


def test_unknown_document_is_never_substituted_with_a_known_ticker():
    headers, _ = _register_and_login("phase6-identity-unknown")
    response = _upload(UNKNOWN_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()
    identity = audit["document_identity"]

    assert identity["company_name"] == "NORTHSTAR COMPONENTS LTD."
    assert identity["entity_id"] == "NSC-TEST-025"
    assert identity["reporting_year"] == 2025
    assert identity["period_end"] == "2025-12-31"
    assert identity["comparison_allowed"] is False
    assert identity["reference_ticker"] is None
    # No default company is injected into the stored ticker or identity.
    assert audit["ticker"] not in {"AAPL", "MSFT", "TSLA", "NVDA"}
    assert identity["ticker"] is None
    assert identity["cik"] is None


def test_full_text_identity_is_persisted_with_the_document():
    headers, _ = _register_and_login("phase6-identity-persist")
    response = _upload(LABELLED_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()

    conn = get_db_connection()
    row = conn.execute(
        "SELECT identity_json FROM documents WHERE id = ?",
        (audit["document_id"],),
    ).fetchone()
    conn.close()

    assert row is not None
    assert row["identity_json"]
    assert "Microsoft Corporation" in row["identity_json"]
    assert "0000789019" in row["identity_json"]


# ---------------------------------------------------------------------------
# 17. Exports carry the document identity and only approved values
# ---------------------------------------------------------------------------


def test_pending_filing_cannot_be_exported():
    headers, _ = _register_and_login("phase6-export-pending")
    audit = _create_audit(headers)

    for path in ("export/pdf", "export/csv"):
        response = client.get(f"/api/audit/{audit['id']}/{path}", headers=headers)
        assert response.status_code == 409, response.text
        assert "not approved" in response.json()["detail"].lower()


def test_approved_pdf_export_uses_document_name_period_and_approved_values():
    headers, _ = _register_and_login("phase6-export-identity")
    response = _upload(UNKNOWN_PDF_LINES, headers)
    assert response.status_code == 201, response.text
    audit = response.json()

    updates = []
    for metric in audit["metrics"]:
        if metric["name"] == "Total Revenue":
            updates.append(
                {"metric_name": metric["name"], "decision": "REJECT"}
            )
        else:
            updates.append(
                {"metric_name": metric["name"], "decision": "APPROVE"}
            )
    approval = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": updates,
            "comments": "Approved with one metric excluded.",
        },
        headers=headers,
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["status"] == "APPROVED"

    export = client.get(
        f"/api/audit/{audit['id']}/export/csv", headers=headers
    )
    assert export.status_code == 200, export.text
    text = export.content.decode("utf-8-sig")

    # The document's own identity is used, not the storage slug or a
    # substituted default company.
    assert "NORTHSTAR COMPONENTS LTD." in text
    assert "December 31, 2025" in text
    # The rejected metric is not exported, even though the filing is approved.
    assert "Total Revenue" not in text
    assert "Net Income" in text
    assert "PARTIALLY_APPROVED" in text
