from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, model_validator

from app.domain.enums import FeeCadence

FeeStructureListStatus = Literal["active", "inactive", "all"]

_BIGINT_MAX = 2**63 - 1
_ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_amount_paise(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("amount_paise must be an integer number of paise.")
    if value <= 0:
        raise ValueError("amount_paise must be greater than zero.")
    if value > _BIGINT_MAX:
        raise ValueError("amount_paise is too large.")
    return value


def _validate_due_day(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("due_day must be an integer.")
    if value < 1 or value > 28:
        raise ValueError("due_day must be between 1 and 28.")
    return value


def _validate_iso_date(value: object) -> date:
    if isinstance(value, datetime):
        raise ValueError("Enter a valid ISO calendar date (YYYY-MM-DD).")
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _ISO_DATE_PATTERN.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Enter a valid ISO calendar date (YYYY-MM-DD).") from exc
    raise ValueError("Enter a valid ISO calendar date (YYYY-MM-DD).")


PositivePaise = Annotated[int, BeforeValidator(_validate_amount_paise)]
DueDay = Annotated[int, BeforeValidator(_validate_due_day)]
IsoDate = Annotated[date, BeforeValidator(_validate_iso_date)]


def _validate_range(start_date: date, end_date: date | None) -> None:
    if end_date is not None and end_date < start_date:
        raise ValueError("end_date cannot be before start_date.")


class FeeStructureCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: uuid.UUID
    amount_paise: PositivePaise
    cadence: FeeCadence
    due_day: DueDay
    start_date: IsoDate
    end_date: IsoDate | None = None

    @model_validator(mode="after")
    def dates_are_ordered(self) -> FeeStructureCreateRequest:
        _validate_range(self.start_date, self.end_date)
        return self


class FeeStructureUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_paise: PositivePaise | None = None
    cadence: FeeCadence | None = None
    due_day: DueDay | None = None
    start_date: IsoDate | None = None
    end_date: IsoDate | None = None

    @model_validator(mode="after")
    def required_fields_cannot_be_null(self) -> FeeStructureUpdateRequest:
        for field in ("amount_paise", "cadence", "due_day", "start_date"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class FeeStructureResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    student_id: uuid.UUID
    amount_paise: int
    cadence: FeeCadence
    due_day: int
    start_date: date
    end_date: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FeeStructureListResponse(BaseModel):
    fee_structures: list[FeeStructureResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


MaterializationSkippedReason = Literal["inactive", "custom"]


class MaterializedObligationResponse(BaseModel):
    id: uuid.UUID
    fee_structure_id: uuid.UUID
    student_id: uuid.UUID
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: Literal["active"]


class MaterializationExistingPeriodResponse(BaseModel):
    status: Literal["existing"] = "existing"
    id: uuid.UUID
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: str


class MaterializationCandidateResponse(BaseModel):
    period_start: date
    period_end: date
    due_date: date


class MaterializationOverlapResponse(BaseModel):
    status: Literal["overlap_existing"] = "overlap_existing"
    candidate: MaterializationCandidateResponse
    conflicting_obligations: list[MaterializationExistingPeriodResponse]


class MaterializationPartialPeriodResponse(BaseModel):
    status: Literal["partial_period"] = "partial_period"
    period_start: date
    period_end: date
    reason: Literal["partial_start", "partial_end", "partial_start_and_end"]


class MaterializationSummaryResponse(BaseModel):
    inserted: int
    existing: int
    overlapping: int


class FeeObligationMaterializationResponse(BaseModel):
    policy_version: str
    workspace_timezone: str
    operation_id: uuid.UUID
    skipped_reason: MaterializationSkippedReason | None
    inserted_obligations: list[MaterializedObligationResponse]
    existing_periods: list[MaterializationExistingPeriodResponse]
    overlapping_periods: list[MaterializationOverlapResponse]
    partial_periods: list[MaterializationPartialPeriodResponse]
    summary: MaterializationSummaryResponse
