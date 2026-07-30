from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.runtime import run_deterministic
from domain_runtime.storage.memory import MemoryAdmissionStore


def _repository_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "examples" / "deterministic-process.yaml").exists():
            return parent
    raise RuntimeError("Domain runtime repository root not found")


ROOT = _repository_root()


def load_process(name: str) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        yaml.safe_load((ROOT / "examples" / name).read_text(encoding="utf-8")),
    )


def run_process(name: str, *, fixture_updates: dict[str, Any] | None = None):
    process = load_process(name)
    fixture = dict(process["fixture"])
    fixture.update(fixture_updates or {})
    identity = RunIdentity.model_validate(process["identity"])
    policy = RunPolicy.model_validate(process["policy"])
    store = MemoryAdmissionStore()
    frontier = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=fixture,
        store=store,
    )
    return process, frontier, store


@pytest.fixture
def direct_process() -> dict[str, Any]:
    return load_process("deterministic-process.yaml")
