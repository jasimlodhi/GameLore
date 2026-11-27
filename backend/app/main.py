"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uvicorn app.main:app --reload

Interactive API docs are then at http://localhost:8000/docs
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.config import get_settings


def create_app() -> FastAPI:
    """Build the app. A factory function makes testing with custom settings easy."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper())

    app = FastAPI(title=settings.app_name, version=settings.app_version)

    # CORS: browsers block a page on one origin (localhost:5173) from calling an
    # API on another (localhost:8000) unless the API explicitly allows it.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # Every route lives under /api so the frontend and a reverse proxy can
    # route by path prefix later (useful on AWS behind CloudFront or a load balancer).
    app.include_router(health.router, prefix="/api")
    return app


app = create_app()
