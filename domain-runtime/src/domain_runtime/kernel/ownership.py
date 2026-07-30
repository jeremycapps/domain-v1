from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from domain_runtime.protocol.enums import ArtifactKind, RoleName
from domain_runtime.protocol.proposals import RoleProposal

OWNED_ARTIFACTS: dict[RoleName, frozenset[ArtifactKind]] = {
    RoleName.AUTHOR: frozenset({ArtifactKind.CONTRACT, ArtifactKind.VALIDATION_REFERENCE}),
    RoleName.IMPLEMENTER: frozenset({ArtifactKind.RESULT, ArtifactKind.EVIDENCE}),
    RoleName.VERIFIER: frozenset({ArtifactKind.VERDICT}),
    RoleName.ORCHESTRATOR: frozenset({ArtifactKind.SNAPSHOT}),
}


class OwnershipReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    valid: bool
    violations: tuple[str, ...]


def validate_ownership(_frontier: object, proposal: RoleProposal) -> OwnershipReport:
    allowed = OWNED_ARTIFACTS[proposal.role]
    violations = tuple(
        f"{proposal.role} cannot write {artifact.ref.kind}"
        for artifact in proposal.artifacts
        if artifact.ref.kind not in allowed
    )
    if proposal.node_state.role != proposal.role:
        violations += ("proposal cannot write another role's node state",)
    return OwnershipReport(valid=not violations, violations=violations)

