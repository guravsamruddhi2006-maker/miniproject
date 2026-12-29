"""
Timezone regression tests for stored and serialized audit timestamps.

Storage remains UTC (SQLite ``CURRENT_TIMESTAMP`` / UTC ISO strings) and no
existing rows are rewritten. API responses are consistently timezone-aware UTC
so clients never misinterpret a naive string as local time.
"""
from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient

from app.core.time_utils import ensure_utc, parse_utc_timestamp, utc_now
from app.database import get_db_connection
from app.main import app
from app.models.audit import AuditLogModel, DocumentModel, FilingAudit
from app.models.user import User
from app.services.report_service import _format_datetime

client = TestClient(app)
PASSWORD = "Password123!"


def _assert_utc_aware(value) -> datetime:
    assert value, "expected a timestamp value"
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, f"timestamp is timezone-naive: {value!r}"
    assert parsed.utcoffset() == timedelta(0), f"timestamp is not UTC: {value!r}"
    return parsed


def _register_login_and_audit(prefix="tz"):
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"
    register = client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Timezone Auditor"},
    )
    assert register.status_code == 201, register.text
    _assert_utc_aware(register.json()["created_at"])

    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    _assert_utc_aware(me.json()["created_at"])

    created = client.post(
        "/api/audit/create",
        json={"ticker": "MSFT", "year": 2023, "filing_type": "10-K"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    audit = created.json()
    _assert_utc_aware(audit["created_at"])
    for log in audit["logs"]:
        _assert_utc_aware(log["created_at"])
    return headers, audit


def test_parse_and_normalize_utc_helpers():
    naive = parse_utc_timestamp("2026-12-29 04:44:39")
    offset = parse_utc_timestamp("2026-12-29T10:14:39+05:30")
    zulu = parse_utc_timestamp("2026-12-29T04:44:39Z")

    assert naive == datetime(2026, 12, 29, 4, 44, 39, tzinfo=timezone.utc)
    assert offset == naive
    assert zulu == naive
    assert naive.isoformat() == "2026-12-29T04:44:39+00:00"
    assert parse_utc_timestamp(None) is None
    assert parse_utc_timestamp("") is None

    assert ensure_utc(datetime(2026, 12, 29, 4, 44, 39)) == naive
    assert ensure_utc(datetime(2026, 12, 29, 10, 14, 39, tzinfo=timezone(timedelta(hours=5, minutes=30)))) == naive
    assert utc_now().utcoffset() == timedelta(0)


def test_model_defaults_are_timezone_aware():
    assert AuditLogModel(id=1, audit_id=1, action="TEST").created_at.utcoffset() == timedelta(0)
    assert DocumentModel(id=1, filename="f.pdf", file_path="/tmp/f.pdf", file_size=1).uploaded_at.utcoffset() == timedelta(0)
    assert FilingAudit(id=1, user_id=1, ticker="MSFT", year=2023).created_at.utcoffset() == timedelta(0)
    assert User(id=1, email="a@test.local", hashed_password="x").created_at.utcoffset() == timedelta(0)


def test_creation_correction_and_approval_timestamps_are_utc_aware():
    headers, audit = _register_login_and_audit("tz-approve")

    # Existing storage convention stays UTC without an offset in the DB column.
    conn = get_db_connection()
    raw_audit_created = conn.execute(
        "SELECT created_at FROM filing_audits WHERE id = ?", (audit["id"],)
    ).fetchone()["created_at"]
    raw_log_created = conn.execute(
        "SELECT created_at FROM audit_logs WHERE audit_id = ? ORDER BY id LIMIT 1",
        (audit["id"],),
    ).fetchone()["created_at"]
    conn.close()
    assert isinstance(raw_audit_created, str)
    assert isinstance(raw_log_created, str)
    assert "+" not in raw_audit_created and "Z" not in raw_audit_created
    assert "+" not in raw_log_created and "Z" not in raw_log_created

    metric = audit["metrics"][0]
    saved = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "SAVE",
            "metric_updates": [
                {
                    "metric_name": metric["name"],
                    "decision": "EDIT",
                    "corrected_value": metric["value"] + 1.0,
                    "reviewer_notes": "Tied to footnote 12.",
                }
            ],
            "comments": "Correction staged.",
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    saved_audit = saved.json()
    assert saved_audit["reviewed_at"] is None
    _assert_utc_aware(saved_audit["created_at"])
    for log in saved_audit["logs"]:
        _assert_utc_aware(log["created_at"])
    assert any(log["action"] == "METRIC_CORRECTED" for log in saved_audit["logs"])
    assert any(log["action"] == "AUDIT_CORRECTIONS_SAVED" for log in saved_audit["logs"])

    approved = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "APPROVE",
            "metric_updates": [
                {"metric_name": metric["name"], "decision": "APPROVE"}
            ],
            "comments": "Signed off.",
        },
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    approved_audit = approved.json()
    _assert_utc_aware(approved_audit["reviewed_at"])
    for log in approved_audit["logs"]:
        _assert_utc_aware(log["created_at"])
    assert any(log["action"] == "AUDIT_APPROVED" for log in approved_audit["logs"])

    details = client.get(f"/api/audit/{audit['id']}", headers=headers)
    assert details.status_code == 200, details.text
    detail_json = details.json()
    _assert_utc_aware(detail_json["created_at"])
    _assert_utc_aware(detail_json["reviewed_at"])
    for log in detail_json["logs"]:
        _assert_utc_aware(log["created_at"])

    logs = client.get(f"/api/audit/{audit['id']}/logs", headers=headers)
    assert logs.status_code == 200, logs.text
    for log in logs.json():
        _assert_utc_aware(log["created_at"])

    history = client.get("/api/audit/history", headers=headers)
    assert history.status_code == 200, history.text
    for item in history.json():
        _assert_utc_aware(item["created_at"])
        if item["reviewed_at"]:
            _assert_utc_aware(item["reviewed_at"])


def test_rejection_timestamps_are_utc_aware():
    headers, audit = _register_login_and_audit("tz-reject")
    rejected = client.post(
        f"/api/audit/{audit['id']}/review",
        json={
            "overall_decision": "REJECT",
            "metric_updates": [],
            "comments": "Revenue line does not match the filing.",
        },
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    updated = rejected.json()
    _assert_utc_aware(updated["reviewed_at"])
    for log in updated["logs"]:
        _assert_utc_aware(log["created_at"])
    assert any(log["action"] == "AUDIT_REJECTED" for log in updated["logs"])


def test_report_datetime_formatting_uses_utc_for_naive_and_aware_values():
    expected = "29 Dec 2026, 04:44 UTC"
    assert _format_datetime("2026-12-29 04:44:39") == expected
    assert _format_datetime("2026-12-29T04:44:39+00:00") == expected
    assert _format_datetime("2026-12-29T10:14:39+05:30") == expected
    assert _format_datetime(None) is None
