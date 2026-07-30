from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from domain_runtime.protocol.enums import RoleName, Signal


class SignalRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: Signal
    origin: RoleName
    target_object_id: str | None = None
    repair_target: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class ProposedEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    role: RoleName
    signal: Signal | None
    role_local_ordinal: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)


class AdmittedEvent(ProposedEvent):
    ordinal: int = Field(gt=0)
    cycle_ordinal: int = Field(ge=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
