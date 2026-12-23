from __future__ import annotations

import argparse
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings

CLEANUP_ROLE = "dueboard_demo_cleanup_executor"
DEFAULT_BATCH_SIZE = 100
MAX_BATCH_SIZE = 1000


class CleanupConfigurationError(RuntimeError):
    """The dedicated cleanup database URL is missing or invalid."""


class CleanupExecutionError(RuntimeError):
    """The cleanup operation could not be completed with the dedicated role."""


def validate_batch_size(batch_size: int) -> int:
    if batch_size < 1 or batch_size > MAX_BATCH_SIZE:
        raise CleanupConfigurationError(f"batch size must be between 1 and {MAX_BATCH_SIZE}.")
    return batch_size


def run_cleanup(settings: Settings, *, batch_size: int = DEFAULT_BATCH_SIZE) -> int:
    """Run the bounded cleanup function using only the cleanup executor URL."""
    validate_batch_size(batch_size)
    cleanup_url = settings.demo_cleanup_database_url
    if not cleanup_url:
        raise CleanupConfigurationError("DEMO_CLEANUP_DATABASE_URL is required.")

    try:
        engine = create_engine(cleanup_url, poolclass=NullPool)
    except Exception as exc:
        raise CleanupExecutionError("Cleanup database operation failed.") from exc
    try:
        with engine.connect() as connection, connection.begin():
            role = connection.scalar(text("SELECT current_user"))
            if role != CLEANUP_ROLE:
                raise CleanupExecutionError("Cleanup role verification failed.")
            deleted = connection.scalar(
                text("SELECT app.cleanup_demo_sessions(:batch_size)"),
                {"batch_size": batch_size},
            )
            if deleted is None:
                raise CleanupExecutionError("Cleanup did not return a result.")
            return int(deleted)
    except SQLAlchemyError as exc:
        raise CleanupExecutionError("Cleanup database operation failed.") from exc
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clean up expired synthetic demo sessions.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"maximum sessions/workspaces to clean (1-{MAX_BATCH_SIZE}).",
    )
    args = parser.parse_args(argv)

    try:
        deleted = run_cleanup(get_settings(), batch_size=args.batch_size)
    except CleanupConfigurationError:
        print("demo cleanup configuration error", file=sys.stderr)
        return 1
    except CleanupExecutionError:
        print("demo cleanup failed", file=sys.stderr)
        return 1
    except Exception:
        print("demo cleanup failed", file=sys.stderr)
        return 1

    print(f"demo cleanup completed deleted={deleted} batch_size={args.batch_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
