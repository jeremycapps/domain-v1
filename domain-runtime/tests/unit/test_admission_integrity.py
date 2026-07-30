from __future__ import annotations

import pytest

from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.admission import (
    OrchestratorDecision,
    admit_event,
    reduce_frontier,
)
from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.enums import (
    ArtifactKind,
    FailureCode,
    RoleName,
    RunStatus,
    Signal,
)
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.relations import NodeState, RelationHeads
from domain_runtime.protocol.enums import NodeStatus
from domain_runtime.roles.base import RoleContext
from domain_runtime.roles.deterministic import (
    DeterministicAuthor,
    DeterministicImplementer,
)
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process, run_process


def empty(name: str, **policy_updates: object) -> DomainFrontier:
    return initial_frontier(
        RunIdentity(
            program_id="domain-reference",
            process_id=name,
            run_id=f"{name}-run",
            branch_id="root",
        ),
        RunPolicy(**policy_updates),
    )


@pytest.mark.parametrize(
    ("signal", "payload"),
    [
        (Signal.START, {}),
        (Signal.CHANGE, {}),
        (Signal.EXCEPTION, {}),
    ],
)
def test_illegal_or_incomplete_active_role_signals_are_rejected(
    signal: Signal, payload: dict
) -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty(f"signal-{signal.value}")
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    bad_event = ProposedEvent(
        event_id=f"bad-{signal.value}",
        role=RoleName.AUTHOR,
        signal=signal,
        role_local_ordinal=0,
        payload=payload,
    )
    bad = proposal.model_copy(update={"events": (bad_event,)})
    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (bad,))
    assert raised.value.failure.code is FailureCode.INVALID_SIGNAL


def test_frontier_rejects_duplicate_object_version_with_different_content() -> None:
    frontier = empty("duplicate-object")
    first = VersionedArtifact.create(
        object_id="same",
        kind=ArtifactKind.CONTRACT,
        version=1,
        producing_role=RoleName.AUTHOR,
        producing_cycle=1,
        payload={"value": 1},
    )
    second = VersionedArtifact.create(
        object_id="same",
        kind=ArtifactKind.CONTRACT,
        version=1,
        producing_role=RoleName.AUTHOR,
        producing_cycle=1,
        payload={"value": 2},
    )
    with pytest.raises(ValueError, match="same version|duplicate|corruption"):
        DomainFrontier.create(
            **frontier.model_dump(mode="python", exclude={"frontier_hash", "objects"}),
            objects=(first, second),
        )


def test_admission_rejects_same_version_with_different_content() -> None:
    frontier = empty("same-version-admission")
    first = VersionedArtifact.create(
        object_id="contract",
        kind=ArtifactKind.CONTRACT,
        version=1,
        producing_role=RoleName.AUTHOR,
        producing_cycle=1,
        payload={"value": 1},
    )
    seeded = DomainFrontier.create(
        **frontier.model_dump(
            mode="python",
            exclude={"frontier_hash", "objects", "relations"},
        ),
        objects=(first,),
        relations=RelationHeads(
            contract=first.ref,
            authored_state=frontier.relations.authored_state,
            implemented_state=frontier.relations.implemented_state,
            verified_state=frontier.relations.verified_state,
        ),
    )
    conflicting = VersionedArtifact.create(
        object_id="contract",
        kind=ArtifactKind.CONTRACT,
        version=1,
        producing_role=RoleName.AUTHOR,
        producing_cycle=2,
        payload={"value": 2},
    )
    proposal = RoleProposal(
        proposal_id="same-version-conflict",
        idempotency_key="same-version-conflict",
        run_id=seeded.identity.run_id,
        role=RoleName.AUTHOR,
        base_frontier_hash=seeded.frontier_hash,
        proposed_cycle=1,
        role_local_ordinal=0,
        artifacts=(conflicting,),
        node_state=NodeState(
            role=RoleName.AUTHOR,
            status=NodeStatus.SETTLED,
            input_frontier_hash=seeded.frontier_hash,
            versions_written=(conflicting.ref,),
        ),
        events=(),
    )
    with pytest.raises(DomainError) as raised:
        reduce_frontier(seeded, (proposal,))
    assert raised.value.failure.code is FailureCode.VERSION_CONFLICT


def test_frontier_rejects_duplicate_event_identity() -> None:
    frontier = empty("duplicate-event")
    first = frontier.events[0]
    duplicate = admit_event(
        ProposedEvent(
            event_id=first.event_id,
            role=RoleName.ORCHESTRATOR,
            signal=None,
            role_local_ordinal=1,
            payload={"duplicate": True},
        ),
        ordinal=2,
        cycle=0,
    )
    with pytest.raises(ValueError, match="event.*duplicate|duplicate.*event"):
        DomainFrontier.create(
            **frontier.model_dump(
                mode="python",
                exclude={"frontier_hash", "events", "event_ordinal"},
            ),
            events=(first, duplicate),
            event_ordinal=2,
        )


def test_event_size_limit_is_enforced_before_admission() -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty("event-size", max_event_bytes=16)
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    oversized = ProposedEvent(
        event_id="oversized",
        role=RoleName.AUTHOR,
        signal=Signal.NEXT,
        role_local_ordinal=0,
        payload={"value": "x" * 100},
    )
    bad = proposal.model_copy(update={"events": (oversized,)})
    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (bad,))
    assert raised.value.failure.code is FailureCode.INVALID_INPUT


