"""
Application configuration settings.

Resolution order for every value (highest priority first):

1. The process environment (this is what Docker, CI and production use).
2. ``<repo>/.env`` and then ``<repo>/backend/.env`` for variables that are still
   missing. Values already present in the environment are never overridden.
3. The safe development defaults defined below.

Relative ``DATABASE_PATH`` / ``UPLOAD_DIR`` values are resolved against the
repository root (``BASE_DIR``), so the same value works no matter which
directory the process was started from.

Secrets are never logged. In production (``APP_ENV=production``) the
development fallback key is rejected instead of silently signing tokens with a
well-known value.
"""
import os
from pathlib import Path
from typing import Optional

# Repository layout: <repo>/backend/app/core/config.py
# parents[0]=core, [1]=app, [2]=backend, [3]=repository root.
BASE_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]

# Clearly-marked development fallback. Never use this in production.
DEFAULT_SECRET_KEY = "financial-filing-auditor-secret-key-hitl-ai-2024"


def _load_env_file(path: Path) -> None:
    """
    Loads simple ``KEY=VALUE`` pairs from ``path`` without overriding variables
    that already exist in the environment.

    Supports blank lines, ``#`` comments, an optional ``export `` prefix, and
    single/double quoted values. Malformed lines are ignored. The parsed values
    are never printed.
    """
    try:
        if not path.is_file():
            return
        raw_text = path.read_text(encoding="utf-8")
    except OSError:
        return

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum():
            continue

        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        # Do not override explicitly supplied environment variables.
        os.environ.setdefault(key, value)


for _env_file in (BASE_DIR / ".env", BACKEND_DIR / ".env"):
    _load_env_file(_env_file)


def _resolve_storage_path(raw_value: Optional[str], default: Path) -> str:
    """
    Resolves a configured storage path to an absolute path.

    Absolute values are kept as-is. Relative values are interpreted against
    the repository root so they do not depend on the current working
    directory.
    """
    value = (raw_value or "").strip()
    if not value:
        return str(default)
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate
    return str(candidate)


ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24))
)  # 24 hours

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

SECRET_KEY = os.getenv("SECRET_KEY", "").strip() or DEFAULT_SECRET_KEY
if IS_PRODUCTION and SECRET_KEY == DEFAULT_SECRET_KEY:
    raise RuntimeError(
        "Refusing to start in production with the development SECRET_KEY. "
        "Set a unique SECRET_KEY through the environment or a local .env file."
    )

# Absolute, CWD-independent storage locations. The defaults point at
# backend/auditor.db and backend/uploads, matching the README.
DATABASE_FILE = _resolve_storage_path(
    os.getenv("DATABASE_PATH"), BACKEND_DIR / "auditor.db"
)
UPLOAD_DIR = _resolve_storage_path(
    os.getenv("UPLOAD_DIR"), BACKEND_DIR / "uploads"
)

MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
MAX_FILE_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024

# CORS Allowed Origins
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
