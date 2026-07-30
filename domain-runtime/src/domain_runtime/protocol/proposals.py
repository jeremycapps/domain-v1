from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.enums import RoleName, Signal
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.relations import NodeState


class RoleProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    proposal_id: str
    idempotency_key: str
    run_id: str
    role: RoleName
    base_frontier_hash: str
    proposed_cycle: int = Field(gt=0)
    role_local_ordinal: int = Field(ge=0)
    artifacts: tuple[VersionedArtifact, ...]
    node_state: NodeState
    events: tuple[ProposedEvent, ...]

    @model_validator(mode="after")
    def validate_role_consistency(self) -> "RoleProposal":
        if self.role == RoleName.ORCHESTRATOR:
            raise ValueError("orchestrator does not submit role proposals")
        if self.node_state.role != self.role:
            raise ValueError("proposal and node-state roles differ")
        if any(artifact.producing_role != self.role for artifact in self.artifacts):
            raise ValueError("artifact producer differs from proposal role")
        if any(event.role != self.role for event in self.events):
            raise ValueError("event role differs from proposal role")
        for event in self.events:
            if event.signal in (Signal.START, Signal.END):
                raise ValueError(
                    f"active roles cannot propose {event.signal.value}"
                )
            if event.signal == Signal.CHANGE and not event.payload.get(
                "target_object_id"
            ):
                raise ValueError("change signal requires target_object_id")
            if event.signal == Signal.EXCEPTION and not event.payload.get(
                "repair_target"
            ):
                raise ValueError("exception signal requires repair_target")
        return self


class ResolutionProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    frontier_hash: str
    escalation_id: str
    supplied_by: str
    reactivate_role: RoleName
    data: dict
