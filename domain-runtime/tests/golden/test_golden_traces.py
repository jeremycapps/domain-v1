from __future__ import annotations

import pytest

from domain_runtime.protocol.enums import RunStatus, Signal
from domain_runtime.serialization.verify import verify_snapshot
from tests.conftest import run_process


@pytest.mark.parametrize(
    ("fixture", "expected_status"),
    [
        ("deterministic-process.yaml", RunStatus.CONVERGED),
        ("repair-process.yaml", RunStatus.CONVERGED),
        ("contract-change-process.yaml", RunStatus.CONVERGED),
        ("validation-change-process.yaml", RunStatus.CONVERGED),
        ("oscillation-process.yaml", RunStatus.NON_CONVERGENT),
    ],
)
def test_golden_scenarios_have_exact_terminal_semantics(
    fixture: str, expected_status: RunStatus
) -> None:
    process, frontier, store = run_process(fixture)
    assert frontier.status is expected_status
    snapshot = store.load_snapshot(process["identity"]["run_id"])
    if expected_status is RunStatus.CONVERGED:
        assert snapshot is not None
        verify_snapshot(snapshot)
        assert sum(event.signal is Signal.END for event in snapshot.events) == 1
        assert snapshot.events[-1].signal is Signal.END
        assert len(snapshot.relations.model_fields) == 6
    else:
        assert snapshot is None


def test_direct_golden_snapshot_matches_committed_literal() -> None:
    _, frontier, store = run_process("deterministic-process.yaml")
    snapshot = store.load_snapshot(frontier.identity.run_id)
    assert snapshot is not None
    assert frontier.frontier_hash == (
        "84fbaa2f4154314e34c332c4014e3b13287097128274eeea2ec25e6249789a72"
    )
    assert snapshot.snapshot_hash == (
        "e08e7506dc8c37dc039d7c7d021e1b1417b058c63fc88b17f39bb97a078871d1"
    )

