from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

ObligationLifecycleFilter = Literal["active", "waived", "cancelled", "all"]
ObligationSettlementFilter = Literal[
    "pending",
    "partially_paid",
    "paid",
    "waived",
    "cancelled",
    "all",
]
ObligationStudentStatusFilter = Literal["active", "archived", "all"]


class FeeObligationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    student_status: Literal["active", "archived"]
    fee_structure_id: uuid.UUID | None
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: Literal["active", "waived", "cancelled"]
    paid_paise: int
    outstanding_paise: int
    settlement_status: Literal["pending", "partially_paid", "paid", "waived", "cancelled"]


class FeeObligationListResponse(BaseModel):
    obligations: list[FeeObligationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
