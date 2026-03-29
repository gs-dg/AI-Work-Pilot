"""Unit tests for request size limiting middleware."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.security.size_limit import (
    DEFAULT_MAX_BODY_SIZE,
    UPLOAD_MAX_BODY_SIZE,
    RequestSizeLimitMiddleware,
    setup_size_limiting,
)


@pytest.fixture
def app():
    app = FastAPI()
    setup_size_limiting(app)

    @app.post("/api/regular")
    async def regular_endpoint(request: Request):
        return {"status": "ok"}

    @app.post("/api/meetings/upload")
    async def upload_endpoint(request: Request):
        return {"status": "ok"}

    return app


@pytest.fixture
def client(app):
    return TestClient(app)


def test_regular_request_within_limit(client):
    """Regular request under 1MB should pass."""
    data = b"x" * 100
    resp = client.post("/api/regular", content=data)
    assert resp.status_code == 200


def test_regular_request_exceeds_limit(client):
    """Regular request over 1MB should return 413."""
    data = b"x" * (DEFAULT_MAX_BODY_SIZE + 1)
    resp = client.post(
        "/api/regular",
        content=data,
        headers={"content-length": str(len(data))},
    )
    assert resp.status_code == 413
    assert "too large" in resp.json()["detail"].lower()


def test_upload_request_within_limit(client):
    """Upload request under 50MB should pass."""
    data = b"x" * (DEFAULT_MAX_BODY_SIZE + 1)
    resp = client.post(
        "/api/meetings/upload",
        content=data,
        headers={"content-length": str(len(data))},
    )
    assert resp.status_code == 200


def test_upload_request_exceeds_limit(client):
    """Upload request over 50MB should return 413."""
    # We can't send 50MB+ in a test, so just set the header
    resp = client.post(
        "/api/meetings/upload",
        content=b"x",
        headers={"content-length": str(UPLOAD_MAX_BODY_SIZE + 1)},
    )
    assert resp.status_code == 413
    assert "too large" in resp.json()["detail"].lower()


def test_no_content_length_header_passes(client):
    """Request without Content-Length header should pass through."""
    resp = client.post("/api/regular")
    assert resp.status_code == 200


def test_constants():
    """Verify default constant values."""
    assert DEFAULT_MAX_BODY_SIZE == 1 * 1024 * 1024
    assert UPLOAD_MAX_BODY_SIZE == 50 * 1024 * 1024
