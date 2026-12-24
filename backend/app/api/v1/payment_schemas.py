from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

_BIGINT_MAX = 2**63 - 1
_ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_REFERENCE_LENGTH = 200


def _validate_amount_paise(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("amount_paise must be an integer number of paise.")
    if value <= 0:
        raise ValueError("amount_paise must be greater than zero.")
    if value > _BIGINT_MAX:
        raise ValueError("amount_paise is too large.")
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
IsoDate = Annotated[date, BeforeValidator(_validate_iso_date)]


class ManualPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obligation_id: uuid.UUID
    amount_paise: PositivePaise
    txn_date: IsoDate
    reference: str | None = Field(default=None, max_length=_MAX_REFERENCE_LENGTH)

    @field_validator("reference", mode="before")
    @classmethod
    def trim_reference(cls, value: object) -> object:
        if value is None or not isinstance(value, str):
            return value
        cleaned = value.strip()
        return cleaned or None


class ManualPaymentResponse(BaseModel):
    transaction_id: uuid.UUID
    allocation_id: uuid.UUID
    obligation_id: uuid.UUID
    amount_paise: int
    txn_date: date
    origin: Literal["manual"]
    allocation_status: Literal["posted"]
    paid_paise: int
    outstanding_paise: int
    settlement_status: Literal["pending", "partially_paid", "paid", "waived", "cancelled"]
