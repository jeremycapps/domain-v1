from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.kernel.dependencies import validate_dependencies
from domain_runtime.kernel.ownership import validate_ownership
from domain_runtime.kernel.scheduling import eligible_roles
from domain_runtime.kernel.snapshot import construct_snapshot
from domain_runtime.kernel.staleness import derive_staleness
from domain_runtime.protocol.artifacts import ArtifactRef, VersionedArtifact
from domain_runtime.protocol.canonical import canonicalize, content_hash
from domain_runtime.protocol.enums import (
    ArtifactKind,
    FailureCode,
    RoleName,
    RunStatus,
    Signal,
)
from domain_runtime.protocol.events import AdmittedEvent, ProposedEvent, SignalRecord
from domain_runtime.protocol.failures import DomainFailure, DomainError
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.proposals import ResolutionProposal, RoleProposal
from domain_runtime.protocol.relations import RelationHeads, ResultEvidenceHead
from domain_runtime.protocol.snapshots import ConvergenceReport, ConvergenceSnapshot

ROLE_ORDER = {
    RoleName.AUTHOR: 0,
    RoleName.IMPLEMENTER: 1,
    RoleName.VERIFIER: 2,
    RoleName.ORCHESTRATOR: 3,
}


class OrchestratorDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    base_frontier_hash: str
    candidate_frontier: DomainFrontier
    admitted_proposal_ids: tuple[str, ...] = ()
    ordered_events: tuple[AdmittedEvent, ...] = ()
    scheduled_roles: tuple[RoleName, ...] = ()
    status: RunStatus
    convergence: ConvergenceReport
    snapshot: ConvergenceSnapshot | None = None
    failure: DomainFailure | None = None
    interrupt_payload: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_terminal_admission(self) -> "OrchestratorDecision":
        if self.status is not self.candidate_frontier.status:
            raise ValueError("decision status must match the candidate frontier")
        if self.status is RunStatus.CONVERGED:
            if self.snapshot is None:
                raise ValueError(
                    "converged end requires an atomically admitted snapshot"
                )
            if (
                self.snapshot.frontier_hash
                != self.candidate_frontier.frontier_hash
                or self.snapshot.identity != self.candidate_frontier.identity
            ):
                raise ValueError(
                    "admitted snapshot must bind the exact converged frontier"
                )
        elif self.snapshot is not None:
            raise ValueError("snapshot admission requires a converged frontier")
        return self


def order_proposals(proposals: tuple[RoleProposal, ...]) -> tuple[RoleProposal, ...]:
    return tuple(
        sorted(
            proposals,
            key=lambda proposal: (
                proposal.proposed_cycle,
                ROLE_ORDER[proposal.role],
                proposal.role_local_ordinal,
                content_hash(proposal),
            ),
        )
    )


def order_events(proposals: tuple[RoleProposal, ...]) -> tuple[ProposedEvent, ...]:
    events = [event for proposal in order_proposals(proposals) for event in proposal.events]
    return tuple(
        sorted(
            events,
            key=lambda event: (
                ROLE_ORDER[event.role],
                event.role_local_ordinal,
                content_hash(event),
            ),
        )
    )


def admit_event(event: ProposedEvent, ordinal: int, cycle: int) -> AdmittedEvent:
    envelope = {
        **event.model_dump(mode="json"),
        "ordinal": ordinal,
        "cycle_ordinal": cycle,
    }
    return AdmittedEvent(
        **event.model_dump(mode="python"),
        ordinal=ordinal,
        cycle_ordinal=cycle,
        content_hash=content_hash(envelope),
    )


def _failure(
    frontier: DomainFrontier,
    code: FailureCode,
    message: str,
    component: str,
) -> DomainError:
    return DomainError(
        DomainFailure(
            code=code,
            message=message,
            run_id=frontier.identity.run_id,
            frontier_hash=frontier.frontier_hash,
            component=component,
            permitted_next_action=None,
        )
    )


