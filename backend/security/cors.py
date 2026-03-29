"""CORS middleware configuration."""

import os

from fastapi.middleware.cors import CORSMiddleware

CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "http://localhost:5173")


def setup_cors(app):
    """Add CORS middleware to a FastAPI app, allowing only the configured origin."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[CORS_ORIGIN],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
