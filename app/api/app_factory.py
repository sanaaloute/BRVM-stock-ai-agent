"""Single FastAPI application factory used by every entry point."""
from __future__ import annotations

from fastapi import FastAPI

from app.api.https import install as install_https
from app.services.lifespan import api_lifespan


def create_app() -> FastAPI:
    app = FastAPI(
        title="BRVM Chat API",
        version="1.0",
        lifespan=api_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install_https(app)

    from app.api.admin import router as admin_router
    from app.api.chat import router as chat_router
    from app.api.mobile import router as mobile_router
    from app.api.mobile_auth import router as mobile_auth_router
    from app.api.payments import router as payments_router
    from app.api.privacy import router as privacy_router

    app.include_router(chat_router)
    app.include_router(mobile_auth_router)
    app.include_router(mobile_router)
    app.include_router(privacy_router)
    app.include_router(admin_router)
    app.include_router(payments_router)
    return app
