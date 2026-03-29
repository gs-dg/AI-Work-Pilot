"""Request size limiting middleware."""

import os

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

MAX_UPLOAD_SIZE_MB = int(os.environ.get("MAX_UPLOAD_SIZE_MB", "50"))

DEFAULT_MAX_BODY_SIZE = 1 * 1024 * 1024  # 1MB for regular requests
UPLOAD_MAX_BODY_SIZE = MAX_UPLOAD_SIZE_MB * 1024 * 1024  # 50MB default for file uploads


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Middleware that enforces request body size limits.

    Upload paths (containing '/upload') get the larger UPLOAD_MAX_BODY_SIZE limit.
    All other paths get the DEFAULT_MAX_BODY_SIZE limit.
    """

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            content_length = int(content_length)
            limit = (
                UPLOAD_MAX_BODY_SIZE
                if "/upload" in request.url.path
                else DEFAULT_MAX_BODY_SIZE
            )
            if content_length > limit:
                max_mb = limit / (1024 * 1024)
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": f"Request body too large. Maximum size is {max_mb:.0f}MB."
                    },
                )
        return await call_next(request)


def setup_size_limiting(app):
    """Add request size limiting middleware to a FastAPI app."""
    app.add_middleware(RequestSizeLimitMiddleware)
