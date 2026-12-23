from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class DemoSessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    token_type: Literal["demo"] = "demo"  # noqa: S105
    expires_at: datetime
    seed_version: str
    label: str


class DemoSessionStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_at: datetime
    seed_version: str
    label: str
    active: bool
