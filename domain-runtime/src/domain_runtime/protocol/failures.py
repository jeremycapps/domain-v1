from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from domain_runtime.protocol.artifacts import ArtifactRef
from domain_runtime.protocol.enums import FailureCode


class DomainFailure(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: FailureCode
    message: str
    run_id: str | None = None
    frontier_hash: str | None = None
    component: str
    affected_refs: tuple[ArtifactRef, ...] = ()
    retryable: bool = False
    permitted_next_action: str | None = None
    cause_type: str | None = None
    diagnostic_context: dict[str, Any] = Field(default_factory=dict)


class DomainError(RuntimeError):
    def __init__(self, failure: DomainFailure):
        super().__init__(failure.message)
        self.failure = failure
