"""
Phase 2 authorization, registration-security, and test-isolation tests.

Covers:
1. Per-filing ownership for details, logs, XBRL reconciliation, and review.
2. Privileged (senior_auditor/admin) cross-owner review access.
3. Owner-scoped history for regular auditors.
4. Public registration cannot self-assign a privileged role.
5. Administrative account provisioning requires the admin role.
6. Tests run against an isolated temporary SQLite database.
"""
import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import DATABASE_FILE
from app.core.security import decode_access_token, hash_password
from app.database import AuditRepository, UserRepository
from app.main import app


client = TestClient(app)

PASSWORD = "Password123!"


def _register(email, full_name="Phase 2 Auditor", role=None):
    payload = {"email": email, "password": PASSWORD, "full_name": full_name}
    if role is not None:
        payload["role"] = role
    return client.post("/api/auth/register", json=payload)


def _login(email, password=PASSWORD):
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _register_and_login(email, role=None):
    res = _register(email, role=role)
    assert res.status_code == 201, res.text
    return _login(email)


def _provision(email, role):
    """Simulates trusted out-of-band provisioning (seed script / DBA)."""
    if UserRepository.get_by_email(email) is None:
        UserRepository.create(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name=f"{role} test user",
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


def _audit_paths(audit_id):
    return (
        f"/api/audit/{audit_id}",
        f"/api/audit/{audit_id}/logs",
        f"/api/audit/{audit_id}/xbrl-reconciliation",
    )


# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------


def test_owner_can_access_own_audit_details_logs_and_xbrl():
    headers = _register_and_login("owner_access@phase2.test")
    audit = _create_audit(headers)

    for path in _audit_paths(audit["id"]):
        res = client.get(path, headers=headers)
        assert res.status_code == 200, (path, res.text)


def test_other_user_cannot_read_private_audit():
    owner = _register_and_login("owner_private@phase2.test")
    intruder = _register_and_login("intruder_read@phase2.test")
    audit = _create_audit(owner)

    for path in _audit_paths(audit["id"]):
        res = client.get(path, headers=intruder)
        assert res.status_code == 403, (path, res.text)


def test_other_user_cannot_modify_metrics_or_decision():
    owner = _register_and_login("owner_modify@phase2.test")
    intruder = _register_and_login("intruder_modify@phase2.test")
    audit = _create_audit(owner)

    before = client.get(f"/api/audit/{audit['id']}", headers=owner).json()
    res = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "REJECT",
            "metric_updates": [
                {
                    "metric_name": "Net Income",
                    "decision": "EDIT",
                    "corrected_value": 1.0,
                }
            ],
            "comments": "unauthorized review attempt",
        },
        headers=intruder,
    )
    assert res.status_code == 403, res.text

    after = client.get(f"/api/audit/{audit['id']}", headers=owner).json()
    assert after["status"] == before["status"]
    assert {m["name"]: m["value"] for m in after["metrics"]} == {
        m["name"]: m["value"] for m in before["metrics"]
    }


@pytest.mark.parametrize("reviewer_role", ["senior_auditor", "admin"])
def test_privileged_reviewer_can_read_and_review_another_users_audit(reviewer_role):
    owner = _register_and_login(f"owner_privileged_{reviewer_role}@phase2.test")
    reviewer = _provision(f"{reviewer_role}_reviewer@phase2.test", reviewer_role)
    audit = _create_audit(owner)

    read = client.get(f"/api/audit/{audit['id']}", headers=reviewer)
    assert read.status_code == 200, read.text

    res = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": [],
            "comments": f"{reviewer_role} cross-owner review",
        },
        headers=reviewer,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "APPROVED"


def test_history_is_scoped_to_owner_for_regular_auditors():
    alice = _register_and_login("alice_history@phase2.test")
    bob = _register_and_login("bob_history@phase2.test")

    alice_audit = _create_audit(alice, ticker="AAPL", year=2023)
    bob_audit = _create_audit(bob, ticker="MSFT", year=2023)

    alice_history = client.get("/api/audit/history", headers=alice).json()
    bob_history = client.get("/api/audit/history", headers=bob).json()
    assert {a["id"] for a in alice_history} == {alice_audit["id"]}
    assert {a["id"] for a in bob_history} == {bob_audit["id"]}

    senior = _provision("senior_history@phase2.test", "senior_auditor")
    senior_ids = {
        a["id"] for a in client.get("/api/audit/history", headers=senior).json()
    }
    assert {alice_audit["id"], bob_audit["id"]}.issubset(senior_ids)


