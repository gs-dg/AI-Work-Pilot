"""Unit tests for auth module (JWT validation, token expiry, demo credentials)."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import jwt
import pytest

from backend.models.auth import LoginRequest, RefreshRequest
from backend.security.auth import (
    JWT_ALGORITHM,
    JWT_SECRET,
    TOKEN_EXPIRE_MINUTES,
    create_access_token,
    create_refresh_token,
    get_current_user,
    login,
    refresh_token,
)


# ---------------------------------------------------------------------------
# 1. Demo credential validation
# ---------------------------------------------------------------------------
class TestLogin:
    """Tests for login with hardcoded demo credentials."""

    def test_login_correct_credentials(self):
        creds = LoginRequest(username="DgUser", password="user1234")
        result = login(creds)
        assert result.access_token
        assert result.refresh_token
        assert result.token_type == "bearer"
        assert result.expires_in == TOKEN_EXPIRE_MINUTES * 60

    def test_login_wrong_username(self):
        creds = LoginRequest(username="wrong-user", password="user1234")
        with pytest.raises(Exception) as exc_info:
            login(creds)
        assert exc_info.value.status_code == 401

    def test_login_wrong_password(self):
        creds = LoginRequest(username="DgUser", password="wrongpassword")
        with pytest.raises(Exception) as exc_info:
            login(creds)
        assert exc_info.value.status_code == 401

    def test_login_wrong_username_and_password(self):
        creds = LoginRequest(username="nobody", password="nope1234")
        with pytest.raises(Exception) as exc_info:
            login(creds)
        assert exc_info.value.status_code == 401


    def test_login_empty_username_rejected(self):
        """Empty username should fail Pydantic validation (min_length=1)."""
        with pytest.raises(Exception):
            LoginRequest(username="", password="user1234")

    def test_login_short_password_rejected(self):
        """Password shorter than 8 chars should fail Pydantic validation."""
        with pytest.raises(Exception):
            LoginRequest(username="DgUser", password="short")


# ---------------------------------------------------------------------------
# 2. JWT token creation
# ---------------------------------------------------------------------------
class TestCreateAccessToken:
    """Tests for create_access_token."""

    def test_returns_string(self):
        token = create_access_token("DgUser", ["user"])
        assert isinstance(token, str)

    def test_token_contains_correct_sub(self):
        token = create_access_token("DgUser", ["user"])
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        assert payload["sub"] == "DgUser"

    def test_token_contains_correct_roles(self):
        token = create_access_token("DgUser", ["user", "admin"])
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        assert payload["roles"] == ["user", "admin"]

    def test_token_has_future_exp(self):
        token = create_access_token("DgUser", ["user"])
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        exp = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
        assert exp > datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 3. Token validation (get_current_user)
# ---------------------------------------------------------------------------
class TestGetCurrentUser:
    """Tests for get_current_user dependency."""

    @pytest.fixture()
    def _make_bearer(self):
        """Helper that returns a mock HTTPAuthorizationCredentials."""
        def _inner(token_str: str):
            mock = MagicMock()
            mock.credentials = token_str
            return mock
        return _inner

    def test_valid_token_returns_user(self, _make_bearer):
        token = create_access_token("DgUser", ["user"])
        user = asyncio.run(get_current_user(token=_make_bearer(token)))
        assert user.user_id == "DgUser"
        assert user.roles == ["user"]

    def test_expired_token_raises_401(self, _make_bearer):
        expired_payload = {
            "sub": "DgUser",
            "roles": ["user"],
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        }
        token = jwt.encode(expired_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        with pytest.raises(Exception) as exc_info:
            asyncio.run(get_current_user(token=_make_bearer(token)))
        assert exc_info.value.status_code == 401

    def test_malformed_token_raises_401(self, _make_bearer):
        with pytest.raises(Exception) as exc_info:
            asyncio.run(get_current_user(token=_make_bearer("not.a.valid.jwt")))
        assert exc_info.value.status_code == 401

    def test_wrong_secret_raises_401(self, _make_bearer):
        payload = {
            "sub": "DgUser",
            "roles": ["user"],
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, "wrong-secret-key", algorithm=JWT_ALGORITHM)
        with pytest.raises(Exception) as exc_info:
            asyncio.run(get_current_user(token=_make_bearer(token)))
        assert exc_info.value.status_code == 401

    def test_token_without_roles_defaults_empty(self, _make_bearer):
        payload = {
            "sub": "DgUser",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        user = asyncio.run(get_current_user(token=_make_bearer(token)))
        assert user.roles == []


# ---------------------------------------------------------------------------
# 4. Refresh token
# ---------------------------------------------------------------------------
class TestRefreshToken:
    """Tests for refresh_token."""

    def test_valid_refresh_returns_new_tokens(self):
        refresh = create_refresh_token("DgUser")
        req = RefreshRequest(refresh_token=refresh)
        result = refresh_token(req)
        assert result.access_token
        assert result.refresh_token
        assert result.token_type == "bearer"

    def test_expired_refresh_raises_401(self):
        payload = {
            "sub": "DgUser",
            "type": "refresh",
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        }
        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        req = RefreshRequest(refresh_token=token)
        with pytest.raises(Exception) as exc_info:
            refresh_token(req)
        assert exc_info.value.status_code == 401

    def test_access_token_used_as_refresh_raises_401(self):
        """Access tokens lack type='refresh', so they should be rejected."""
        access = create_access_token("DgUser", ["user"])
        req = RefreshRequest(refresh_token=access)
        with pytest.raises(Exception) as exc_info:
            refresh_token(req)
        assert exc_info.value.status_code == 401

    def test_invalid_refresh_token_raises_401(self):
        req = RefreshRequest(refresh_token="garbage.token.value")
        with pytest.raises(Exception) as exc_info:
            refresh_token(req)
        assert exc_info.value.status_code == 401
