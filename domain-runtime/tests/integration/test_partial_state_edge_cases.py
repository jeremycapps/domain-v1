from __future__ import annotations

import pytest

from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.kernel.admission import reduce_frontier
from domain_runtime.kernel.scheduling import eligible_roles
from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.enums import (
    ArtifactKind,
    FailureCode,
    NodeStatus,
    RoleName,
    RunStatus,
    Signal,
)
from domain_runtime.protocol.events import ProposedEvent, SignalRecord
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.relations import NodeState, RelationHeads, ResultEvidenceHead
from domain_runtime.roles.base import RoleContext
from domain_runtime.roles.deterministic import (
    DeterministicAuthor,
    DeterministicImplementer,
    DeterministicVerifier,
)
from domain_runtime.runtime import run_deterministic
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process


def _frontier(name: str) -> DomainFrontier:
    return initial_frontier(
        RunIdentity(
            program_id="domain-reference",
            process_id=name,
            run_id=f"{name}-run",
            branch_id="root",
        ),
        RunPolicy(),
    )


@pytest.mark.parametrize(
    ("case_id", "retained_kind"),
    (
        ("EC-002", ArtifactKind.CONTRACT),
        ("EC-003", ArtifactKind.VALIDATION_REFERENCE),
    ),
)
def test_partial_authored_heads_require_author(
    case_id: str,
    retained_kind: ArtifactKind,
) -> None:
    process = load_process("deterministic-process.yaml")
    frontier = _frontier(case_id.lower())
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    retained = next(
        artifact for artifact in proposal.artifacts if artifact.ref.kind is retained_kind
    )
    relations = RelationHeads(
        contract=retained.ref if retained_kind is ArtifactKind.CONTRACT else None,
        validation_reference=(
            retained.ref
            if retained_kind is ArtifactKind.VALIDATION_REFERENCE
            else None
        ),
        authored_state=frontier.relations.authored_state,
        implemented_state=frontier.relations.implemented_state,
        verified_state=frontier.relations.verified_state,
    )
    partial = DomainFrontier.create(
        **frontier.model_dump(
            mode="python",
            exclude={"frontier_hash", "objects", "relations"},
        ),
        objects=(retained,),
        relations=relations,
    )

    assert eligible_roles(partial) == (RoleName.AUTHOR,)


def test_ec013_duplicate_implementer_result_is_idempotent() -> None:
    process = load_process("deterministic-process.yaml")
    context = RoleContext(fixture=process["fixture"])
    frontier = _frontier("ec-013-duplicate-result")
    store = MemoryAdmissionStore()
    store.create_run(frontier)
    author = DeterministicAuthor().propose(frontier, context)
    authored_decision = reduce_frontier(frontier, (author,))
    authored = store.commit(
        frontier.frontier_hash,
        (author,),
        authored_decision,
    ).frontier
    implementer = DeterministicImplementer().propose(authored, context)
    implemented_decision = reduce_frontier(authored, (implementer,))
    first = store.commit(
        authored.frontier_hash,
        (implementer,),
        implemented_decision,
    )
    event_count = len(first.frontier.events)
    object_count = len(first.frontier.objects)

    duplicate = store.commit(
        authored.frontier_hash,
        (implementer,),
        implemented_decision,
    )
    assert duplicate == first
    assert len(store.load_frontier(frontier.identity.run_id).events) == event_count
    assert len(store.load_frontier(frontier.identity.run_id).objects) == object_count


def _authored_frontier(name: str):
    process = load_process("deterministic-process.yaml")
    context = RoleContext(fixture=process["fixture"])
    frontier = _frontier(name)
    author = DeterministicAuthor().propose(frontier, context)
    return process, context, reduce_frontier(frontier, (author,)).candidate_frontier