def _validate_versions(
    frontier: DomainFrontier, artifacts: tuple[VersionedArtifact, ...]
) -> None:
    latest: dict[str, VersionedArtifact] = {}
    for artifact in frontier.objects:
        previous = latest.get(artifact.ref.object_id)
        if previous is None or artifact.ref.version > previous.ref.version:
            latest[artifact.ref.object_id] = artifact
    seen: dict[tuple[str, int], VersionedArtifact] = {
        (artifact.ref.object_id, artifact.ref.version): artifact for artifact in frontier.objects
    }
    for artifact in artifacts:
        key = (artifact.ref.object_id, artifact.ref.version)
        existing = seen.get(key)
        if existing is not None:
            if existing != artifact:
                raise _failure(
                    frontier,
                    FailureCode.VERSION_CONFLICT,
                    f"same version has different content: {key}",
                    "admission",
                )
            continue
        prior = latest.get(artifact.ref.object_id)
        if prior is not None and artifact.ref.version <= prior.ref.version:
            raise _failure(
                frontier,
                FailureCode.VERSION_CONFLICT,
                f"version regression for {artifact.ref.object_id}",
                "admission",
            )
        if prior is not None and artifact.ref.version > prior.ref.version + 1:
            raise _failure(
                frontier,
                FailureCode.VERSION_CONFLICT,
                f"skipped version lacks an explicit reason for {artifact.ref.object_id}",
                "admission",
            )
        latest[artifact.ref.object_id] = artifact
        seen[key] = artifact


def _validate_signal(frontier: DomainFrontier, event: ProposedEvent) -> None:
    if event.signal in (Signal.START, Signal.END):
        raise _failure(
            frontier,
            FailureCode.INVALID_SIGNAL,
            f"active role cannot emit {event.signal.value}",
            "admission",
        )
    if event.signal == Signal.CHANGE and not event.payload.get("target_object_id"):
        raise _failure(
            frontier,
            FailureCode.INVALID_SIGNAL,
            "change signal requires target_object_id",
            "admission",
        )
    if event.signal == Signal.EXCEPTION and not event.payload.get("repair_target"):
        raise _failure(
            frontier,
            FailureCode.INVALID_SIGNAL,
            "exception signal requires repair_target",
            "admission",
        )


def _validate_admission_limits(
    frontier: DomainFrontier, proposals: tuple[RoleProposal, ...]
) -> None:
    existing_event_ids = {event.event_id for event in frontier.events}
    proposed_event_ids: set[str] = set()
    for proposal in proposals:
        if any(
            not isinstance(artifact, VersionedArtifact)
            for artifact in proposal.artifacts
        ):
            raise _failure(
                frontier,
                FailureCode.INTEGRITY_FAILURE,
                "proposal contains a malformed staged artifact",
                "admission",
            )
        artifact_refs = tuple(artifact.ref for artifact in proposal.artifacts)
        declared_writes = proposal.node_state.versions_written
        if any(not isinstance(ref, ArtifactRef) for ref in declared_writes):
            raise _failure(
                frontier,
                FailureCode.INTEGRITY_FAILURE,
                "node-state versions_written contains a malformed reference",
                "admission",
            )
        if len(set(artifact_refs)) != len(artifact_refs):
            raise _failure(
                frontier,
                FailureCode.INTEGRITY_FAILURE,
                "proposal contains duplicate staged artifact references",
                "admission",
            )
        if len(set(declared_writes)) != len(declared_writes):
            raise _failure(
                frontier,
                FailureCode.INTEGRITY_FAILURE,
                "node-state versions_written contains duplicate references",
                "admission",
            )
        if artifact_refs != declared_writes:
            raise _failure(
                frontier,
                FailureCode.INTEGRITY_FAILURE,
                "proposal artifacts do not match node-state versions_written",
                "admission",
            )
        for event in proposal.events:
            _validate_signal(frontier, event)
            if event.event_id in existing_event_ids or event.event_id in proposed_event_ids:
                raise _failure(
                    frontier,
                    FailureCode.INTEGRITY_FAILURE,
                    f"duplicate event identity: {event.event_id}",
                    "admission",
                )
            proposed_event_ids.add(event.event_id)
            if len(canonicalize(event)) > frontier.policy.max_event_bytes:
                raise _failure(
                    frontier,
                    FailureCode.INVALID_INPUT,
                    f"event exceeds max_event_bytes: {event.event_id}",
                    "admission",
                )
        for artifact in proposal.artifacts:
            if (
                artifact.ref.kind == ArtifactKind.EVIDENCE
                and len(canonicalize(artifact.payload))
                > frontier.policy.max_evidence_bytes
            ):
                raise _failure(
                    frontier,
                    FailureCode.INVALID_INPUT,
                    f"evidence exceeds max_evidence_bytes: {artifact.ref.object_id}",
                    "admission",
                )


