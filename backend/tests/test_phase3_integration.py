"""
Phase 3 frontend/backend integration contracts.

These tests drive the real FastAPI application with the same request shapes
the React client sends, and assert the response shapes the components consume.
They also re-check the Phase 2 authorization boundary from the client's point
of view.

Uses the isolated temporary database created by ``backend/tests/conftest.py``.
"""
import uuid

from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.database import UserRepository
from app.main import app

client = TestClient(app)

PASSWORD = "Password123!"

AUDIT_KEYS = {
    "id",
    "ticker",
    "year",
    "filing_type",
    "status",
    "requires_human_review",
    "confidence_overall",
    "xbrl_accuracy",
    "document_id",
    "document_filename",
    "metrics",
    "logs",
    "created_at",
    "reviewed_at",
    "reviewer_id",
}

METRIC_KEYS = {
    "id",
    "name",
    "value",
    "unit",
    "confidence_score",
    "source_snippet",
    "status",
    "validation_notes",
}

XBRL_KEYS = {
    "ticker",
    "year",
    "overall_accuracy_percentage",
    "total_metrics_compared",
    "items",
}


def _email(prefix: str) -> str:
    return f"phase3-{prefix}-{uuid.uuid4().hex[:10]}@test.local"


def _register(email: str, *, role=None):
    payload = {
        "email": email,
        "password": PASSWORD,
        "full_name": "Phase 3 Integration Auditor",
    }
    if role is not None:
        payload["role"] = role
    return client.post("/api/auth/register", json=payload)


def _login(email: str, password: str = PASSWORD):
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _new_auditor_headers(prefix: str = "auditor"):
    email = _email(prefix)
    res = _register(email)
    assert res.status_code == 201, res.text
    return email, _login(email)


def _provision_and_login(role: str):
    """Trusted out-of-band provisioning for a privileged test account."""
    email = _email(role)
    UserRepository.create(
        email=email,
        hashed_password=hash_password(PASSWORD),
        full_name=f"{role} integration user",
        role=role,
    )
    return _login(email)


def _create_audit(headers, ticker="AAPL", year=2023):
    res = client.post(
        "/api/audit/create",
        json={"ticker": ticker, "year": year, "filing_type": "10-K"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


# ---------------------------------------------------------------------------
# Authentication flow
# ---------------------------------------------------------------------------


def test_register_login_and_me_flow():
    email = _email("auth")
    reg = _register(email)

    assert reg.status_code == 201, reg.text
    body = reg.json()
    assert body["email"] == email
    assert body["role"] == "auditor"
    assert "id" in body

    headers = _login(email)
    me = client.get("/api/auth/me", headers=headers)

    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["role"] == "auditor"


def test_public_registration_ignores_client_supplied_admin_role():
    email = _email("escalate")
    reg = _register(email, role="admin")

    assert reg.status_code == 201, reg.text
    assert reg.json()["role"] == "auditor"

    me = client.get("/api/auth/me", headers=_login(email))
    assert me.json()["role"] == "auditor"


def test_invalid_login_returns_401():
    email = _email("badlogin")
    assert _register(email).status_code == 201

    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid email or password."


def test_protected_endpoints_reject_missing_token():
    for path in ("/api/auth/me", "/api/audit/history"):
        res = client.get(path)
        assert res.status_code == 401, (path, res.text)

    res = client.post(
        "/api/audit/create",
        json={"ticker": "AAPL", "year": 2023, "filing_type": "10-K"},
    )
    assert res.status_code == 401


def test_new_user_starts_with_empty_history():
    _, headers = _new_auditor_headers("empty")

    res = client.get("/api/audit/history", headers=headers)

    assert res.status_code == 200
    assert res.json() == []


# ---------------------------------------------------------------------------
# Filing workflow / API contracts
# ---------------------------------------------------------------------------


def test_create_audit_contract_matches_frontend_expectations():
    _, headers = _new_auditor_headers("create")

    audit = _create_audit(headers, ticker="MSFT")

    assert AUDIT_KEYS <= set(audit)
    assert audit["ticker"] == "MSFT"
    assert audit["year"] == 2023
    assert audit["filing_type"] == "10-K"
    assert audit["status"] in {"PENDING_REVIEW", "APPROVED"}
    assert 0.0 <= audit["confidence_overall"] <= 1.0
    assert audit["xbrl_accuracy"] >= 0.0
    assert len(audit["metrics"]) > 0
    assert METRIC_KEYS <= set(audit["metrics"][0])

    history = client.get("/api/audit/history", headers=headers)
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [audit["id"]]


def test_details_logs_and_xbrl_contracts():
    _, headers = _new_auditor_headers("details")
    audit = _create_audit(headers)

    details = client.get(f"/api/audit/{audit['id']}", headers=headers)
    assert details.status_code == 200
    assert AUDIT_KEYS <= set(details.json())

    logs = client.get(f"/api/audit/{audit['id']}/logs", headers=headers)
    assert logs.status_code == 200
    assert len(logs.json()) >= 1
    assert {"action", "created_at"} <= set(logs.json()[0])

    xbrl = client.get(
        f"/api/audit/{audit['id']}/xbrl-reconciliation", headers=headers
    )
    assert xbrl.status_code == 200
    report = xbrl.json()
    assert XBRL_KEYS <= set(report)
    assert report["ticker"] == audit["ticker"]
    if report["items"]:
        assert {
            "metric_name",
            "extracted_value",
            "xbrl_value",
            "difference",
            "percentage_diff",
            "status",
            "verified",
        } <= set(report["items"][0])


def test_review_flow_with_frontend_approve_payload():
    _, headers = _new_auditor_headers("review")
    audit = _create_audit(headers)

    edited_name = audit["metrics"][0]["name"]
    metric_updates = []
    for metric in audit["metrics"]:
        if metric["name"] == edited_name:
            metric_updates.append(
                {
                    "metric_name": metric["name"],
                    "decision": "EDIT",
                    "corrected_value": metric["value"] + 1.0,
                    "reviewer_notes": "Adjusted by the reviewer",
                }
            )
        else:
            # Frontend omits corrected_value for unchanged metrics.
            metric_updates.append(
                {
                    "metric_name": metric["name"],
                    "decision": "APPROVE",
                    "reviewer_notes": "Verified by human reviewer",
                }
            )

    res = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": metric_updates,
            "comments": "Approved from the review console.",
        },
        headers=headers,
    )

    assert res.status_code == 200, res.text
    updated = res.json()
    assert updated["status"] == "APPROVED"
    assert updated["requires_human_review"] is False
    assert updated["reviewer_id"] is not None

    by_name = {m["name"]: m for m in updated["metrics"]}
    assert by_name[edited_name]["status"] == "MANUALLY_EDITED"
    for metric in updated["metrics"]:
        if metric["name"] != edited_name:
            assert metric["status"] == "APPROVED"

    actions = [log["action"] for log in updated["logs"]]
    assert "METRIC_CORRECTED" in actions
    assert "AUDIT_APPROVED" in actions


