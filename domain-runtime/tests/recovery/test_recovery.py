from __future__ import annotations

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from domain_runtime.adapters.langgraph.checkpointing import reconcile_frontier
from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.branching import fork_frontier, replay
from domain_runtime.protocol.enums import FailureCode
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import ResolutionProposal
from domain_runtime.roles.deterministic import DeterministicImplementer
from domain_runtime.runtime import resume_deterministic, run_deterministic
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process


def test_replay_preserves_identity_hash_and_history() -> None:
    process = load_process("deterministic-process.yaml")
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=RunIdentity.model_validate(process["identity"]),
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    assert replay(final) == final


def test_fork_preserves_parent_and_allocates_new_identity() -> None:
    process = load_process("deterministic-process.yaml")
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=RunIdentity.model_validate(process["identity"]),
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    child = fork_frontier(final, run_id="child-run", branch_id="child")
    parent_snapshot = store.load_snapshot(final.identity.run_id)
    assert parent_snapshot is not None
    assert child.identity.run_id == "child-run"
    assert child.identity.parent_run_id == final.identity.run_id
    assert child.identity.parent_snapshot_id == parent_snapshot.snapshot_hash
    assert final.identity.run_id == process["identity"]["run_id"]
    assert final.status.value == "converged"


def test_domain_store_reprojects_when_checkpoint_is_missing() -> None:
    identity = RunIdentity(
        program_id="p", process_id="p", run_id="reconcile-run", branch_id="root"
    )
    frontier = initial_frontier(identity, RunPolicy())
    store = MemoryAdmissionStore()
    store.create_run(frontier)
    reconciled, action = reconcile_frontier(
        run_id=identity.run_id,
        checkpoint_frontier=None,
        admission_store=store,
    )
    assert reconciled == frontier
    assert action == "domain_reprojected"


def test_escalation_resume_is_coherent_and_invalid_resolution_cannot_advance() -> None:
    process = load_process("escalation-process.yaml")
    identity = RunIdentity.model_validate(process["identity"])
    policy = RunPolicy.model_validate(process["policy"])
    store = MemoryAdmissionStore()
    saver = InMemorySaver()
    suspended = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
        checkpointer=saver,
    )
    assert suspended.status.value == "suspended"
    escalation = suspended.unresolved_escalation
    assert escalation is not None
    bad = ResolutionProposal(
        run_id=identity.run_id,
        frontier_hash="0" * 64,
        escalation_id=escalation.escalation_id,
        supplied_by="verifier",
        reactivate_role=escalation.reactivate_role,
        data={"approved": True},
    )
    with pytest.raises(Exception):
        resume_deterministic(
            resolution=bad,
            fixture=process["fixture"],
            store=store,
            checkpointer=saver,
        )
    assert store.load_frontier(identity.run_id).frontier_hash == suspended.frontier_hash

    good = bad.model_copy(update={"frontier_hash": suspended.frontier_hash})
    final = resume_deterministic(
        resolution=good,
        fixture=process["fixture"],
        store=store,
        checkpointer=saver,
    )
    assert final.status.value == "converged"
    assert store.load_snapshot(identity.run_id) is not None


def test_ec025_resume_after_snapshot_commit_returns_existing_closure() -> None:
    class CrashAfterSnapshotCommitStore(MemoryAdmissionStore):
        def __init__(self) -> None:
            super().__init__()
            self.crashed = False

        def commit(self, base_frontier_hash, proposals, decision):
            result = super().commit(base_frontier_hash, proposals, decision)
            if decision.snapshot is not None and not self.crashed:
                self.crashed = True
                raise RuntimeError("simulated crash after snapshot commit")
            return result

    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-025-post-commit-run"}
    )
    policy = RunPolicy.model_validate(process["policy"])
    store = CrashAfterSnapshotCommitStore()

    with pytest.raises(RuntimeError, match="after snapshot commit"):
        run_deterministic(
            identity=identity,
            policy=policy,
            fixture=process["fixture"],
            store=store,
        )

    committed = store.load_snapshot(identity.run_id)
    assert committed is not None

    resumed = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
    )
    assert resumed.status.value == "converged"
    assert store.load_snapshot(identity.run_id) == committed


def test_ec024_resume_after_convergence_before_snapshot_commit_finishes_once() -> None:
    class CrashBeforeSnapshotCommitStore(MemoryAdmissionStore):
        def __init__(self) -> None:
            super().__init__()
            self.crashed = False

        def commit(self, base_frontier_hash, proposals, decision):
            if decision.snapshot is not None and not self.crashed:
                self.crashed = True
                raise RuntimeError("simulated crash before snapshot commit")
            return super().commit(base_frontier_hash, proposals, decision)

    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-024-pre-commit-run"}
    )
    policy = RunPolicy.model_validate(process["policy"])
    store = CrashBeforeSnapshotCommitStore()

    with pytest.raises(RuntimeError, match="before snapshot commit"):
        run_deterministic(
            identity=identity,
            policy=policy,
            fixture=process["fixture"],
            store=store,
        )

    assert store.load_snapshot(identity.run_id) is None

    resumed = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
    )
    assert resumed.status.value == "converged"
    snapshot = store.load_snapshot(identity.run_id)
    assert snapshot is not None
    assert snapshot.events[-1].signal.value == "end"