def _apply_proposals(
    frontier: DomainFrontier,
    proposals: tuple[RoleProposal, ...],
    resolution: ResolutionProposal | None,
) -> tuple[DomainFrontier, tuple[AdmittedEvent, ...]]:
    ordered = order_proposals(proposals)
    _validate_admission_limits(frontier, ordered)
    artifacts = tuple(artifact for proposal in ordered for artifact in proposal.artifacts)
    _validate_versions(frontier, artifacts)

    current_eligible = set(eligible_roles(frontier))
    for proposal in ordered:
        if proposal.run_id != frontier.identity.run_id:
            raise _failure(frontier, FailureCode.INVALID_INPUT, "proposal run mismatch", "admission")
        if proposal.base_frontier_hash != frontier.frontier_hash:
            raise _failure(
                frontier,
                FailureCode.STALE_DEPENDENCY,
                "proposal targets stale frontier",
                "admission",
            )
        if proposal.role not in current_eligible:
            raise _failure(
                frontier,
                FailureCode.STALE_DEPENDENCY,
                f"role was not eligible: {proposal.role}",
                "admission",
            )
        ownership = validate_ownership(frontier, proposal)
        if not ownership.valid:
            raise _failure(
                frontier,
                FailureCode.OWNERSHIP_VIOLATION,
                "; ".join(ownership.violations),
                "admission",
            )
        dependency = validate_dependencies(frontier, proposal)
        if not dependency.valid:
            raise _failure(
                frontier,
                FailureCode.STALE_DEPENDENCY,
                "; ".join(dependency.errors),
                "admission",
            )

    next_cycle = frontier.cycle_ordinal + (1 if ordered or resolution is not None else 0)
    objects = list(frontier.objects)
    relation_values = frontier.relations.model_dump(mode="python")
    current_verdict = frontier.current_verdict
    unresolved = list(frontier.unresolved_signals)
    unresolved_escalation = frontier.unresolved_escalation

    for proposal in ordered:
        result_ref: ArtifactRef | None
        evidence_ref: ArtifactRef | None
        previous_head = relation_values.get("result_and_evidence")
        if isinstance(previous_head, ResultEvidenceHead):
            result_ref, evidence_ref = previous_head.result, previous_head.evidence
        elif isinstance(previous_head, dict):
            head = ResultEvidenceHead.model_validate(previous_head)
            result_ref, evidence_ref = head.result, head.evidence
        else:
            result_ref = evidence_ref = None
        for artifact in proposal.artifacts:
            if artifact not in objects:
                objects.append(artifact)
            if artifact.ref.kind == ArtifactKind.CONTRACT:
                relation_values["contract"] = artifact.ref
            elif artifact.ref.kind == ArtifactKind.VALIDATION_REFERENCE:
                relation_values["validation_reference"] = artifact.ref
            elif artifact.ref.kind in (ArtifactKind.RESULT, ArtifactKind.EVIDENCE):
                if artifact.ref.kind == ArtifactKind.RESULT:
                    result_ref = artifact.ref
                else:
                    evidence_ref = artifact.ref
            elif artifact.ref.kind == ArtifactKind.VERDICT:
                current_verdict = artifact.ref
        if result_ref is not None and evidence_ref is not None:
            relation_values["result_and_evidence"] = ResultEvidenceHead(
                result=result_ref, evidence=evidence_ref
            )
        relation_key = {
            RoleName.AUTHOR: "authored_state",
            RoleName.IMPLEMENTER: "implemented_state",
            RoleName.VERIFIER: "verified_state",
        }[proposal.role]
        relation_values[relation_key] = proposal.node_state
        if proposal.role == RoleName.AUTHOR:
            unresolved = [record for record in unresolved if record.signal != Signal.CHANGE]
        elif proposal.role == RoleName.IMPLEMENTER:
            unresolved = [record for record in unresolved if record.signal != Signal.EXCEPTION]
        for event in proposal.events:
            if event.signal in (Signal.CHANGE, Signal.EXCEPTION):
                unresolved.append(
                    SignalRecord(
                        signal=event.signal,
                        origin=event.role,
                        target_object_id=event.payload.get("target_object_id"),
                        repair_target=event.payload.get("repair_target"),
                        detail=event.payload,
                    )
                )
            elif event.signal == Signal.ESCALATION:
                unresolved_escalation = proposal.node_state.escalation

    if resolution is not None:
        escalation = frontier.unresolved_escalation
        if frontier.status != RunStatus.SUSPENDED or escalation is None:
            raise _failure(
                frontier,
                FailureCode.INCOMPATIBLE_RESUME,
                "run is not suspended",
                "resume",
            )
        if (
            resolution.run_id != frontier.identity.run_id
            or resolution.frontier_hash != frontier.frontier_hash
            or resolution.escalation_id != escalation.escalation_id
            or resolution.reactivate_role != escalation.reactivate_role
        ):
            raise _failure(
                frontier,
                FailureCode.INCOMPATIBLE_RESUME,
                "resolution does not match suspended frontier",
                "resume",
            )
        schema = escalation.allowed_resolution_schema
        required = schema.get("required", [])
        missing = [key for key in required if key not in resolution.data]
        if missing:
            raise _failure(
                frontier,
                FailureCode.INCOMPATIBLE_RESUME,
                f"resolution is missing required fields: {missing}",
                "resume",
            )
        for key, declaration in schema.get("properties", {}).items():
            if key not in resolution.data:
                continue
            expected = declaration.get("type")
            value = resolution.data[key]
            valid_type = (
                (expected == "boolean" and isinstance(value, bool))
                or (expected == "string" and isinstance(value, str))
                or (expected == "object" and isinstance(value, dict))
                or (expected == "array" and isinstance(value, list))
                or expected is None
            )
            if not valid_type:
                raise _failure(
                    frontier,
                    FailureCode.INCOMPATIBLE_RESUME,
                    f"resolution field has wrong type: {key}",
                    "resume",
                )
        unresolved_escalation = None

    admitted: list[AdmittedEvent] = []
    ordinal = frontier.event_ordinal
    for event in order_events(ordered):
        ordinal += 1
        admitted.append(admit_event(event, ordinal, next_cycle))
    if resolution is not None:
        ordinal += 1
        admitted.append(
            admit_event(
                ProposedEvent(
                    event_id=f"{frontier.identity.run_id}:resolution:{resolution.escalation_id}",
                    role=RoleName.ORCHESTRATOR,
                    signal=None,
                    role_local_ordinal=0,
                    payload={
                        "event_kind": "escalation_resolved",
                        "escalation_id": resolution.escalation_id,
                        "supplied_by": resolution.supplied_by,
                        "reactivate_role": resolution.reactivate_role.value,
                    },
                ),
                ordinal,
                next_cycle,
            )
        )

    status = RunStatus.SUSPENDED if unresolved_escalation else RunStatus.RUNNING
    candidate = DomainFrontier.create(
        schema_version=frontier.schema_version,
        identity=frontier.identity,
        policy=frontier.policy,
        cycle_ordinal=next_cycle,
        event_ordinal=ordinal,
        relations=RelationHeads.model_validate(relation_values),
        current_verdict=current_verdict,
        objects=tuple(objects),
        events=frontier.events + tuple(admitted),
        unresolved_signals=tuple(unresolved),
        unresolved_escalation=unresolved_escalation,
        stale=(),
        status=status,
    )
    stale = derive_staleness(candidate)
    candidate = DomainFrontier.create(
        **candidate.model_dump(mode="python", exclude={"frontier_hash", "stale"}),
        stale=stale,
    )
    return candidate, tuple(admitted)


