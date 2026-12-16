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


def pytest_sessionfinish(session, exitstatus):
    """Delete the isolated database, uploads, and any journal files."""
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)