def test_ec023_retry_after_external_side_effect_does_not_duplicate_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-023-side-effect-run"}
    )
    store = MemoryAdmissionStore()
    original = DeterministicImplementer.propose
    external_effects: list[str] = []

    def effect_then_timeout_once(self, frontier, context):
        external_effects.append(frontier.frontier_hash)
        if len(external_effects) == 1:
            raise TimeoutError("simulated crash after external side effect")
        return original(self, frontier, context)

    monkeypatch.setattr(
        DeterministicImplementer,
        "propose",
        effect_then_timeout_once,
    )
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=8, max_retries=2),
        fixture=process["fixture"],
        store=store,
    )

    assert final.status.value == "converged"
    assert len(external_effects) == 1
    assert store.load_snapshot(identity.run_id) is not None


def test_ec044_two_distinct_runs_cannot_share_langgraph_thread_id() -> None:
    process = load_process("deterministic-process.yaml")
    policy = RunPolicy.model_validate(process["policy"])
    checkpointer = InMemorySaver()
    first_identity = RunIdentity.model_validate(
        {
            **process["identity"],
            "run_id": "ec-044-shared-thread",
            "branch_id": "branch-one",
        }
    )
    second_identity = first_identity.model_copy(update={"branch_id": "branch-two"})
    assert first_identity != second_identity
    assert first_identity.thread_id == second_identity.thread_id

    first_store = MemoryAdmissionStore()
    first = run_deterministic(
        identity=first_identity,
        policy=policy,
        fixture=process["fixture"],
        store=first_store,
        checkpointer=checkpointer,
    )
    assert first.status.value == "converged"

    second_store = MemoryAdmissionStore()
    with pytest.raises(ValueError, match="thread|identity|configuration"):
        run_deterministic(
            identity=second_identity,
            policy=policy,
            fixture=process["fixture"],
            store=second_store,
            checkpointer=checkpointer,
        )
    assert second_store.load_snapshot(second_identity.run_id) is None


def test_ec029_resolution_from_another_run_is_structured_and_nonmutating() -> None:
    process = load_process("escalation-process.yaml")
    policy = RunPolicy.model_validate(process["policy"])
    store = MemoryAdmissionStore()
    checkpointer = InMemorySaver()
    first_identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-029-target-run"}
    )
    second_identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-029-other-run"}
    )
    first = run_deterministic(
        identity=first_identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
        checkpointer=checkpointer,
    )
    second = run_deterministic(
        identity=second_identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
        checkpointer=checkpointer,
    )
    assert first.unresolved_escalation is not None
    assert second.unresolved_escalation is not None

    foreign = ResolutionProposal(
        run_id=first.identity.run_id,
        frontier_hash=first.frontier_hash,
        escalation_id=second.unresolved_escalation.escalation_id,
        supplied_by="verifier",
        reactivate_role=second.unresolved_escalation.reactivate_role,
        data={"approved": True},
    )
    before = store.load_frontier(first.identity.run_id)

    with pytest.raises(DomainError) as raised:
        resume_deterministic(
            resolution=foreign,
            fixture=process["fixture"],
            store=store,
            checkpointer=checkpointer,
        )
    assert raised.value.failure.code is FailureCode.INCOMPATIBLE_RESUME
    assert store.load_frontier(first.identity.run_id) == before


def test_ec022_timeout_before_side_effect_retries_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-022-pre-effect-timeout"}
    )
    store = MemoryAdmissionStore()
    original = DeterministicImplementer.propose
    attempts = 0
    external_effects: list[str] = []

    def timeout_then_effect(self, frontier, context):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TimeoutError("simulated timeout before any side effect")
        external_effects.append(frontier.frontier_hash)
        return original(self, frontier, context)

    monkeypatch.setattr(DeterministicImplementer, "propose", timeout_then_effect)
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=8, max_retries=2),
        fixture=process["fixture"],
        store=store,
    )

    assert attempts == 2
    assert len(external_effects) == 1
    assert final.status.value == "converged"
    assert store.load_snapshot(identity.run_id) is not None


@pytest.mark.parametrize("role", ("author", "implementer", "verifier"))
def test_ec026_each_active_role_escalation_suspends_without_snapshot(
    role: str,
) -> None:
    process = load_process("escalation-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": f"ec-026-{role}-escalation"}
    )
    fixture = {**process["fixture"], "escalate_role": role}
    store = MemoryAdmissionStore()
    suspended = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=fixture,
        store=store,
        checkpointer=InMemorySaver(),
    )

    assert suspended.status.value == "suspended"
    assert suspended.unresolved_escalation is not None
    assert suspended.unresolved_escalation.origin.value == role
    assert suspended.unresolved_escalation.reactivate_role.value == role
    assert store.load_snapshot(identity.run_id) is None