def test_evidence_size_limit_is_enforced_before_admission() -> None:
    process = load_process("deterministic-process.yaml")
    fixture = dict(process["fixture"])
    fixture["expected_evidence"] = {"value": "x" * 1000}
    frontier = empty("evidence-size", max_evidence_bytes=32)
    author = DeterministicAuthor().propose(frontier, RoleContext(fixture=fixture))
    authored = reduce_frontier(frontier, (author,)).candidate_frontier

    from domain_runtime.roles.deterministic import DeterministicImplementer

    proposal = DeterministicImplementer().propose(
        authored, RoleContext(fixture=fixture)
    )
    with pytest.raises(DomainError) as raised:
        reduce_frontier(authored, (proposal,))
    assert raised.value.failure.code is FailureCode.INVALID_INPUT


def test_ec018_running_frontier_rejects_orchestrator_end_before_snapshot() -> None:
    frontier = empty("premature-end")
    premature_end = admit_event(
        ProposedEvent(
            event_id="premature-end",
            role=RoleName.ORCHESTRATOR,
            signal=Signal.END,
            role_local_ordinal=0,
            payload={"admitted": False},
        ),
        ordinal=frontier.event_ordinal + 1,
        cycle=frontier.cycle_ordinal,
    )

    with pytest.raises(ValueError, match="end|snapshot|terminal|converged"):
        DomainFrontier.create(
            **frontier.model_dump(
                mode="python",
                exclude={"frontier_hash", "events", "event_ordinal"},
            ),
            events=frontier.events + (premature_end,),
            event_ordinal=premature_end.ordinal,
        )


def test_ec019_store_rejects_snapshot_before_matching_final_frontier_merge() -> None:
    process, _, source_store = run_process("deterministic-process.yaml")
    snapshot = source_store.load_snapshot(process["identity"]["run_id"])
    assert snapshot is not None

    candidate = empty("snapshot-before-final-merge")
    target_store = MemoryAdmissionStore()
    target_store.create_run(candidate)
    with pytest.raises(
        ValueError, match="snapshot|frontier|identity|convergence|status"
    ):
        OrchestratorDecision(
            base_frontier_hash=candidate.frontier_hash,
            candidate_frontier=candidate,
            status=RunStatus.CONVERGED,
            convergence=evaluate_convergence(candidate),
            snapshot=snapshot,
        )
    assert target_store.load_snapshot(candidate.identity.run_id) is None


def test_ec047_model_proposal_cannot_misreport_owned_versions_written() -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty("malformed-owned-writes")
    valid = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    malformed = valid.model_copy(
        update={
            "node_state": valid.node_state.model_copy(
                update={"versions_written": ()}
            )
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (malformed,))
    assert raised.value.failure.code in {
        FailureCode.INVALID_INPUT,
        FailureCode.INTEGRITY_FAILURE,
        FailureCode.OWNERSHIP_VIOLATION,
    }
    assert frontier.objects == ()
    assert frontier.relations.contract is None


def test_ec047_model_proposal_cannot_hide_versions_read() -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty("malformed-read-manifest")
    context = RoleContext(fixture=process["fixture"])
    authored = reduce_frontier(
        frontier,
        (DeterministicAuthor().propose(frontier, context),),
    ).candidate_frontier
    valid = DeterministicImplementer().propose(authored, context)
    assert valid.node_state.versions_read
    malformed = valid.model_copy(
        update={
            "node_state": valid.node_state.model_copy(
                update={"versions_read": ()}
            )
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(authored, (malformed,))
    assert raised.value.failure.code in {
        FailureCode.INVALID_INPUT,
        FailureCode.INTEGRITY_FAILURE,
        FailureCode.STALE_DEPENDENCY,
    }
    assert authored.relations.result_and_evidence is None


def test_ec047_duplicate_staged_write_and_duplicate_manifest_are_rejected() -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty("duplicate-staged-write")
    valid = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    duplicated_artifacts = valid.artifacts + (valid.artifacts[0],)
    duplicated_manifest = valid.node_state.versions_written + (
        valid.artifacts[0].ref,
    )
    malformed = valid.model_copy(
        update={
            "artifacts": duplicated_artifacts,
            "node_state": valid.node_state.model_copy(
                update={"versions_written": duplicated_manifest}
            ),
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (malformed,))
    assert raised.value.failure.code in {
        FailureCode.INTEGRITY_FAILURE,
        FailureCode.VERSION_CONFLICT,
    }
    assert frontier.objects == ()


@pytest.mark.parametrize("variant", ("missing", "extra", "reordered"))
def test_ec047_write_manifest_must_exactly_match_actual_staged_writes(
    variant: str,
) -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty(f"write-manifest-{variant}")
    valid = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    if variant == "missing":
        manifest = valid.node_state.versions_written[:-1]
    elif variant == "extra":
        extra = VersionedArtifact.create(
            object_id="unstaged-extra",
            kind=ArtifactKind.CONTRACT,
            version=1,
            producing_role=RoleName.AUTHOR,
            producing_cycle=1,
            payload={"unstaged": True},
        )
        manifest = valid.node_state.versions_written + (extra.ref,)
    else:
        manifest = tuple(reversed(valid.node_state.versions_written))
    malformed = valid.model_copy(
        update={
            "node_state": valid.node_state.model_copy(
                update={"versions_written": manifest}
            )
        }
    )

    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (malformed,))
    assert raised.value.failure.code is FailureCode.INTEGRITY_FAILURE
    assert frontier.objects == ()


def test_ec047_valid_write_manifest_matches_actual_staged_set() -> None:
    process = load_process("deterministic-process.yaml")
    frontier = empty("write-manifest-valid")
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=process["fixture"])
    )
    decision = reduce_frontier(frontier, (proposal,))

    assert proposal.node_state.versions_written == tuple(
        artifact.ref for artifact in proposal.artifacts
    )
    assert decision.candidate_frontier.objects == proposal.artifacts
