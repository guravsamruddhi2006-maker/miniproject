"""
Pytest configuration for the Phase 2 backend suite.

The application reads ``DATABASE_PATH`` once, when ``app.core.config`` is
imported. This conftest is loaded before any test module, so setting the
environment variable here guarantees that every test runs against a throwaway
SQLite database instead of the developer's ``backend/auditor.db``.

The temporary directory is removed when the test session finishes.
"""
import os
import shutil
import tempfile
from pathlib import Path

import pytest

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="ffa-phase2-tests-"))
_TEST_DB = _TEST_ROOT / "test_auditor.db"
_TEST_UPLOADS = _TEST_ROOT / "uploads"

# Must happen before any test module imports app.core.config / app.database.
os.environ["DATABASE_PATH"] = str(_TEST_DB)
os.environ["UPLOAD_DIR"] = str(_TEST_UPLOADS)
os.environ["FFA_TEST_ROOT"] = str(_TEST_ROOT)
os.environ.setdefault("SECRET_KEY", "phase2-test-secret-key-not-for-production")
# Keep SEC failure tests fast and deterministic: no retry sleeps in the suite.
os.environ.setdefault("SEC_MAX_ATTEMPTS", "1")
os.environ.setdefault("SEC_RETRY_BACKOFF_SECONDS", "0")


@pytest.fixture(autouse=True)
def _offline_sec_by_default(monkeypatch, request):
    """
    Keeps the automated suite deterministic and offline.

    Every XBRL test that exercises live retrieval installs its own mocked
    ``httpx.Client`` (or patches the payload fetchers), which overrides this
    default. Tests that do not mock SEC intentionally exercise the documented
    offline/curated fallback instead of contacting data.sec.gov. A genuine live
    integration check lives in ``test_sec_live_integration.py``, is marked
    ``live_sec``, and is gated behind ``RUN_LIVE_SEC_TESTS=1``.
    """
    from app.services import xbrl_service

    xbrl_service.clear_sec_facts_cache()

    # Live integration tests explicitly opt out of the offline network block.
    is_live_test = request.node.get_closest_marker("live_sec") is not None

    class _OfflineClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            raise xbrl_service.httpx.RequestError(
                "Network access disabled in automated tests", request=None
            )

    if not is_live_test:
        monkeypatch.setattr(xbrl_service.httpx, "Client", _OfflineClient)
    yield
    xbrl_service.clear_sec_facts_cache()


def pytest_sessionfinish(session, exitstatus):
    """Delete the isolated database, uploads, and any journal files."""
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)
