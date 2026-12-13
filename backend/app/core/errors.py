"""Application errors and centralised exception handling.

/api/v1 responses use one envelope: {"error": {code, message, details, request_id}}.
Legacy /api routes keep FastAPI's {"detail": ...} shape, which the Streamlit client reads.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)


class AppError(Exception):
    """An expected failure with a stable code that clients can rely on."""

    def __init__(self, code: str, message: str, status: int = 400, details: Any = None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details


class NotFound(AppError):
    def __init__(self, what: str, identifier: Any):
        super().__init__("not_found", f"{what} {identifier} was not found.", 404)


class Conflict(AppError):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(code, message, 409, details)


def error_body(code: str, message: str, details: Any = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": jsonable_encoder(details),
            "request_id": request_id_var.get(),
        }
    }


def _is_v1(request: Request) -> bool:
    return request.url.path.startswith("/api/v1")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return JSONResponse(error_body(exc.code, exc.message, exc.details), exc.status)

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, exc: HTTPException):
        if not _is_v1(request):
            return await http_exception_handler(request, exc)
        codes = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}
        return JSONResponse(
            error_body(codes.get(exc.status_code, "http_error"), str(exc.detail)), exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError):
        if not _is_v1(request):
            return await request_validation_exception_handler(request, exc)
        details = [{"location": list(e["loc"]), "message": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(error_body("validation_error", "The request is not valid.", details), 422)

    @app.exception_handler(OperationalError)
    async def handle_database_down(request: Request, exc: OperationalError):
        logger.error("Database unavailable: %s", exc.orig)
        message = "The database is unavailable."
        if not _is_v1(request):
            return JSONResponse({"detail": message}, 503)
        return JSONResponse(error_body("database_unavailable", message), 503)

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        message = "An unexpected error occurred. See the server log."
        if not _is_v1(request):
            return JSONResponse({"detail": message}, 500)
        return JSONResponse(error_body("internal_error", message), 500)