def test_sample_never_returns_another_users_audit():
    owner = _register_and_login("sample_owner@phase2.test")
    owner_audit = _create_audit(owner)

    other = _register_and_login("sample_other@phase2.test")
    sample = client.get("/api/audit/sample", headers=other)
    assert sample.status_code == 200, sample.text
    assert sample.json()["id"] != owner_audit["id"]

    other_history = client.get("/api/audit/history", headers=other).json()
    assert sample.json()["id"] in {a["id"] for a in other_history}


# ---------------------------------------------------------------------------
# Registration privilege escalation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("attempted_role", ["admin", "senior_auditor", "root"])
def test_public_registration_cannot_choose_a_privileged_role(attempted_role):
    email = f"escalate_{attempted_role}@phase2.test"
    res = _register(email, role=attempted_role)
    assert res.status_code == 201, res.text
    assert res.json()["role"] == "auditor"

    stored = UserRepository.get_by_email(email)
    assert stored is not None
    assert stored.role == "auditor"

    token = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).json()["access_token"]
    assert decode_access_token(token)["role"] == "auditor"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "auditor"


# ---------------------------------------------------------------------------
# Administrative provisioning
# ---------------------------------------------------------------------------


def test_admin_can_provision_a_privileged_account():
    admin = _provision("admin_provisioner@phase2.test", "admin")

    res = client.post(
        "/api/auth/users",
        json={
            "email": "provisioned_senior@phase2.test",
            "password": PASSWORD,
            "full_name": "Provisioned Senior",
            "role": "senior_auditor",
        },
        headers=admin,
    )
    assert res.status_code == 201, res.text
    assert res.json()["role"] == "senior_auditor"

    senior = _login("provisioned_senior@phase2.test")
    me = client.get("/api/auth/me", headers=senior).json()
    assert me["role"] == "senior_auditor"


@pytest.mark.parametrize("caller_role", ["auditor", "senior_auditor"])
def test_non_admin_cannot_provision_accounts(caller_role):
    caller = _provision(f"non_admin_{caller_role}@phase2.test", caller_role)
    email = f"blocked_{caller_role}@phase2.test"

    res = client.post(
        "/api/auth/users",
        json={"email": email, "password": PASSWORD, "role": "admin"},
        headers=caller,
    )
    assert res.status_code == 403, res.text
    assert UserRepository.get_by_email(email) is None


def test_unauthenticated_user_cannot_provision_accounts():
    res = client.post(
        "/api/auth/users",
        json={
            "email": "noauth_provision@phase2.test",
            "password": PASSWORD,
            "role": "admin",
        },
    )
    assert res.status_code == 401
    assert UserRepository.get_by_email("noauth_provision@phase2.test") is None


def test_admin_provisioning_rejects_unknown_roles():
    admin = _provision("admin_role_validation@phase2.test", "admin")

    res = client.post(
        "/api/auth/users",
        json={
            "email": "bad_role@phase2.test",
            "password": PASSWORD,
            "role": "superuser",
        },
        headers=admin,
    )
    assert res.status_code == 422
    assert UserRepository.get_by_email("bad_role@phase2.test") is None


# ---------------------------------------------------------------------------
# Test isolation and persistence
# ---------------------------------------------------------------------------


def test_tests_run_against_an_isolated_temporary_database():
    test_root = os.environ.get("FFA_TEST_ROOT")
    assert test_root, "conftest.py did not configure an isolated test database"
    assert os.path.abspath(DATABASE_FILE).startswith(os.path.abspath(test_root))
    assert os.path.basename(DATABASE_FILE) == "test_auditor.db"


def test_audit_persists_to_isolated_database():
    headers = _register_and_login("persistence_owner@phase2.test")
    me = client.get("/api/auth/me", headers=headers).json()
    audit = _create_audit(headers)

    persisted = AuditRepository.get_audit(audit["id"])
    assert persisted is not None
    assert persisted.user_id == me["id"]
    assert persisted.ticker == "AAPL"
    assert len(persisted.metrics) == len(audit["metrics"])
