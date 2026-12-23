from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.dependencies import get_database_health
from app.core.errors import error_response
from app.db.database import DatabaseHealthChecker, DatabaseUnavailableError

router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/live", response_model=HealthResponse)
def live() -> HealthResponse:
    """Process liveness. Does not touch the database."""
    return HealthResponse(status="ok")


@router.get(
    "/ready",
    response_model=HealthResponse,
    responses={503: {"description": "Database is not configured or unavailable."}},
)
def ready(
    request: Request,
    checker: Annotated[DatabaseHealthChecker, Depends(get_database_health)],
) -> HealthResponse | JSONResponse:
    """Readiness. Verifies a real database connection."""
    try:
        checker.check()
    except DatabaseUnavailableError:
        return error_response(
            request,
            status_code=503,
            code="database_unavailable",
            message="The database is not available.",
        )
    return HealthResponse(status="ready")