def reduce_frontier(
    frontier: DomainFrontier,
    proposals: tuple[RoleProposal, ...] = (),
    resolution: ResolutionProposal | None = None,
    policy: RunPolicy | None = None,
) -> OrchestratorDecision:
    policy = policy or frontier.policy
    if frontier.status in (RunStatus.CONVERGED, RunStatus.NON_CONVERGENT, RunStatus.FAILED):
        raise _failure(frontier, FailureCode.INVALID_INPUT, "terminal run cannot resume", "orchestrator")

    candidate, admitted = _apply_proposals(frontier, proposals, resolution)
    report = evaluate_convergence(candidate)

    if candidate.unresolved_escalation is not None:
        escalation = candidate.unresolved_escalation
        return OrchestratorDecision(
            base_frontier_hash=frontier.frontier_hash,
            candidate_frontier=candidate,
            admitted_proposal_ids=tuple(item.proposal_id for item in order_proposals(proposals)),
            ordered_events=admitted,
            status=RunStatus.SUSPENDED,
            convergence=report,
            interrupt_payload={
                "run_id": candidate.identity.run_id,
                "frontier_hash": candidate.frontier_hash,
                "escalation": escalation.model_dump(mode="json"),
            },
        )

    if report.converged:
        end = ProposedEvent(
            event_id=f"{candidate.identity.run_id}:end",
            role=RoleName.ORCHESTRATOR,
            signal=Signal.END,
            role_local_ordinal=0,
            payload={"admitted": True},
        )
        end_event = admit_event(end, candidate.event_ordinal + 1, candidate.cycle_ordinal)
        final_frontier = DomainFrontier.create(
            **candidate.model_dump(
                mode="python",
                exclude={"frontier_hash", "events", "event_ordinal", "status"},
            ),
            events=candidate.events + (end_event,),
            event_ordinal=end_event.ordinal,
            status=RunStatus.CONVERGED,
        )
        final_report = evaluate_convergence(final_frontier)
        snapshot = construct_snapshot(final_frontier, final_report)
        return OrchestratorDecision(
            base_frontier_hash=frontier.frontier_hash,
            candidate_frontier=final_frontier,
            admitted_proposal_ids=tuple(item.proposal_id for item in order_proposals(proposals)),
            ordered_events=admitted + (end_event,),
            status=RunStatus.CONVERGED,
            convergence=final_report,
            snapshot=snapshot,
        )

    if candidate.cycle_ordinal >= policy.max_cycles:
        exhausted = DomainFrontier.create(
            **candidate.model_dump(mode="python", exclude={"frontier_hash", "status"}),
            status=RunStatus.NON_CONVERGENT,
        )
        return OrchestratorDecision(
            base_frontier_hash=frontier.frontier_hash,
            candidate_frontier=exhausted,
            admitted_proposal_ids=tuple(item.proposal_id for item in order_proposals(proposals)),
            ordered_events=admitted,
            status=RunStatus.NON_CONVERGENT,
            convergence=evaluate_convergence(exhausted),
        )

    scheduled = eligible_roles(candidate, policy)
    if not scheduled:
        failure = DomainFailure(
            code=FailureCode.SCHEDULING_DEADLOCK,
            message="nonterminal frontier has no eligible role",
            run_id=candidate.identity.run_id,
            frontier_hash=candidate.frontier_hash,
            component="orchestrator",
            permitted_next_action=None,
        )
        failed = DomainFrontier.create(
            **candidate.model_dump(mode="python", exclude={"frontier_hash", "status"}),
            status=RunStatus.FAILED,
        )
        return OrchestratorDecision(
            base_frontier_hash=frontier.frontier_hash,
            candidate_frontier=failed,
            admitted_proposal_ids=tuple(item.proposal_id for item in order_proposals(proposals)),
            ordered_events=admitted,
            status=RunStatus.FAILED,
            convergence=evaluate_convergence(failed),
            failure=failure,
        )
    return OrchestratorDecision(
        base_frontier_hash=frontier.frontier_hash,
        candidate_frontier=candidate,
        admitted_proposal_ids=tuple(item.proposal_id for item in order_proposals(proposals)),
        ordered_events=admitted,
        scheduled_roles=scheduled,
        status=RunStatus.RUNNING,
        convergence=report,
    )


def fail_frontier(
    frontier: DomainFrontier, failure: DomainFailure
) -> OrchestratorDecision:
    next_cycle = frontier.cycle_ordinal + 1
    failure_event = admit_event(
        ProposedEvent(
            event_id=(
                f"{frontier.identity.run_id}:execution-failure:"
                f"{frontier.event_ordinal + 1}"
            ),
            role=RoleName.ORCHESTRATOR,
            signal=None,
            role_local_ordinal=0,
            payload={
                "event_kind": "execution_failure",
                "failure": failure.model_dump(mode="json"),
            },
        ),
        ordinal=frontier.event_ordinal + 1,
        cycle=next_cycle,
    )
    failed = DomainFrontier.create(
        **frontier.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "cycle_ordinal",
                "event_ordinal",
                "events",
                "status",
            },
        ),
        cycle_ordinal=next_cycle,
        event_ordinal=failure_event.ordinal,
        events=frontier.events + (failure_event,),
        status=RunStatus.FAILED,
    )
    return OrchestratorDecision(
        base_frontier_hash=frontier.frontier_hash,
        candidate_frontier=failed,
        ordered_events=(failure_event,),
        status=RunStatus.FAILED,
        convergence=evaluate_convergence(failed),
        failure=failure,
    )