@pytest.mark.parametrize("case_id", ("EC-004", "EC-005"))
def test_nonexistent_result_or_evidence_dependency_is_rejected(
    case_id: str,
) -> None:
    process, context, authored = _authored_frontier(case_id.lower())
    valid = DeterministicImplementer().propose(authored, context)
    result, evidence = valid.artifacts
    if case_id == "EC-004":
        nonexistent_contract = VersionedArtifact.create(
            object_id="nonexistent-contract",
            kind=ArtifactKind.CONTRACT,
            version=1,
            producing_role=RoleName.AUTHOR,
            producing_cycle=1,
            payload={"missing": True},
        )
        result = VersionedArtifact.create(
            object_id=result.ref.object_id,
            kind=ArtifactKind.RESULT,
            version=result.ref.version,
            producing_role=RoleName.IMPLEMENTER,
            producing_cycle=result.producing_cycle,
            dependencies=(nonexistent_contract.ref,),
            payload=result.payload,
        )
        evidence = VersionedArtifact.create(
            object_id=evidence.ref.object_id,
            kind=ArtifactKind.EVIDENCE,
            version=evidence.ref.version,
            producing_role=RoleName.IMPLEMENTER,
            producing_cycle=evidence.producing_cycle,
            dependencies=(result.ref,),
            payload=evidence.payload,
        )
    else:
        nonexistent_result = VersionedArtifact.create(
            object_id="nonexistent-result",
            kind=ArtifactKind.RESULT,
            version=1,
            producing_role=RoleName.IMPLEMENTER,
            producing_cycle=2,
            dependencies=(authored.relations.contract,),
            payload={"missing": True},
        )
        evidence = VersionedArtifact.create(
            object_id=evidence.ref.object_id,
            kind=ArtifactKind.EVIDENCE,
            version=evidence.ref.version,
            producing_role=RoleName.IMPLEMENTER,
            producing_cycle=evidence.producing_cycle,
            dependencies=(nonexistent_result.ref,),
            payload=evidence.payload,
        )
    malformed = valid.model_copy(
        update={
            "artifacts": (result, evidence),
            "node_state": valid.node_state.model_copy(
                update={"versions_written": (result.ref, evidence.ref)}
            ),
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(authored, (malformed,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY
    assert authored.relations.result_and_evidence is None


def test_ec006_verdict_omitting_evidence_dependency_is_rejected() -> None:
    _, context, authored = _authored_frontier("ec-006")
    implementer = DeterministicImplementer().propose(authored, context)
    implemented = reduce_frontier(authored, (implementer,)).candidate_frontier
    valid = DeterministicVerifier().propose(implemented, context)
    verdict = valid.artifacts[0]
    evidence_ref = implemented.relations.result_and_evidence.evidence
    incomplete = VersionedArtifact.create(
        object_id=verdict.ref.object_id,
        kind=ArtifactKind.VERDICT,
        version=verdict.ref.version,
        producing_role=RoleName.VERIFIER,
        producing_cycle=verdict.producing_cycle,
        dependencies=tuple(
            dependency
            for dependency in verdict.dependencies
            if dependency != evidence_ref
        ),
        payload=verdict.payload,
    )
    malformed = valid.model_copy(
        update={
            "artifacts": (incomplete,),
            "node_state": valid.node_state.model_copy(
                update={
                    "versions_read": incomplete.dependencies,
                    "versions_written": (incomplete.ref,),
                }
            ),
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(implemented, (malformed,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY
    assert implemented.current_verdict is None


def test_ec007_settled_nodes_without_verdict_schedule_verifier() -> None:
    _, context, authored = _authored_frontier("ec-007")
    implementer = DeterministicImplementer().propose(authored, context)
    implemented = reduce_frontier(authored, (implementer,)).candidate_frontier
    settled_verifier = NodeState(
        role=RoleName.VERIFIER,
        status=NodeStatus.SETTLED,
        input_frontier_hash=implemented.frontier_hash,
    )
    frontier = DomainFrontier.create(
        **implemented.model_dump(
            mode="python", exclude={"frontier_hash", "relations"}
        ),
        relations=implemented.relations.model_copy(
            update={"verified_state": settled_verifier}
        ),
    )

    assert not evaluate_convergence(frontier).converged
    assert eligible_roles(frontier) == (RoleName.VERIFIER,)


def test_ec008_conforming_verdict_over_old_result_schedules_verifier() -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-008-old-verdict"}
    )
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    head = final.relations.result_and_evidence
    assert head is not None
    old_result = final.artifact(head.result)
    old_evidence = final.artifact(head.evidence)
    assert old_result is not None
    assert old_evidence is not None
    result = VersionedArtifact.create(
        object_id=old_result.ref.object_id,
        kind=ArtifactKind.RESULT,
        version=old_result.ref.version + 1,
        producing_role=RoleName.IMPLEMENTER,
        producing_cycle=final.cycle_ordinal,
        dependencies=old_result.dependencies,
        payload=old_result.payload,
    )
    evidence = VersionedArtifact.create(
        object_id=old_evidence.ref.object_id,
        kind=ArtifactKind.EVIDENCE,
        version=old_evidence.ref.version + 1,
        producing_role=RoleName.IMPLEMENTER,
        producing_cycle=final.cycle_ordinal,
        dependencies=(result.ref,),
        payload=old_evidence.payload,
    )
    implemented_state = final.relations.implemented_state.model_copy(
        update={"versions_written": (result.ref, evidence.ref)}
    )
    stale_verdict = DomainFrontier.create(
        **final.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "events",
                "event_ordinal",
                "objects",
                "relations",
                "status",
            },
        ),
        events=final.events[:-1],
        event_ordinal=final.event_ordinal - 1,
        objects=final.objects + (result, evidence),
        relations=final.relations.model_copy(
            update={
                "result_and_evidence": ResultEvidenceHead(
                    result=result.ref,
                    evidence=evidence.ref,
                ),
                "implemented_state": implemented_state,
            }
        ),
        status=RunStatus.RUNNING,
    )

    assert not evaluate_convergence(stale_verdict).converged
    assert eligible_roles(stale_verdict) == (RoleName.VERIFIER,)


def _changed_result_with_old_evidence(name: str):
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": name}
    )
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    head = final.relations.result_and_evidence
    assert head is not None
    old_result = final.artifact(head.result)
    old_evidence = final.artifact(head.evidence)
    assert old_result is not None
    assert old_evidence is not None
    new_result = VersionedArtifact.create(
        object_id=old_result.ref.object_id,
        kind=ArtifactKind.RESULT,
        version=old_result.ref.version + 1,
        producing_role=RoleName.IMPLEMENTER,
        producing_cycle=final.cycle_ordinal,
        dependencies=old_result.dependencies,
        payload=old_result.payload,
    )
    frontier = DomainFrontier.create(
        **final.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "events",
                "event_ordinal",
                "objects",
                "relations",
                "status",
                "current_verdict",
            },
        ),
        events=final.events[:-1],
        event_ordinal=final.event_ordinal - 1,
        objects=final.objects + (new_result,),
        relations=final.relations.model_copy(
            update={
                "result_and_evidence": ResultEvidenceHead(
                    result=new_result.ref,
                    evidence=old_evidence.ref,
                )
            }
        ),
        status=RunStatus.RUNNING,
        current_verdict=None,
    )
    return process, frontier, old_result, old_evidence, new_result


def test_ec015_late_evidence_for_changed_result_is_rejected() -> None:
    _, frontier, old_result, old_evidence, _ = _changed_result_with_old_evidence(
        "ec-015-late-evidence"
    )
    late = VersionedArtifact.create(
        object_id=old_evidence.ref.object_id,
        kind=ArtifactKind.EVIDENCE,
        version=old_evidence.ref.version + 1,
        producing_role=RoleName.IMPLEMENTER,
        producing_cycle=frontier.cycle_ordinal + 1,
        dependencies=(old_result.ref,),
        payload=old_evidence.payload,
    )
    proposal = RoleProposal(
        proposal_id="ec-015-late-evidence",
        idempotency_key="ec-015-late-evidence",
        run_id=frontier.identity.run_id,
        role=RoleName.IMPLEMENTER,
        base_frontier_hash=frontier.frontier_hash,
        proposed_cycle=frontier.cycle_ordinal + 1,
        role_local_ordinal=0,
        artifacts=(late,),
        node_state=NodeState(
            role=RoleName.IMPLEMENTER,
            status=NodeStatus.SETTLED,
            input_frontier_hash=frontier.frontier_hash,
            versions_read=(old_result.ref,),
            versions_written=(late.ref,),
            signal=Signal.NEXT,
        ),
        events=(
            ProposedEvent(
                event_id="ec-015-late-evidence:event",
                role=RoleName.IMPLEMENTER,
                signal=Signal.NEXT,
                role_local_ordinal=0,
            ),
        ),
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (proposal,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY


def test_ec016_verifier_cannot_consume_stale_result_evidence_pair() -> None:
    process, frontier, _, _, _ = _changed_result_with_old_evidence(
        "ec-016-stale-verifier"
    )
    verifier = DeterministicVerifier().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (verifier,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY
    assert frontier.current_verdict is None


def test_ec011_contract_revision_stales_pending_result_path() -> None:
    process, context, authored = _authored_frontier("ec-011")
    contract = authored.relations.contract
    assert contract is not None
    active_implementer = NodeState(
        role=RoleName.IMPLEMENTER,
        status=NodeStatus.ACTIVE,
        input_frontier_hash=authored.frontier_hash,
        versions_read=(contract,),
    )
    pending = DomainFrontier.create(
        **authored.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "relations",
                "unresolved_signals",
            },
        ),
        relations=authored.relations.model_copy(
            update={"implemented_state": active_implementer}
        ),
        unresolved_signals=(
            SignalRecord(
                signal=Signal.CHANGE,
                origin=RoleName.IMPLEMENTER,
                target_object_id=contract.object_id,
                detail={"reason": "pending result exposed meaning change"},
            ),
        ),
    )
    pending_completion = DeterministicImplementer().propose(pending, context)
    revision_context = RoleContext(
        fixture={**process["fixture"], "author_revision_mode": "contract_only"}
    )
    revision = DeterministicAuthor().propose(pending, revision_context)
    revised = reduce_frontier(pending, (revision,)).candidate_frontier

    assert revised.relations.contract is not None
    assert revised.relations.contract.version == contract.version + 1
    assert revised.relations.result_and_evidence is None
    assert eligible_roles(revised) == (RoleName.IMPLEMENTER,)
    with pytest.raises(DomainError) as raised:
        reduce_frontier(revised, (pending_completion,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY


def test_ec012_validation_only_revision_keeps_result_and_stales_verdict() -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-012-validation-only"}
    )
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    validation = final.relations.validation_reference
    result_head = final.relations.result_and_evidence
    prior_verdict = final.current_verdict
    assert validation is not None
    assert result_head is not None
    assert prior_verdict is not None
    running = DomainFrontier.create(
        **final.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "events",
                "event_ordinal",
                "status",
                "unresolved_signals",
            },
        ),
        events=final.events[:-1],
        event_ordinal=final.event_ordinal - 1,
        status=RunStatus.RUNNING,
        unresolved_signals=(
            SignalRecord(
                signal=Signal.CHANGE,
                origin=RoleName.VERIFIER,
                target_object_id=validation.object_id,
                detail={"reason": "validation reference revision"},
            ),
        ),
    )
    context = RoleContext(
        fixture={**process["fixture"], "author_revision_mode": "validation_only"}
    )
    revision = DeterministicAuthor().propose(running, context)
    revised = reduce_frontier(running, (revision,)).candidate_frontier

    assert revised.relations.contract == running.relations.contract
    assert revised.relations.result_and_evidence == result_head
    assert revised.relations.validation_reference is not None
    assert revised.relations.validation_reference.version == validation.version + 1
    assert any(record.artifact == prior_verdict for record in revised.stale)
    assert eligible_roles(revised) == (RoleName.VERIFIER,)
