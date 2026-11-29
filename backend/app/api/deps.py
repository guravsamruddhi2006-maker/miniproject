"""
FastAPI dependency injection utilities.
Validates real JWT tokens against SQLite UserRepository.
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.core.security import decode_access_token
from app.database import UserRepository
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    """
    Decodes the JWT token and fetches the User from SQLite.

    Requests without a token, with an invalid/expired token, or whose account
    no longer exists are rejected. There is intentionally no anonymous or demo
    fallback: every protected endpoint must be backed by a real signed-in user.
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise credentials_error

    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise credentials_error

    user = UserRepository.get_by_email(payload["sub"])
    if not user:
        raise credentials_error

    return user


ROLE_HIERARCHY = {
    "auditor": 1,
    "senior_auditor": 2,
    "admin": 3,
}


def has_min_role(user: User, required_role: str) -> bool:
    """
    Returns True when ``user`` has at least the requested role.

    Unknown roles are treated as having no privileges. Unknown required roles
    are treated as unreachable so a typo cannot silently grant access.
    """
    user_level = ROLE_HIERARCHY.get(user.role, 0)
    required_level = ROLE_HIERARCHY.get(required_role, 99)
    return user_level >= required_level


def require_role(required_role: str):
    """
    Dependency factory that enforces specific role permissions.
    Hierarchy: admin > senior_auditor > auditor.
    """
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if not has_min_role(current_user, required_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Requires '{required_role}' role or higher.",
            )
        return current_user

    return role_checker

