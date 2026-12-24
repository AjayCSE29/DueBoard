from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domain.fees.models import FeeObligation


def lock_fee_obligation(
    session: Session,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> FeeObligation:
    """Lock one obligation for state or payment mutation.

    Payment posting, lifecycle transitions, and materialization must serialize
    on this row before evaluating balances, lifecycle state, or allocations.
    """
    obligation = session.scalar(
        select(FeeObligation)
        .where(
            FeeObligation.workspace_id == workspace_id,
            FeeObligation.id == obligation_id,
        )
        .with_for_update()
    )
    if obligation is None:
        raise AppError(404, "fee_obligation_not_found", "The fee obligation was not found.")
    return obligation
