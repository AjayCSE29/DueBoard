from __future__ import annotations

from typing import cast

from fastapi import Request

from app.db.database import Database, DatabaseHealthChecker


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_database_health(request: Request) -> DatabaseHealthChecker:
    """Return the app-scoped database checker.

    Tests may override this dependency to make readiness deterministic.
    """
    return cast(DatabaseHealthChecker, request.app.state.database)
