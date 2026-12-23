from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.api.v1.payment_schemas import ManualPaymentRequest, ManualPaymentResponse
from app.auth.dependencies import CurrentUser
from app.auth.types import AuthenticatedUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.enums import Capability
from app.domain.identity.service import WorkspaceAccess, require_workspace_access
from app.domain.payments.manual_service import record_manual_payment

router = APIRouter(prefix="/workspaces/{workspace_id}/payments", tags=["payments"])


@dataclass(frozen=True, slots=True)
class PaymentRequestContext:
    access: WorkspaceAccess
    user: AuthenticatedUser
    session: Session

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.access.workspace.id

    @property
    def role(self) -> str:
        return self.access.role.value


def _payment_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Database,
) -> Iterator[PaymentRequestContext]:
    with user_transaction(database, user.user_id) as session:
        access = require_workspace_access(
            session,
            user.user_id,
            workspace_id,
            Capability.MANAGE_FEES,
        )
        yield PaymentRequestContext(access=access, user=user, session=session)


def get_payment_write_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[PaymentRequestContext]:
    yield from _payment_context(workspace_id, user, database)


@router.post("/manual", response_model=ManualPaymentResponse, status_code=201)
def record_manual_payment_endpoint(
    payload: ManualPaymentRequest,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
    context: Annotated[PaymentRequestContext, Depends(get_payment_write_context)],
) -> JSONResponse:
    result = record_manual_payment(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        obligation_id=payload.obligation_id,
        amount_paise=payload.amount_paise,
        txn_date=payload.txn_date,
        reference=payload.reference,
        idempotency_key=idempotency_key,
    )
    body = ManualPaymentResponse.model_validate(result.response_body)
    return JSONResponse(
        content=body.model_dump(mode="json"),
        status_code=result.response_status,
    )
