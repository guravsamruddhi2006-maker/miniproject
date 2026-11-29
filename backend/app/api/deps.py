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
