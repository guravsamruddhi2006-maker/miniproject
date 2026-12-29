"""
User Model for SQLite persistence.
"""
from datetime import datetime
from typing import Optional
from app.core.time_utils import ensure_utc, utc_now


class User:
    """
    User entity representing an auditor.
    """
    def __init__(
        self,
        id: int,
        email: str,
        hashed_password: str,
        full_name: Optional[str] = None,
        role: str = "auditor",
        created_at: Optional[datetime] = None,
    ):
        self.id = id
        self.email = email
        self.hashed_password = hashed_password
        self.full_name = full_name
        self.role = role
        self.created_at = ensure_utc(created_at) if created_at is not None else utc_now()

    def to_dict(self):
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "created_at": self.created_at,
        }
