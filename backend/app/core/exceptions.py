"""Central error responses. Unexpected failures are logged and not echoed to clients."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Expected application failure with a stable client-facing code."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "app_error") -> None:
        self.message = message
        self.status_code = status_code
        self.code = code
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        route = request.scope.get("route")
        logger.info(
            "Application error response",
            extra={
                "event": "application_error",
                "method": request.method,
                "route": getattr(route, "path", "<unmatched>"),
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.code, "message": exc.message},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        route = request.scope.get("route")
        error_code = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        logger.info(
            "HTTP error response",
            extra={
                "event": "http_error",
                "method": request.method,
                "route": getattr(route, "path", "<unmatched>"),
                "status_code": exc.status_code,
                "error_code": error_code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": error_code, "message": message},
            headers=exc.headers,
        )

    @app.exception_handler(PyMongoError)
    async def handle_database_error(request: Request, exc: PyMongoError) -> JSONResponse:
        route = request.scope.get("route")
        logger.error(
            "Database operation failed",
            extra={
                "event": "database_operation_failed",
                "method": request.method,
                "route": getattr(route, "path", "<unmatched>"),
                "status_code": 503,
                "error_code": "database_unavailable",
                "exception_type": type(exc).__name__,
            },
        )
        return JSONResponse(
            status_code=503,
            content={
                "error": "database_unavailable",
                "message": "Database service is temporarily unavailable",
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(error.get("loc", [])), "msg": error.get("msg"), "type": error.get("type")}
            for error in exc.errors()
        ]
        route = request.scope.get("route")
        logger.info(
            "Request validation failed",
            extra={
                "event": "request_validation_failed",
                "method": request.method,
                "route": getattr(route, "path", "<unmatched>"),
                "status_code": 422,
                "error_code": "validation_error",
            },
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": "validation_error",
                "message": "Request validation failed",
                "details": details,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        route = request.scope.get("route")
        logger.error(
            "Unhandled application error",
            extra={
                "event": "unhandled_error",
                "method": request.method,
                "route": getattr(route, "path", "<unmatched>"),
                "status_code": 500,
                "error_code": "internal_error",
                "exception_type": type(exc).__name__,
            },
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_error",
                "message": "An unexpected error occurred",
            },
        )
