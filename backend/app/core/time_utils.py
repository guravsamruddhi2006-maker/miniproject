"""
UTC timestamp helpers for storage and API serialization.

SQLite's ``CURRENT_TIMESTAMP`` and older parts of the application wrote UTC
timestamps without an explicit offset (for example ``2026-12-29 04:44:39``).
Those values represent UTC, but serializing them as naive ISO strings made
JavaScript parse them as the browser's local time.

All timestamps crossing the API boundary must be timezone-aware UTC. Legacy
naive values are therefore interpreted as UTC on read; values with an explicit
offset are converted to UTC. No database migration is required.
"""
from datetime import datetime, timezone
from typing import Any, Optional


def utc_now() -> datetime:
    """Returns the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def parse_utc_timestamp(value: Any) -> Optional[datetime]:
    """
    Parses a stored or serialized timestamp into a timezone-aware UTC datetime.

    ``None``/empty values return ``None``. A naive datetime/string is treated as
    UTC because that is the application's storage contract. An aware datetime
    or string with ``Z``/``+HH:MM`` is converted to UTC.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        # ``datetime.fromisoformat`` accepts ``Z`` from Python 3.11 onwards,
        # but normalizing it here keeps the helper compatible with older
        # runtimes as well.
        if text.endswith(("Z", "z")):
            text = f"{text[:-1]}+00:00"
        parsed = datetime.fromisoformat(text)
    else:
        raise TypeError(f"Unsupported timestamp value type: {type(value).__name__}")

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def ensure_utc(value: Any) -> Optional[datetime]:
    """Alias for :func:`parse_utc_timestamp` used by model constructors."""
    return parse_utc_timestamp(value)


def format_utc_timestamp(value: Optional[datetime]) -> Optional[str]:
    """Serializes a timestamp as an explicit UTC ISO-8601 string."""
    parsed = parse_utc_timestamp(value)
    return parsed.isoformat() if parsed is not None else None
