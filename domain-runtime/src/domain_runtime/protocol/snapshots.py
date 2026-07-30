from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.events import AdmittedEvent
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.relations import RelationHeads


class InvariantResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    passed: bool
    detail: str


class ConvergenceReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier_hash: str
    converged: bool
    invariants: tuple[InvariantResult, ...]


class ConvergenceSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "domain.snapshot/v1"
    identity: RunIdentity
    cycle_ordinal: int
    event_ordinal: int
    frontier_hash: str
    policy: dict[str, Any]
    objects: tuple[VersionedArtifact, ...]
    relations: RelationHeads
    events: tuple[AdmittedEvent, ...]
    convergence_report: ConvergenceReport
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    def hash_envelope(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"snapshot_hash"})

    @model_validator(mode="after")
    def validate_snapshot_hash(self) -> "ConvergenceSnapshot":
        actual = content_hash(self.hash_envelope())
        if actual != self.snapshot_hash:
            raise ValueError(f"snapshot hash mismatch: expected {self.snapshot_hash}, got {actual}")
        return self

    @classmethod
    def create(cls, **values: Any) -> "ConvergenceSnapshot":
        values["snapshot_hash"] = "0" * 64
        provisional = cls.model_construct(**values)
        values["snapshot_hash"] = content_hash(provisional.hash_envelope())
        return cls.model_validate(values)

