from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.admission import order_proposals, reduce_frontier
from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.kernel.measurement import (
    MeasurementObservation,
    MeasurementQuery,
    Unknown,
    measure,
    motion,
)
from domain_runtime.kernel.ownership import validate_ownership
from domain_runtime.kernel.scheduling import eligible_roles
from domain_runtime.protocol.artifacts import VersionedArtifact
from domain_runtime.protocol.canonical import CanonicalizationError, content_hash
from domain_runtime.protocol.enums import (
    ArtifactKind,
    FailureCode,
    NodeStatus,
    RoleName,
    RunStatus,
    Signal,
)
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.relations import NodeState
from domain_runtime.roles.base import RoleContext
from domain_runtime.roles.deterministic import DeterministicAuthor
from tests.conftest import run_process


def identity(name: str = "unit") -> RunIdentity:
    return RunIdentity(
        program_id="domain-reference",
        process_id=name,
        run_id=f"{name}-run",
        branch_id="root",
    )


def test_canonicalization_is_order_independent_and_normalizes_text() -> None:
    assert content_hash({"b": 2, "a": "e\u0301\r\n"}) == content_hash(
        {"a": "é\n", "b": 2}
    )


@pytest.mark.parametrize(
    "value",
    [
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": 0.1},
        {"value": {1, 2}},
        {"value": Path("/tmp/platform")},
    ],
)
def test_hash_critical_ambiguous_values_are_rejected(value: object) -> None:
    with pytest.raises(CanonicalizationError):
        content_hash(value)


def test_exact_decimal_has_stable_canonical_identity() -> None:
    assert content_hash({"v": Decimal("1.00")}) == content_hash({"v": Decimal("1")})


def test_validator_alias_normalizes_before_hashing() -> None:
    assert RoleName("validator") is RoleName.VERIFIER
    assert content_hash({"role": RoleName("validator")}) == content_hash(
        {"role": RoleName.VERIFIER}
    )


def test_empty_frontier_schedules_only_author() -> None:
    frontier = initial_frontier(identity(), RunPolicy(max_cycles=8))
    assert eligible_roles(frontier) == (RoleName.AUTHOR,)
    report = evaluate_convergence(frontier)
    assert not report.converged
    assert {item.name for item in report.invariants if not item.passed} >= {
        "contract_valid",
        "validation_reference_valid",
        "verdict_current",
    }


def test_zero_cycle_budget_fails_closed() -> None:
    policy = RunPolicy(max_cycles=0)
    frontier = initial_frontier(identity("zero"), policy)
    assert eligible_roles(frontier, policy) == ()
    decision = reduce_frontier(frontier, policy=policy)
    assert decision.status is RunStatus.NON_CONVERGENT
    assert decision.snapshot is None


def test_active_role_end_is_rejected_at_schema_boundary() -> None:
    frontier = initial_frontier(identity("end"), RunPolicy())
    with pytest.raises(ValidationError, match="active roles cannot propose end"):
        RoleProposal(
            proposal_id="p",
            idempotency_key="i",
            run_id=frontier.identity.run_id,
            role=RoleName.AUTHOR,
            base_frontier_hash=frontier.frontier_hash,
            proposed_cycle=1,
            role_local_ordinal=0,
            artifacts=(),
            node_state=NodeState(
                role=RoleName.AUTHOR,
                status=NodeStatus.SETTLED,
                input_frontier_hash=frontier.frontier_hash,
            ),
            events=(
                ProposedEvent(
                    event_id="bad-end",
                    role=RoleName.AUTHOR,
                    signal=Signal.END,
                    role_local_ordinal=0,
                ),
            ),
        )


def test_cross_owner_artifact_write_is_rejected() -> None:
    frontier = initial_frontier(identity("owner"), RunPolicy())
    artifact = VersionedArtifact.create(
        object_id="forbidden-result",
        kind=ArtifactKind.RESULT,
        version=1,
        producing_role=RoleName.AUTHOR,
        producing_cycle=1,
        payload={"statement": "forbidden"},
    )
    proposal = RoleProposal(
        proposal_id="p",
        idempotency_key="i",
        run_id=frontier.identity.run_id,
        role=RoleName.AUTHOR,
        base_frontier_hash=frontier.frontier_hash,
        proposed_cycle=1,
        role_local_ordinal=0,
        artifacts=(artifact,),
        node_state=NodeState(
            role=RoleName.AUTHOR,
            status=NodeStatus.SETTLED,
            input_frontier_hash=frontier.frontier_hash,
            versions_written=(artifact.ref,),
        ),
        events=(),
    )
    assert not validate_ownership(frontier, proposal).valid
    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (proposal,))
    assert raised.value.failure.code is FailureCode.OWNERSHIP_VIOLATION


