from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from domain_runtime.protocol.artifacts import ArtifactRef
from domain_runtime.protocol.enums import NodeStatus, RoleName, Signal


class Escalation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    escalation_id: str
    origin: RoleName
    reason: str
    frontier_hash: str
    missing: str
    allowed_resolution_schema: dict
    reactivate_role: RoleName


class NodeState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: RoleName
    status: NodeStatus
    input_frontier_hash: str
    versions_read: tuple[ArtifactRef, ...] = ()
    versions_written: tuple[ArtifactRef, ...] = ()
    pending_reason: str | None = None
    signal: Signal | None = None
    escalation: Escalation | None = None

    @model_validator(mode="after")
    def validate_status(self) -> "NodeState":
        if self.status == NodeStatus.ESCALATED and self.escalation is None:
            raise ValueError("escalated node state requires escalation")
        if self.escalation is not None and self.escalation.origin != self.role:
            raise ValueError("escalation origin must match node role")
        if self.signal == Signal.END and self.role != RoleName.ORCHESTRATOR:
            raise ValueError("only orchestrator may emit end")
        return self


class ResultEvidenceHead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ArtifactRef
    evidence: ArtifactRef


class RelationHeads(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    contract: ArtifactRef | None = None
    validation_reference: ArtifactRef | None = None
    result_and_evidence: ResultEvidenceHead | None = None
    authored_state: NodeState
    implemented_state: NodeState
    verified_state: NodeState

    @model_validator(mode="after")
    def validate_roles(self) -> "RelationHeads":
        expected = (
            (self.authored_state.role, RoleName.AUTHOR),
            (self.implemented_state.role, RoleName.IMPLEMENTER),
            (self.verified_state.role, RoleName.VERIFIER),
        )
        if any(actual != required for actual, required in expected):
            raise ValueError("sink relation node role mismatch")
        return self

