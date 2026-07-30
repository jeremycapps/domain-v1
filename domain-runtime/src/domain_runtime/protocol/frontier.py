from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain_runtime.protocol.artifacts import ArtifactRef, VersionedArtifact
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.enums import RoleName, RunStatus, Signal
from domain_runtime.protocol.events import AdmittedEvent, SignalRecord
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.relations import Escalation, RelationHeads


class StaleRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact: ArtifactRef
    invalidated_by: ArtifactRef
    path: tuple[ArtifactRef, ...]
    reason: str


class RunPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "domain.policy/v1"
    max_cycles: int = Field(default=16, ge=0)
    max_retries: int = Field(default=2, ge=0)
    max_event_bytes: int = Field(default=65536, gt=0)
    max_evidence_bytes: int = Field(default=1048576, gt=0)
    max_state_bytes: int = Field(default=8388608, gt=0)
    allow_safe_parallelism: bool = False


class DomainFrontier(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "domain.frontier/v1"
    identity: RunIdentity
    policy: RunPolicy
    cycle_ordinal: int = Field(ge=0)
    event_ordinal: int = Field(ge=0)
    relations: RelationHeads
    current_verdict: ArtifactRef | None = None
    objects: tuple[VersionedArtifact, ...] = ()
    events: tuple[AdmittedEvent, ...] = ()
    unresolved_signals: tuple[SignalRecord, ...] = ()
    unresolved_escalation: Escalation | None = None
    stale: tuple[StaleRecord, ...] = ()
    status: RunStatus = RunStatus.RUNNING
    frontier_hash: str

    def hash_envelope(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"frontier_hash"})

    @model_validator(mode="after")
    def validate_frontier(self) -> "DomainFrontier":
        actual = content_hash(self.hash_envelope())
        if actual != self.frontier_hash:
            raise ValueError(f"frontier hash mismatch: expected {self.frontier_hash}, got {actual}")
        if self.event_ordinal != len(self.events):
            raise ValueError("event ordinal must equal admitted event count")
        ordinals = tuple(event.ordinal for event in self.events)
        if ordinals != tuple(range(1, len(self.events) + 1)):
            raise ValueError("event ordinals must be contiguous")
        event_ids = tuple(event.event_id for event in self.events)
        if len(set(event_ids)) != len(event_ids):
            raise ValueError("duplicate event identity in frontier")
        end_events = tuple(event for event in self.events if event.signal is Signal.END)
        if self.status is not RunStatus.CONVERGED and end_events:
            raise ValueError("end event requires a converged terminal frontier")
        if self.status is RunStatus.CONVERGED:
            if len(end_events) != 1 or self.events[-1] is not end_events[0]:
                raise ValueError("converged frontier requires exactly one final end event")
            end_event = end_events[0]
            if (
                end_event.role is not RoleName.ORCHESTRATOR
                or end_event.payload.get("admitted") is not True
            ):
                raise ValueError(
                    "converged frontier requires an admitted orchestrator end event"
                )
        object_versions = tuple(
            (artifact.ref.object_id, artifact.ref.version)
            for artifact in self.objects
        )
        if len(set(object_versions)) != len(object_versions):
            raise ValueError("duplicate object has same version in frontier")
        return self

    @classmethod
    def create(cls, **values: Any) -> "DomainFrontier":
        values["identity"] = RunIdentity.model_validate(values["identity"])
        values["policy"] = RunPolicy.model_validate(values["policy"])
        values["relations"] = RelationHeads.model_validate(values["relations"])
        current_verdict = values.get("current_verdict")
        values["current_verdict"] = (
            None if current_verdict is None else ArtifactRef.model_validate(current_verdict)
        )
        values["objects"] = tuple(
            VersionedArtifact.model_validate(item) for item in values.get("objects", ())
        )
        values["events"] = tuple(
            AdmittedEvent.model_validate(item) for item in values.get("events", ())
        )
        values["unresolved_signals"] = tuple(
            SignalRecord.model_validate(item)
            for item in values.get("unresolved_signals", ())
        )
        escalation = values.get("unresolved_escalation")
        values["unresolved_escalation"] = (
            None if escalation is None else Escalation.model_validate(escalation)
        )
        values["stale"] = tuple(
            StaleRecord.model_validate(item) for item in values.get("stale", ())
        )
        values["status"] = RunStatus(values.get("status", RunStatus.RUNNING))
        values["frontier_hash"] = "0" * 64
        provisional = cls.model_construct(**values)
        values["frontier_hash"] = content_hash(provisional.hash_envelope())
        return cls.model_validate(values)

    def artifact(self, ref: ArtifactRef | None) -> VersionedArtifact | None:
        if ref is None:
            return None
        for artifact in self.objects:
            if artifact.ref == ref:
                return artifact
        return None
