"""Simulated JWT authentication with hardcoded demo credentials."""

import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer

from backend.models.auth import (
    AuthenticatedUser,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
)

# Hardcoded demo credentials — no real user database
DEMO_USERNAME = "DgUser"
DEMO_PASSWORD = "user1234"

# JWT configuration
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret-key-change-in-production")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60
REFRESH_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days

security = HTTPBearer()


def create_access_token(user_id: str, roles: list[str]) -> str:
    """Create a JWT access token with sub, roles, and exp claims."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "roles": roles,
        "exp": expire,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    """Create a JWT refresh token with sub and exp claims."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=REFRESH_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "type": "refresh",
        "exp": expire,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def login(credentials: LoginRequest) -> TokenResponse:
    """Validate against hardcoded demo credentials and issue JWT tokens."""
    if credentials.username != DEMO_USERNAME or credentials.password != DEMO_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    access_token = create_access_token(credentials.username, ["user"])
    refresh = create_refresh_token(credentials.username)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh,
        token_type="bearer",
        expires_in=TOKEN_EXPIRE_MINUTES * 60,
    )


def refresh_token(request: RefreshRequest) -> TokenResponse:
    """Validate a refresh token and issue new access + refresh tokens."""
    try:
        payload = jwt.decode(
            request.refresh_token, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    user_id = payload["sub"]
    new_access = create_access_token(user_id, ["user"])
    new_refresh = create_refresh_token(user_id)
    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        token_type="bearer",
        expires_in=TOKEN_EXPIRE_MINUTES * 60,
    )


async def get_current_user(
    token=Depends(security),
) -> AuthenticatedUser:
    """FastAPI dependency: decode JWT and return the authenticated user."""
    try:
        payload = jwt.decode(
            token.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        )

    return AuthenticatedUser(
        user_id=payload["sub"],
        roles=payload.get("roles", []),
    )
