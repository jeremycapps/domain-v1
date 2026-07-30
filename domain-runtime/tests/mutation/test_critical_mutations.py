from __future__ import annotations

import pytest

from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.snapshots import ConvergenceSnapshot
from domain_runtime.serialization.verify import verify_snapshot
from tests.conftest import run_process


def test_required_all_to_any_convergence_mutation_is_killed_semantically() -> None:
    """Execute the required semantic mutant even though mutmut cannot generate it."""
    frontier = initial_frontier(
        RunIdentity(
            program_id="domain-reference",
            process_id="mutation-all-any",
            run_id="mutation-all-any-run",
            branch_id="root",
        ),
        RunPolicy(),
    )
    report = evaluate_convergence(frontier)
    invariant_results = tuple(item.passed for item in report.invariants)

    # This is the mandated mutant: any(...) in place of the production all(...).
    mutated_converged = any(invariant_results)
    assert mutated_converged is True
    assert report.converged is False
    assert report.converged != mutated_converged


def test_offline_verifier_recomputes_each_admitted_event_hash() -> None:
    process, _, store = run_process("deterministic-process.yaml")
    snapshot = store.load_snapshot(process["identity"]["run_id"])
    assert snapshot is not None
    data = snapshot.model_dump(mode="json")
    data["events"][0]["content_hash"] = "f" * 64

    # Recompute the enclosing identities to isolate the event-hash mutation.
    frontier_data = {
        "schema_version": "domain.frontier/v1",
        "identity": data["identity"],
        "policy": data["policy"],
        "cycle_ordinal": data["cycle_ordinal"],
        "event_ordinal": data["event_ordinal"],
        "relations": data["relations"],
        "current_verdict": max(
            (
                item["ref"]
                for item in data["objects"]
                if item["ref"]["kind"] == "verdict"
            ),
            key=lambda ref: ref["version"],
        ),
        "objects": data["objects"],
        "events": data["events"],
        "unresolved_signals": [],
        "unresolved_escalation": None,
        "stale": [],
        "status": "converged",
    }
    data["frontier_hash"] = content_hash(frontier_data)
    data["convergence_report"]["frontier_hash"] = data["frontier_hash"]
    data["snapshot_hash"] = content_hash(
        {key: value for key, value in data.items() if key != "snapshot_hash"}
    )
    mutated = ConvergenceSnapshot.model_validate(data)
    with pytest.raises(ValueError, match="event.*hash|hash.*event"):
        verify_snapshot(mutated)


def test_offline_verifier_rejects_unsupported_snapshot_schema() -> None:
    process, _, store = run_process("deterministic-process.yaml")
    snapshot = store.load_snapshot(process["identity"]["run_id"])
    assert snapshot is not None
    data = snapshot.model_dump(mode="json")
    data["schema_version"] = "domain.snapshot/v999"
    data["snapshot_hash"] = content_hash(
        {key: value for key, value in data.items() if key != "snapshot_hash"}
    )
    mutated = ConvergenceSnapshot.model_validate(data)
    with pytest.raises(ValueError, match="schema"):
        verify_snapshot(mutated)