def test_reject_flow_with_frontend_payload():
    _, headers = _new_auditor_headers("reject")
    audit = _create_audit(headers)

    res = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "REJECT",
            "metric_updates": [],
            "comments": "Filing rejected due to discrepancies.",
        },
        headers=headers,
    )

    assert res.status_code == 200, res.text
    updated = res.json()
    assert updated["status"] == "REJECTED"
    assert "AUDIT_REJECTED" in [log["action"] for log in updated["logs"]]


def test_invalid_review_payload_returns_422():
    _, headers = _new_auditor_headers("invalid")
    audit = _create_audit(headers)

    res = client.post(
        f"/api/audit/{audit['id']}/review",
        json={"overall_decision": "MAYBE", "metric_updates": []},
        headers=headers,
    )

    assert res.status_code == 422
    assert isinstance(res.json()["detail"], list)


# ---------------------------------------------------------------------------
# Authorization boundary as seen by the frontend
# ---------------------------------------------------------------------------


def test_history_scoping_and_cross_owner_denial():
    _, owner_headers = _new_auditor_headers("owner")
    _, other_headers = _new_auditor_headers("other")
    senior_headers = _provision_and_login("senior_auditor")

    owner_audit = _create_audit(owner_headers, ticker="AAPL")
    other_audit = _create_audit(other_headers, ticker="MSFT")

    owner_history = client.get("/api/audit/history", headers=owner_headers)
    assert owner_history.status_code == 200
    owner_ids = [item["id"] for item in owner_history.json()]
    assert owner_audit["id"] in owner_ids
    assert other_audit["id"] not in owner_ids

    denied = client.get(f"/api/audit/{other_audit['id']}", headers=owner_headers)
    assert denied.status_code == 403

    privileged = client.get("/api/audit/history", headers=senior_headers)
    assert privileged.status_code == 200
    privileged_ids = [item["id"] for item in privileged.json()]
    assert owner_audit["id"] in privileged_ids
    assert other_audit["id"] in privileged_ids

    readable = client.get(f"/api/audit/{owner_audit['id']}", headers=senior_headers)
    assert readable.status_code == 200
