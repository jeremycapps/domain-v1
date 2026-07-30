"""Implementation-owned public-seam smoke checks (not the Verifier suite)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import yaml

from domain_runtime.bootstrap import initial_frontier
from domain_runtime.kernel.admission import reduce_frontier
from domain_runtime.kernel.scheduling import eligible_roles
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.enums import RoleName, RunStatus, Signal
from domain_runtime.protocol.events import SignalRecord
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.snapshots import ConvergenceSnapshot
from domain_runtime.roles.base import RoleContext
from domain_runtime.roles.deterministic import DeterministicAuthor
from domain_runtime.runtime import run_deterministic
from domain_runtime.serialization.verify import verify_snapshot
from domain_runtime.storage.memory import MemoryAdmissionStore

ROOT = Path(__file__).resolve().parents[1]


def fixture(name: str) -> dict[str, Any]:
    value = yaml.safe_load((ROOT / "examples" / name).read_text(encoding="utf-8"))
    return cast(dict[str, Any], value)


def main() -> int:
    if content_hash({"b": 2, "a": 1}) != content_hash({"a": 1, "b": 2}):
        raise AssertionError("canonical object ordering changed identity")

    direct = fixture("deterministic-process.yaml")
    identity = RunIdentity.model_validate(direct["identity"])
    policy = RunPolicy.model_validate(direct["policy"])
    store = MemoryAdmissionStore()
    final = run_deterministic(
        identity=identity,
        policy=policy,
        fixture=direct["fixture"],
        store=store,
    )
    if final.status != RunStatus.CONVERGED:
        raise AssertionError("direct fixture did not converge")
    snapshot = store.load_snapshot(identity.run_id)
    if snapshot is None:
        raise AssertionError("converged run has no admitted snapshot")
    verify_snapshot(snapshot)

    tampered = snapshot.model_dump(mode="json")
    tampered["objects"][2]["payload"]["statement"] = "tampered"
    try:
        ConvergenceSnapshot.model_validate(tampered)
    except ValueError:
        pass
    else:
        raise AssertionError("tampered snapshot passed validation")

    zero_policy = RunPolicy(max_cycles=0)
    zero = initial_frontier(
        RunIdentity(
            program_id="domain-reference",
            process_id="zero-cycle",
            run_id="zero-cycle-run",
            branch_id="root",
        ),
        zero_policy,
    )
    zero_decision = reduce_frontier(zero, policy=zero_policy)
    if zero_decision.status != RunStatus.NON_CONVERGENT or zero_decision.snapshot:
        raise AssertionError("zero-cycle budget did not fail closed")

    parallel_policy = policy.model_copy(update={"allow_safe_parallelism": True})
    base = initial_frontier(
        RunIdentity(
            program_id="domain-reference",
            process_id="parallel",
            run_id="parallel-run",
            branch_id="root",
        ),
        parallel_policy,
    )
    author = DeterministicAuthor()
    proposal = author.propose(base, RoleContext(fixture=direct["fixture"]))
    authored = reduce_frontier(base, (proposal,), policy=parallel_policy).candidate_frontier
    validation_ref = authored.relations.validation_reference
    if validation_ref is None:
        raise AssertionError("authored frontier lacks validation reference")
    parallel_frontier = DomainFrontier.create(
        **authored.model_dump(
            mode="python",
            exclude={"frontier_hash", "unresolved_signals", "policy"},
        ),
        policy=parallel_policy,
        unresolved_signals=(
            SignalRecord(
                signal=Signal.CHANGE,
                origin=RoleName.VERIFIER,
                target_object_id=validation_ref.object_id,
                detail={"reason": "validation-only revision"},
            ),
        ),
    )
    if eligible_roles(parallel_frontier) != (
        RoleName.AUTHOR,
        RoleName.IMPLEMENTER,
    ):
        raise AssertionError("safe parallel eligibility was not derived")

    print(
        json.dumps(
            {
                "direct_frontier_hash": final.frontier_hash,
                "direct_snapshot_hash": snapshot.snapshot_hash,
                "safe_parallel_roles": [
                    role.value for role in eligible_roles(parallel_frontier)
                ],
                "tamper_rejected": True,
                "zero_cycle_status": zero_decision.status.value,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
