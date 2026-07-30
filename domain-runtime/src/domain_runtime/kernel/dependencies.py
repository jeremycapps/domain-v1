from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from domain_runtime.protocol.artifacts import ArtifactRef, VersionedArtifact
from domain_runtime.protocol.enums import ArtifactKind
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal

REQUIRED_DEPENDENCIES: dict[ArtifactKind, frozenset[ArtifactKind]] = {
    ArtifactKind.CONTRACT: frozenset(),
    ArtifactKind.VALIDATION_REFERENCE: frozenset(),
    ArtifactKind.RESULT: frozenset({ArtifactKind.CONTRACT}),
    ArtifactKind.EVIDENCE: frozenset({ArtifactKind.RESULT}),
    ArtifactKind.VERDICT: frozenset(
        {
            ArtifactKind.CONTRACT,
            ArtifactKind.VALIDATION_REFERENCE,
            ArtifactKind.RESULT,
            ArtifactKind.EVIDENCE,
        }
    ),
    ArtifactKind.SNAPSHOT: frozenset(
        {
            ArtifactKind.CONTRACT,
            ArtifactKind.VALIDATION_REFERENCE,
            ArtifactKind.RESULT,
            ArtifactKind.EVIDENCE,
            ArtifactKind.VERDICT,
        }
    ),
}


class DependencyReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    valid: bool
    errors: tuple[str, ...]


def _current_refs(frontier: DomainFrontier) -> dict[ArtifactKind, ArtifactRef]:
    refs: dict[ArtifactKind, ArtifactRef] = {}
    relations = frontier.relations
    if relations.contract:
        refs[ArtifactKind.CONTRACT] = relations.contract
    if relations.validation_reference:
        refs[ArtifactKind.VALIDATION_REFERENCE] = relations.validation_reference
    if relations.result_and_evidence:
        refs[ArtifactKind.RESULT] = relations.result_and_evidence.result
        refs[ArtifactKind.EVIDENCE] = relations.result_and_evidence.evidence
    if frontier.current_verdict:
        refs[ArtifactKind.VERDICT] = frontier.current_verdict
    return refs


def validate_artifact_dependencies(
    frontier: DomainFrontier,
    artifact: VersionedArtifact,
    available: dict[ArtifactRef, VersionedArtifact],
    proposed_heads: dict[ArtifactKind, ArtifactRef],
) -> tuple[str, ...]:
    errors: list[str] = []
    actual_kinds = frozenset(ref.kind for ref in artifact.dependencies)
    required = REQUIRED_DEPENDENCIES[artifact.ref.kind]
    if actual_kinds != required:
        errors.append(
            f"{artifact.ref.kind} dependencies must be {sorted(required)}, got {sorted(actual_kinds)}"
        )
    current = _current_refs(frontier) | proposed_heads
    for dependency in artifact.dependencies:
        if dependency not in available:
            errors.append(f"dependency does not exist: {dependency.model_dump(mode='json')}")
        if dependency.kind in current and current[dependency.kind] != dependency:
            errors.append(f"dependency is not current: {dependency.kind}")
    return tuple(errors)


def validate_dependencies(frontier: DomainFrontier, proposal: RoleProposal) -> DependencyReport:
    available = {artifact.ref: artifact for artifact in frontier.objects}
    available.update({artifact.ref: artifact for artifact in proposal.artifacts})
    proposed_heads = {artifact.ref.kind: artifact.ref for artifact in proposal.artifacts}
    errors: tuple[str, ...] = ()
    declared_reads = proposal.node_state.versions_read
    if len(set(declared_reads)) != len(declared_reads):
        errors += ("versions_read contains duplicate artifact references",)
    current = _current_refs(frontier)
    frontier_refs = {artifact.ref for artifact in frontier.objects}
    for declared in declared_reads:
        if declared not in frontier_refs:
            errors += (f"versions_read dependency does not exist: {declared}",)
        elif current.get(declared.kind) != declared:
            errors += (f"versions_read dependency is not current: {declared.kind}",)
    proposed_refs = {artifact.ref for artifact in proposal.artifacts}
    required_reads = {
        dependency
        for artifact in proposal.artifacts
        for dependency in artifact.dependencies
        if dependency not in proposed_refs
    }
    missing_reads = required_reads.difference(declared_reads)
    if missing_reads:
        errors += (
            "versions_read omits consumed dependencies: "
            + ", ".join(
                sorted(
                    f"{ref.object_id}@{ref.version}:{ref.content_hash}"
                    for ref in missing_reads
                )
            ),
        )
    for artifact in proposal.artifacts:
        errors += validate_artifact_dependencies(frontier, artifact, available, proposed_heads)
    return DependencyReport(valid=not errors, errors=errors)
