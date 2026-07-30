from __future__ import annotations

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from domain_runtime.kernel.admission import reduce_frontier
from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.enums import (
    ArtifactKind,
    FailureCode,
    RoleName,
    RunStatus,
)
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import ResolutionProposal
from domain_runtime.runtime import resume_deterministic, run_deterministic
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process


def _identity(process: dict, run_id: str) -> RunIdentity:
    return RunIdentity.model_validate({**process["identity"], "run_id": run_id})


def test_ec030_converged_run_resume_requires_fork() -> None:
    process = load_process("deterministic-process.yaml")
    identity = _identity(process, "ec-030-converged-resume")
    policy = RunPolicy.model_validate(process["policy"])
    store = MemoryAdmissionStore()
    checkpointer = InMemorySaver()
    final = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=process["fixture"],
        store=store,
        checkpointer=checkpointer,
    )
    snapshot = store.load_snapshot(identity.run_id)
    assert final.status is RunStatus.CONVERGED
    assert snapshot is not None
    invalid = ResolutionProposal(
        run_id=identity.run_id,
        frontier_hash=final.frontier_hash,
        escalation_id="not-applicable",
        supplied_by="verifier",
        reactivate_role="verifier",
        data={"approved": True},
    )

    with pytest.raises(DomainError) as raised:
        resume_deterministic(
            resolution=invalid,
            fixture=process["fixture"],
            store=store,
            checkpointer=checkpointer,
        )
    assert raised.value.failure.code is FailureCode.INCOMPATIBLE_RESUME
    assert store.load_snapshot(identity.run_id) == snapshot


def test_ec032_exact_final_allowed_cycle_converges_once() -> None:
    process = load_process("deterministic-process.yaml")
    identity = _identity(process, "ec-032-final-cycle")
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=3),
        fixture=process["fixture"],
        store=store,
    )

    assert final.status is RunStatus.CONVERGED
    assert final.cycle_ordinal == 3
    assert store.load_snapshot(identity.run_id) is not None


def test_ec033_one_cycle_beyond_budget_is_not_speculated() -> None:
    process = load_process("deterministic-process.yaml")
    identity = _identity(process, "ec-033-beyond-budget")
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=2),
        fixture=process["fixture"],
        store=store,
    )

    assert final.status is RunStatus.NON_CONVERGENT
    assert final.cycle_ordinal == 2
    assert store.load_snapshot(identity.run_id) is None


def test_ec036_nonterminal_frontier_without_eligible_role_is_deadlock() -> None:
    process = load_process("deterministic-process.yaml")
    identity = _identity(process, "ec-036-deadlock")
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=store,
    )
    previous_verdict = final.artifact(final.current_verdict)
    assert previous_verdict is not None
    nonconforming = VersionedArtifact.create(
        object_id=previous_verdict.ref.object_id,
        kind=ArtifactKind.VERDICT,
        version=previous_verdict.ref.version + 1,
        producing_role=RoleName.VERIFIER,
        producing_cycle=final.cycle_ordinal,
        dependencies=previous_verdict.dependencies,
        payload={
            **previous_verdict.payload,
            "conformance": "nonconforming",
            "repair_targets": [],
        },
    )
    verified_state = final.relations.verified_state.model_copy(
        update={"versions_written": (nonconforming.ref,)}
    )
    deadlocked = DomainFrontier.create(
        **final.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "status",
                "events",
                "event_ordinal",
                "objects",
                "current_verdict",
                "relations",
            },
        ),
        status=RunStatus.RUNNING,
        events=final.events[:-1],
        event_ordinal=final.event_ordinal - 1,
        objects=final.objects + (nonconforming,),
        current_verdict=nonconforming.ref,
        relations=final.relations.model_copy(
            update={"verified_state": verified_state}
        ),
    )

    decision = reduce_frontier(deadlocked)
    assert decision.status is RunStatus.FAILED
    assert decision.failure is not None
    assert decision.failure.code is FailureCode.SCHEDULING_DEADLOCK
    assert decision.snapshot is None


def test_ec035_stable_nonconforming_state_never_converges() -> None:
    process = load_process("deterministic-process.yaml")
    identity = _identity(process, "ec-035-stable-nonconforming")
    fixture = {
        **process["fixture"],
        "expected_result": {"statement": "persistently wrong"},
    }
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=6),
        fixture=fixture,
        store=store,
    )

    assert final.status is RunStatus.NON_CONVERGENT
    assert final.cycle_ordinal == 6
    assert store.load_snapshot(identity.run_id) is None
