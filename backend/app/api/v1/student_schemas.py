from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.enums import StudentStatus

StudentListStatus = Literal["active", "archived", "all"]

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9()\-\s]+$")


def _trim_required(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _trim_optional(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return value


def _validate_email(value: str | None) -> str | None:
    if value is not None and not _EMAIL_PATTERN.fullmatch(value):
        raise ValueError("Enter a valid email address.")
    return value


def _validate_phone(value: str | None) -> str | None:
    if value is None:
        return None
    if not _PHONE_PATTERN.fullmatch(value):
        raise ValueError("Enter a valid phone number using digits and standard separators.")
    if sum(character.isdigit() for character in value) < 3:
        raise ValueError("Enter a phone number with at least three digits.")
    return value


class StudentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=120)
    contact_phone: str | None = Field(default=None, min_length=3, max_length=32)
    contact_email: str | None = Field(default=None, min_length=3, max_length=254)
    guardian_name: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)

    _trim_display_name = field_validator("display_name", mode="before")(_trim_required)
    _trim_optional_fields = field_validator(
        "contact_phone",
        "contact_email",
        "guardian_name",
        "notes",
        mode="before",
    )(_trim_optional)
    _email = field_validator("contact_email")(_validate_email)
    _phone = field_validator("contact_phone")(_validate_phone)


class StudentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    contact_phone: str | None = Field(default=None, min_length=3, max_length=32)
    contact_email: str | None = Field(default=None, min_length=3, max_length=254)
    guardian_name: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)

    _trim_display_name = field_validator("display_name", mode="before")(_trim_required)
    _trim_optional_fields = field_validator(
        "contact_phone",
        "contact_email",
        "guardian_name",
        "notes",
        mode="before",
    )(_trim_optional)
    _email = field_validator("contact_email")(_validate_email)
    _phone = field_validator("contact_phone")(_validate_phone)

    @model_validator(mode="after")
    def display_name_cannot_be_null(self) -> StudentUpdateRequest:
        if "display_name" in self.model_fields_set and self.display_name is None:
            raise ValueError("display_name cannot be null.")
        return self


class StudentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    display_name: str
    status: StudentStatus
    contact_phone: str | None
    contact_email: str | None
    guardian_name: str | None
    notes: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StudentListResponse(BaseModel):
    students: list[StudentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
