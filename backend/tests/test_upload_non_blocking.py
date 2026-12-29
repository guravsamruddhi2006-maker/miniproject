"""
Regression test for PDF upload processing off the asyncio event loop.

Parsing a filing PDF calls synchronous CPU work, SQLite, and SEC HTTP. If that
work runs directly inside the ``async def`` upload endpoint it freezes the
event loop for the duration of the upload. On Windows this also left pending
Proactor accepts to fail with ``WinError 64`` after a long upload, after which
the server stopped answering. The endpoint must delegate the synchronous
pipeline to a worker thread.
"""
import asyncio
import threading
import uuid

import httpx
from fastapi.testclient import TestClient

from app.api import audit as audit_api
from app.main import app


PASSWORD = "Password123!"


def _auth_headers():
    client = TestClient(app)
    email = f"upload-nonblocking-{uuid.uuid4().hex[:10]}@test.local"
    register = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "Nonblocking Upload Auditor",
        },
    )
    assert register.status_code == 201, register.text
    login = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_pdf_upload_processing_runs_off_the_event_loop(monkeypatch):
    headers = _auth_headers()
    observed_threads = []

    def fake_process_pdf_document_audit(**kwargs):
        observed_threads.append(threading.get_ident())
        raise ValueError("expected test failure after recording worker thread")

    monkeypatch.setattr(
        audit_api, "process_pdf_document_audit", fake_process_pdf_document_audit
    )

    async def scenario():
        event_loop_thread = threading.get_ident()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            response = await async_client.post(
                "/api/audit/upload-pdf",
                files={"file": ("filing.pdf", b"%PDF-1.4 test", "application/pdf")},
                data={"filing_type": "10-K"},
                headers=headers,
            )
        return event_loop_thread, response

    event_loop_thread, response = asyncio.run(scenario())

    assert response.status_code == 400, response.text
    assert observed_threads, "upload pipeline was never invoked"
    assert observed_threads[0] != event_loop_thread, (
        "PDF upload processing ran on the event-loop thread and would block "
        "health checks and incoming connections during long uploads"
    )
