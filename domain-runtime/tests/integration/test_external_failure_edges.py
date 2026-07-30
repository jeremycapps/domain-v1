from __future__ import annotations

import pytest

from domain_runtime.protocol.enums import RunStatus
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.roles.deterministic import DeterministicImplementer
from domain_runtime.runtime import run_deterministic
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process


def test_ec048_role_timeout_is_bounded_and_never_invents_a_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-048-timeout-run"}
    )
    store = MemoryAdmissionStore()
    calls = 0

    def timeout(*_args: object, **_kwargs: object) -> object:
        nonlocal calls
        calls += 1
        raise TimeoutError("simulated model-backed role timeout")

    monkeypatch.setattr(DeterministicImplementer, "propose", timeout)
    frontier = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=8, max_retries=2),
        fixture=process["fixture"],
        store=store,
    )

    assert calls <= 3
    assert frontier.status in {RunStatus.FAILED, RunStatus.SUSPENDED}
    assert frontier.relations.result_and_evidence is None
    assert store.load_snapshot(identity.run_id) is None


def test_ec049_unavailable_external_evidence_blocks_or_escalates() -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-049-evidence-unavailable-run"}
    )
    fixture = dict(process["fixture"])
    fixture.pop("expected_evidence")
    store = MemoryAdmissionStore()

    frontier = run_deterministic(
        identity=identity,
        policy=RunPolicy(max_cycles=8),
        fixture=fixture,
        store=store,
    )

    assert frontier.status in {RunStatus.FAILED, RunStatus.SUSPENDED}
    assert frontier.relations.result_and_evidence is None
    assert store.load_snapshot(identity.run_id) is None
