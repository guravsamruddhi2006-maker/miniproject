"""
Authentication API endpoints with real SQLite persistence and JWT token generation.
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from app.api.deps import get_current_user, require_role
from app.core.security import create_access_token, hash_password, verify_password
from app.database import UserRepository
from app.models.user import User
from app.schemas.user import (
    AdminUserCreate,
    Token,
    UserCreate,
    UserLogin,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

# Role assigned to every account created through public registration.
DEFAULT_ROLE = "auditor"


def _provision_user(
    email: str,
    password: str,
    full_name: Optional[str],
    role: str,
) -> User:
    """
    Creates a user record after checking for a duplicate email.

    Callers decide which role is allowed. Public registration always passes
    ``DEFAULT_ROLE``; the admin endpoint passes an explicitly validated role.
    """
    existing_user = UserRepository.get_by_email(email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists.",
        )

    return UserRepository.create(
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name or "Financial Auditor",
        role=role,
    )


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        created_at=user.created_at,
    )


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate):
    """
    Registers a new auditor account in SQLite.

    Public registration cannot choose a role. Any ``role`` value supplied by
    the client is ignored and the account is always created as ``auditor``.
    """
    user = _provision_user(
        email=user_in.email,
        password=user_in.password,
        full_name=user_in.full_name,
        role=DEFAULT_ROLE,
    )
    return _user_response(user)


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user_with_role(
    user_in: AdminUserCreate,
    current_user: User = Depends(require_role("admin")),
):
    """
    Provisions an account with an explicit role. Restricted to administrators.

    This is the authorized path for creating senior auditor or administrator
    accounts. Public registration always creates regular auditors.
    """
    user = _provision_user(
        email=user_in.email,
        password=user_in.password,
        full_name=user_in.full_name,
        role=user_in.role,
    )
    return _user_response(user)


@router.post("/login", response_model=Token)
def login(credentials: UserLogin):
    """
    Authenticates auditor credentials and returns a signed JWT access token.
    """
    user = UserRepository.get_by_email(credentials.email)
    if not user or not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(
        data={"sub": user.email, "user_id": user.id, "role": user.role}
    )

    return Token(access_token=access_token, token_type="bearer")


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """
    Returns the currently logged in auditor profile.
    """
    return _user_response(current_user)
