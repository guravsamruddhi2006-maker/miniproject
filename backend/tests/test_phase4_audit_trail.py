"""Phase 4 tests: human review, original-value preservation, append-only audit trail."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

PASSWORD = "Password123!"


def _register_and_login(email):
    client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Phase 4 Reviewer"},
    )
    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    return headers, me.json()


def _create_audit(headers, ticker="MSFT", year=2023):
    response = client.post(
        "/api/audit/create",
        json={"ticker": ticker, "year": year, "filing_type": "10-K"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _metric(audit, name):
    return next(m for m in audit["metrics"] if m["name"] == name)


def _logs(headers, audit_id):
    response = client.get(f"/api/audit/{audit_id}/logs", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_review_preserves_original_value_and_records_reviewer():
    headers, me = _register_and_login("phase4_trail_owner@firm.com")
    audit = _create_audit(headers)
    net_income = _metric(audit, "Net Income")
    original = net_income["value"]

    assert net_income["original_value"] == original
    assert net_income["status"] == "AUTO_VERIFIED"

    response = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 1_000_000.0,
                    "reviewer_notes": "Adjusted against footnote 12",
                }
            ],
            "comments": "Approved after correction.",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    updated = response.json()

    corrected = _metric(updated, "Net Income")
    assert corrected["value"] == original + 1_000_000.0
    assert corrected["original_value"] == original
    assert corrected["status"] == "MANUALLY_EDITED"
    assert updated["status"] == "APPROVED"
    assert updated["requires_human_review"] is False
    assert updated["reviewer_id"] == me["id"]

    logs = _logs(headers, audit["id"])
    correction_logs = [log for log in logs if log["action"] == "METRIC_CORRECTED"]
    assert len(correction_logs) == 1
    correction = correction_logs[0]
    assert correction["metric_name"] == "Net Income"
    assert correction["previous_value"] == original
    assert correction["new_value"] == original + 1_000_000.0
    assert correction["reviewer_id"] == me["id"]
    assert correction["reviewer_email"] == me["email"]
    assert correction["created_at"]


def test_repeated_reviews_append_and_never_overwrite_history():
    headers, _me = _register_and_login("phase4_trail_repeat@firm.com")
    audit = _create_audit(headers)
    original = _metric(audit, "Net Income")["value"]

    first = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            # Saving corrections keeps the filing in PENDING_REVIEW. The audit
            # is finalised by the second review.
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 1.0,
                    "reviewer_notes": "First correction",
                }
            ],
        },
        headers=headers,
    )
    assert first.status_code == 200
    assert first.json()["status"] == "PENDING_REVIEW"
    logs_after_first = _logs(headers, audit["id"])
    first_log_ids = {log["id"] for log in logs_after_first}

    second = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": original + 2.0,
                    "reviewer_notes": "Second correction",
                }
            ],
        },
        headers=headers,
    )
    assert second.status_code == 200
    corrected = _metric(second.json(), "Net Income")
    assert corrected["value"] == original + 2.0
    # The first extracted value is still the original, not the first correction.
    assert corrected["original_value"] == original

    logs_after_second = _logs(headers, audit["id"])
    assert len(logs_after_second) > len(logs_after_first)
    assert first_log_ids.issubset({log["id"] for log in logs_after_second})
    corrections = [
        log for log in logs_after_second if log["action"] == "METRIC_CORRECTED"
    ]
    assert len(corrections) == 2
    assert corrections[0]["new_value"] == original + 1.0
    assert corrections[1]["new_value"] == original + 2.0


def test_rejection_is_recorded_for_audit_and_metric():
    headers, me = _register_and_login("phase4_trail_reject@firm.com")
    audit = _create_audit(headers, ticker="AAPL", year=2023)

    response = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "REJECT",
            "metric_updates": [
                {
                    "metric_name": "Total Revenue",
                    "decision": "REJECT",
                    "reviewer_notes": "Revenue line does not match the filing.",
                }
            ],
            "comments": "Rejected due to extraction discrepancy.",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "REJECTED"

    actions = [log["action"] for log in _logs(headers, audit["id"])]
    assert "METRIC_REJECTED" in actions
    assert "AUDIT_REJECTED" in actions


def test_other_users_cannot_read_or_review_a_filing():
    owner_headers, _owner = _register_and_login("phase4_trail_owner2@firm.com")
    audit = _create_audit(owner_headers)

    stranger_headers, _stranger = _register_and_login("phase4_trail_stranger@firm.com")

    read = client.get(f"/api/audit/{audit['id']}", headers=stranger_headers)
    assert read.status_code == 403

    logs = client.get(f"/api/audit/{audit['id']}/logs", headers=stranger_headers)
    assert logs.status_code == 403

    review = client.post(
        f"/api/audit/{audit['id']}/review",
        json={"overall_decision": "APPROVE", "metric_updates": []},
        headers=stranger_headers,
    )
    assert review.status_code == 403
