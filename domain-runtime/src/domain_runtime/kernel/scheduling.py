from __future__ import annotations

from domain_runtime.kernel.staleness import derive_staleness
from domain_runtime.protocol.enums import ArtifactKind, NodeStatus, RoleName, RunStatus, Signal
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy


def eligible_roles(
    frontier: DomainFrontier, policy: RunPolicy | None = None
) -> tuple[RoleName, ...]:
    policy = policy or frontier.policy
    if frontier.status != RunStatus.RUNNING or frontier.unresolved_escalation is not None:
        return ()
    if frontier.cycle_ordinal >= policy.max_cycles:
        return ()

    stale_kinds = {record.artifact.kind for record in derive_staleness(frontier)}
    signals = {record.signal for record in frontier.unresolved_signals}
    author_needed = (
        frontier.relations.contract is None
        or frontier.relations.validation_reference is None
        or frontier.relations.authored_state.status != NodeStatus.SETTLED
        or Signal.CHANGE in signals
    )
    if author_needed:
        validation_change_only = any(
            record.signal == Signal.CHANGE
            and record.target_object_id
            == (
                frontier.relations.validation_reference.object_id
                if frontier.relations.validation_reference
                else None
            )
            for record in frontier.unresolved_signals
        )
        implementer_independent = (
            frontier.relations.contract is not None
            and frontier.relations.result_and_evidence is None
            and frontier.relations.implemented_state.status != NodeStatus.SETTLED
        )
        if (
            policy.allow_safe_parallelism
            and validation_change_only
            and implementer_independent
        ):
            return (RoleName.AUTHOR, RoleName.IMPLEMENTER)
        return (RoleName.AUTHOR,)

    result_evidence = frontier.relations.result_and_evidence
    implementer_needed = (
        result_evidence is None
        or ArtifactKind.RESULT in stale_kinds
        or ArtifactKind.EVIDENCE in stale_kinds
        or frontier.relations.implemented_state.status != NodeStatus.SETTLED
        or Signal.EXCEPTION in signals
    )
    if implementer_needed:
        return (RoleName.IMPLEMENTER,)

    verifier_needed = (
        frontier.current_verdict is None
        or ArtifactKind.VERDICT in stale_kinds
        or frontier.relations.verified_state.status != NodeStatus.SETTLED
    )
    if verifier_needed:
        return (RoleName.VERIFIER,)
    return ()
