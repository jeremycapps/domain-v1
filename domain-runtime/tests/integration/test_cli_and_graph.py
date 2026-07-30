from __future__ import annotations

import os
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver

import domain_runtime.adapters.langgraph.graph as graph_module
from domain_runtime.adapters.langgraph.graph import build_graph
from domain_runtime.protocol.enums import FailureCode
from domain_runtime.protocol.failures import DomainError
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.runtime import run_deterministic
from domain_runtime.serialization.verify import verify_snapshot_file
from domain_runtime.storage.memory import MemoryAdmissionStore
from tests.conftest import load_process
from tests.conftest import ROOT



def clean_env() -> dict[str, str]:
    allowed = {"PATH", "TMPDIR", "LANG", "LC_ALL", "PYTHONPATH", "VIRTUAL_ENV"}
    env = {key: value for key, value in os.environ.items() if key in allowed}
    env.pop("OPENAI_API_KEY", None)
    env.pop("LANGCHAIN_API_KEY", None)
    env["NO_PROXY"] = "*"
    return env


def test_graph_has_exact_substantive_topology() -> None:
    graph = build_graph(InMemorySaver()).get_graph()
    nodes = set(graph.nodes)
    assert {"author", "implementer", "verifier", "orchestrator"} <= nodes
    assert "validator" not in nodes
    edges = {(edge.source, edge.target) for edge in graph.edges}
    assert ("author", "orchestrator") in edges
    assert ("implementer", "orchestrator") in edges
    assert ("verifier", "orchestrator") in edges
    assert ("author", "implementer") not in edges
    assert ("implementer", "verifier") not in edges


def test_cli_run_export_and_offline_verify(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    output = tmp_path / "domain.yaml"
    command = [
        str(ROOT / ".venv" / "bin" / "domain"),
        "--state-dir",
        str(state_dir),
        "run",
        str(ROOT / "examples" / "deterministic-process.yaml"),
        "--output",
        str(output),
    ]
    run = subprocess.run(command, cwd=ROOT, env=clean_env(), text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
    assert output.exists()
    verify_snapshot_file(output)
    verify = subprocess.run(
        [
            str(ROOT / ".venv" / "bin" / "domain"),
            "--state-dir",
            str(tmp_path / "deleted-state"),
            "verify",
            str(output),
        ],
        cwd=ROOT,
        env=clean_env(),
        text=True,
        capture_output=True,
    )
    assert verify.returncode == 0, verify.stderr


def test_decimal_artifact_payload_survives_langgraph_state_roundtrip() -> None:
    process = load_process("deterministic-process.yaml")
    fixture = dict(process["fixture"])
    acceptance = dict(fixture["authored_acceptance"])
    criterion = dict(acceptance["criteria"][0])
    criterion["expected"] = Decimal("1.25")
    acceptance["criteria"] = [criterion]
    fixture["authored_acceptance"] = acceptance
    fixture["expected_result"] = {"statement": Decimal("1.25")}
    fixture["expected_evidence"] = {
        "observation": "deterministic_fixture",
        "statement_observed": Decimal("1.25"),
    }
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "decimal-roundtrip-run"}
    )
    store = MemoryAdmissionStore()

    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=fixture,
        store=store,
    )

    assert final.status.value == "converged"
    assert store.load_snapshot(identity.run_id) is not None


def test_authored_decimal_tolerance_is_inclusive_at_boundary() -> None:
    process = load_process("deterministic-process.yaml")
    fixture = dict(process["fixture"])
    acceptance = dict(fixture["authored_acceptance"])
    criterion = dict(acceptance["criteria"][0])
    criterion["expected"] = Decimal("1.00")
    criterion["tolerance"] = Decimal("0.10")
    acceptance["criteria"] = [criterion]
    fixture["authored_acceptance"] = acceptance
    fixture["expected_result"] = {"statement": Decimal("1.10")}
    fixture["expected_evidence"] = {
        "observation": "deterministic_fixture",
        "statement_observed": Decimal("1.10"),
    }
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "decimal-tolerance-boundary-run"}
    )
    store = MemoryAdmissionStore()

    final = run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=fixture,
        store=store,
    )

    assert final.status.value == "converged"
    assert store.load_snapshot(identity.run_id) is not None


def test_ec020_parallel_unreduced_write_is_structured_conflict(
    monkeypatch,
) -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-020-parallel-conflict"}
    )
    store = MemoryAdmissionStore()

    def force_parallel(state, runtime):
        return {
            "frontier": state["frontier"],
            "scheduled_roles": ("author", "implementer"),
            "terminal_status": "running",
        }

    def first_writer(state, runtime):
        return {"author_proposal": {"writer": "author"}}

    def second_writer(state, runtime):
        return {"author_proposal": {"writer": "implementer"}}

    monkeypatch.setattr(graph_module, "orchestrator_node", force_parallel)
    monkeypatch.setattr(graph_module, "author_node", first_writer)
    monkeypatch.setattr(graph_module, "implementer_node", second_writer)

    with pytest.raises(DomainError) as raised:
        run_deterministic(
            identity=identity,
            policy=RunPolicy.model_validate(process["policy"]),
            fixture=process["fixture"],
            store=store,
        )
    assert raised.value.failure.code is FailureCode.CONCURRENT_UPDATE_CONFLICT
    assert store.load_snapshot(identity.run_id) is None


def test_ec043_langgraph_checkpoint_cannot_verify_as_domain_snapshot(
    tmp_path: Path,
) -> None:
    process = load_process("deterministic-process.yaml")
    identity = RunIdentity.model_validate(
        {**process["identity"], "run_id": "ec-043-checkpoint-export"}
    )
    checkpointer = InMemorySaver()
    run_deterministic(
        identity=identity,
        policy=RunPolicy.model_validate(process["policy"]),
        fixture=process["fixture"],
        store=MemoryAdmissionStore(),
        checkpointer=checkpointer,
    )
    checkpoint = checkpointer.get_tuple(
        {"configurable": {"thread_id": identity.thread_id}}
    )
    assert checkpoint is not None
    exported = tmp_path / "checkpoint-as-snapshot.yaml"
    exported.write_text(
        yaml.safe_dump(checkpoint.checkpoint, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(Exception):
        verify_snapshot_file(exported)
