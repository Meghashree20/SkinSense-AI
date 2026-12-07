"""FastAPI application factory."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app import __version__
from app.api.routes.health import router as health_router
from app.api.routes.auth import router as auth_router
from app.api.routes.users import router as users_router
from app.api.routes.images import router as images_router
from app.api.routes.analysis import router as analysis_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.ingredients import router as ingredients_router
from app.api.routes.progress import router as progress_router
from app.api.routes.notifications import router as notifications_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestLoggingMiddleware
from app.db.mongo import mongo

logger = logging.getLogger(__name__)
def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "Application starting",
            extra={
                "event": "application_starting",
                "environment": settings.environment,
                "service_version": __version__,
            },
        )
        logger.info("CORS origins configured", extra={"event": "cors_configured"})

        try:
            connected = await mongo.connect()
            if connected:
                try:
                    await mongo.ensure_indexes()
                except Exception as exc:
                    logger.error(
                        "Failed to initialize MongoDB indexes",
                        extra={
                            "event": "mongodb_indexes_failed",
                            "exception_type": type(exc).__name__,
                        },
                    )
                    raise

            yield
        finally:
            await mongo.disconnect()
            logger.info(
                "Application stopped",
                extra={
                    "event": "application_stopped",
                    "environment": settings.environment,
                    "service_version": __version__,
                },
            )


    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        summary="Authenticated acne analysis, skincare guidance, ingredient compatibility, and progress.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )
    register_exception_handlers(app)
    # Include routers
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(images_router)
    app.include_router(analysis_router)
    app.include_router(recommendations_router)
    app.include_router(ingredients_router)
    app.include_router(progress_router)
    app.include_router(notifications_router)
    return app
app = create_app()