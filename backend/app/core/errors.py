from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import current_request_id

logger = logging.getLogger(__name__)


class AppError(Exception):
    """A controlled application failure with a safe, client-facing message."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def _request_id(request: Request) -> str:
    from_state = getattr(request.state, "request_id", None)
    if isinstance(from_state, str) and from_state:
        return from_state
    return current_request_id() or "unknown"


def error_payload(
    request: Request,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": _request_id(request),
    }
    if details is not None:
        error["details"] = details
    return {"error": error}


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_payload(request, code, message, details),
        headers=headers,
    )


_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "The request could not be processed."),
    401: ("unauthorized", "Authentication is required."),
    403: ("forbidden", "You are not allowed to perform this action."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "This method is not allowed for the resource."),
    409: ("conflict", "The request conflicts with the current state."),
    413: ("payload_too_large", "The request payload is too large."),
    415: ("unsupported_media_type", "The request media type is not supported."),
    422: ("validation_error", "The request is invalid."),
    429: ("rate_limited", "Too many requests. Try again later."),
}


async def handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        return error_response(request, 500, "internal_error", "An unexpected error occurred.")
    return error_response(
        request,
        exc.status_code,
        exc.code,
        exc.message,
        headers=exc.headers,
    )


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return error_response(request, 422, "validation_error", "The request is invalid.")
    details = [
        {
            "loc": [str(part) for part in error.get("loc", [])],
            "message": str(error.get("msg", "Invalid value.")),
            "type": str(error.get("type", "value_error")),
        }
        for error in exc.errors()
    ]
    return error_response(request, 422, "validation_error", "The request is invalid.", details)


async def handle_http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return error_response(request, 500, "internal_error", "An unexpected error occurred.")
    code, message = _HTTP_ERRORS.get(
        exc.status_code, ("http_error", "The request could not be completed.")
    )
    return error_response(request, exc.status_code, code, message)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = _request_id(request)
    logger.error(
        "Unhandled application error",
        extra={"error_type": type(exc).__name__, "request_id": request_id},
    )
    response = error_response(request, 500, "internal_error", "An unexpected error occurred.")
    # The catch-all handler runs in Starlette's outermost error middleware, after
    # request-scoped middleware has unwound. Set the correlation header here too.
    header_name = getattr(request.app.state, "request_id_header", "X-Request-ID")
    if isinstance(header_name, str):
        response.headers[header_name] = request_id
    return response


def install_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
