from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a database URL has not been configured."""


class DatabaseUnavailableError(RuntimeError):
    """Raised when the configured database cannot be reached or queried."""


class DatabaseHealthChecker(Protocol):
    def check(self) -> None: ...


class Database:
    """Lazy SQLAlchemy engine and session factory.

    The engine is not created until first use so liveness checks and unit tests
    can run without a database.
    """

    def __init__(self, database_url: str | None, connect_timeout_seconds: int = 3) -> None:
        self._database_url = database_url
        self._connect_timeout_seconds = connect_timeout_seconds
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None

    @property
    def is_configured(self) -> bool:
        return self._database_url is not None

    def _get_engine(self) -> Engine:
        if self._database_url is None:
            raise DatabaseNotConfiguredError("Database is not configured.")
        if self._engine is None:
            self._engine = create_engine(
                self._database_url,
                pool_pre_ping=True,
                pool_size=1,
                max_overflow=0,
                pool_timeout=self._connect_timeout_seconds,
                connect_args={"connect_timeout": self._connect_timeout_seconds},
            )
        return self._engine

    def session_factory(self) -> sessionmaker[Session]:
        if self._session_factory is None:
            self._session_factory = sessionmaker(
                bind=self._get_engine(),
                autoflush=False,
                expire_on_commit=False,
            )
        return self._session_factory

    @contextmanager
    def session(self) -> Iterator[Session]:
        factory = self.session_factory()
        session = factory()
        try:
            yield session
        finally:
            session.close()

    def check(self) -> None:
        """Run a minimal query. Raises DatabaseUnavailableError on any failure."""
        try:
            engine = self._get_engine()
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except (DatabaseNotConfiguredError, SQLAlchemyError) as exc:
            raise DatabaseUnavailableError("Database connectivity check failed.") from exc

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None
