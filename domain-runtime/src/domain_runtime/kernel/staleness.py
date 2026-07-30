from __future__ import annotations

from domain_runtime.protocol.artifacts import ArtifactRef
from domain_runtime.protocol.enums import ArtifactKind
from domain_runtime.protocol.frontier import DomainFrontier, StaleRecord


def _heads(frontier: DomainFrontier) -> dict[ArtifactKind, ArtifactRef]:
    heads: dict[ArtifactKind, ArtifactRef] = {}
    if frontier.relations.contract:
        heads[ArtifactKind.CONTRACT] = frontier.relations.contract
    if frontier.relations.validation_reference:
        heads[ArtifactKind.VALIDATION_REFERENCE] = frontier.relations.validation_reference
    if frontier.relations.result_and_evidence:
        heads[ArtifactKind.RESULT] = frontier.relations.result_and_evidence.result
        heads[ArtifactKind.EVIDENCE] = frontier.relations.result_and_evidence.evidence
    if frontier.current_verdict:
        heads[ArtifactKind.VERDICT] = frontier.current_verdict
    return heads


def derive_staleness(frontier: DomainFrontier) -> tuple[StaleRecord, ...]:
    heads = _heads(frontier)
    artifacts = {artifact.ref: artifact for artifact in frontier.objects}
    stale: dict[ArtifactRef, StaleRecord] = {}

    changed = True
    while changed:
        changed = False
        for ref in heads.values():
            artifact = artifacts.get(ref)
            if artifact is None:
                continue
            for dependency in artifact.dependencies:
                current = heads.get(dependency.kind)
                upstream = stale.get(dependency)
                if current != dependency:
                    invalidator = current or dependency
                    record = StaleRecord(
                        artifact=ref,
                        invalidated_by=invalidator,
                        path=(dependency, ref),
                        reason=f"{ref.kind} depends on non-current {dependency.kind}",
                    )
                elif upstream is not None:
                    record = StaleRecord(
                        artifact=ref,
                        invalidated_by=upstream.invalidated_by,
                        path=upstream.path + (ref,),
                        reason=f"{ref.kind} transitively depends on stale {dependency.kind}",
                    )
                else:
                    continue
                if ref not in stale:
                    stale[ref] = record
                    changed = True
    return tuple(
        stale[ref]
        for ref in sorted(
            stale,
            key=lambda item: (item.kind.value, item.object_id, item.version, item.content_hash),
        )
    )

