"""
User schemas defining request and response contracts for authentication and user accounts.
"""
from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, ConfigDict


class UserBase(BaseModel):
    email: str = Field(..., description="User email address")
    full_name: Optional[str] = None


class UserCreate(UserBase):
    """
    Public registration payload.

    ``role`` is deliberately not part of this schema. Unknown fields are
    ignored (the default Pydantic behaviour), so older clients that still send
    ``role`` are accepted but the value has no effect. Public registration
    always creates an ``auditor`` account.
    """
    model_config = ConfigDict(extra="ignore")

    password: str


class AdminUserCreate(UserBase):
    """Admin-only payload for provisioning an account with an explicit role."""
    password: str
    role: Literal["auditor", "senior_auditor", "admin"] = "auditor"


class UserLogin(BaseModel):
    email: str
    password: str


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str = "auditor"
    created_at: Optional[datetime] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    email: Optional[str] = None