def test_proposal_order_is_independent_of_completion_order(direct_process) -> None:
    frontier = initial_frontier(
        RunIdentity.model_validate(direct_process["identity"]),
        RunPolicy.model_validate(direct_process["policy"]),
    )
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=direct_process["fixture"])
    )
    later = proposal.model_copy(update={"role_local_ordinal": 2, "proposal_id": "later"})
    earlier = proposal.model_copy(update={"role_local_ordinal": 1, "proposal_id": "earlier"})
    assert order_proposals((later, earlier)) == order_proposals((earlier, later))


def test_stale_base_frontier_is_rejected(direct_process) -> None:
    frontier = initial_frontier(
        RunIdentity.model_validate(direct_process["identity"]),
        RunPolicy.model_validate(direct_process["policy"]),
    )
    proposal = DeterministicAuthor().propose(
        frontier, RoleContext(fixture=direct_process["fixture"])
    )
    stale = proposal.model_copy(update={"base_frontier_hash": "0" * 64})
    with pytest.raises(DomainError) as raised:
        reduce_frontier(frontier, (stale,))
    assert raised.value.failure.code is FailureCode.STALE_DEPENDENCY


def test_frontier_is_immutable_and_hash_checked() -> None:
    frontier = initial_frontier(identity("immutable"), RunPolicy())
    with pytest.raises(ValidationError):
        DomainFrontier.model_validate(
            {**frontier.model_dump(mode="json"), "cycle_ordinal": 2}
        )
    with pytest.raises(ValidationError):
        frontier.cycle_ordinal = 2  # type: ignore[misc]


def test_measurement_requires_enough_comparable_history() -> None:
    query = MeasurementQuery(
        query_id="q",
        version=1,
        metric="evidence_coverage",
        unit="ratio",
    )
    observations = tuple(
        MeasurementObservation(
            query=query,
            frontier_hash=str(index) * 64,
            cycle_ordinal=index,
            value=Decimal(value),
        )
        for index, value in enumerate(("0", "0.5", "1"), start=1)
    )
    first = motion(observations[:1])
    second = motion(observations[:2])
    third = motion(observations)
    assert isinstance(first.velocity, Unknown)
    assert isinstance(second.acceleration, Unknown)
    assert third.velocity == Decimal("0.5")
    assert third.acceleration == Decimal("0")


def test_measurement_query_change_starts_unknown_segment() -> None:
    first_query = MeasurementQuery(
        query_id="q", version=1, metric="evidence_coverage", unit="ratio"
    )
    second_query = first_query.model_copy(update={"version": 2})
    observations = (
        MeasurementObservation(
            query=first_query, frontier_hash="1" * 64, cycle_ordinal=1, value=Decimal("0")
        ),
        MeasurementObservation(
            query=second_query, frontier_hash="2" * 64, cycle_ordinal=2, value=Decimal("1")
        ),
    )
    metrics = motion(observations)
    assert isinstance(metrics.velocity, Unknown)
    assert isinstance(metrics.acceleration, Unknown)


def test_vector_measurements_compute_componentwise_velocity_and_acceleration() -> None:
    query = MeasurementQuery(
        query_id="vector-q",
        version=1,
        metric="evidence_coverage",
        unit="ratio-pair",
    )
    observations = tuple(
        MeasurementObservation(
            query=query,
            frontier_hash=str(index) * 64,
            cycle_ordinal=index,
            value=value,
        )
        for index, value in enumerate(
            (
                (Decimal("0"), Decimal("1")),
                (Decimal("1"), Decimal("3")),
                (Decimal("3"), Decimal("6")),
            ),
            start=1,
        )
    )

    metrics = motion(observations)
    assert metrics.position == (Decimal("3"), Decimal("6"))
    assert metrics.velocity == (Decimal("2"), Decimal("3"))
    assert metrics.acceleration == (Decimal("1"), Decimal("1"))


def test_ec040_contract_reference_change_cannot_share_measurement_trajectory() -> None:
    _, direct, _ = run_process("deterministic-process.yaml")
    _, changed, _ = run_process("contract-change-process.yaml")
    assert direct.relations.contract is not None
    assert changed.relations.contract is not None
    assert direct.relations.contract != changed.relations.contract
    stale_query = MeasurementQuery(
        query_id="contract-bound-evidence",
        version=1,
        metric="evidence_coverage",
        unit="ratio",
        reference_state=direct.relations.contract,
    )

    before = measure(direct, stale_query)
    after = measure(changed, stale_query)
    metrics = motion((before, after))

    assert isinstance(after.value, Unknown)
    assert isinstance(metrics.velocity, Unknown)
    assert isinstance(metrics.acceleration, Unknown)
