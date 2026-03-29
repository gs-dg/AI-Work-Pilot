"""Authentication-related data models."""

from pydantic import BaseModel, constr


class LoginRequest(BaseModel):
    username: constr(min_length=1, max_length=100)
    password: constr(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(BaseModel):
    refresh_token: str


class AuthenticatedUser(BaseModel):
    user_id: str
    roles: list[str] = []
