from __future__ import annotations

from domain_runtime.kernel.admission import admit_event
from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.kernel.snapshot import construct_snapshot
from domain_runtime.protocol.enums import RoleName, RunStatus
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.ids import RunIdentity


def replay(frontier: DomainFrontier) -> DomainFrontier:
    """Return the admitted frontier unchanged; replay cannot mutate Domain history."""
    return frontier


def fork_frontier(
    parent: DomainFrontier,
    *,
    run_id: str,
    branch_id: str,
) -> DomainFrontier:
    """Create a child run preserving parent history and allocating new identity."""
    if run_id == parent.identity.run_id or branch_id == parent.identity.branch_id:
        raise ValueError("fork requires distinct run and branch identities")
    parent_snapshot_id = None
    if parent.status is RunStatus.CONVERGED:
        report = evaluate_convergence(parent)
        parent_snapshot_id = construct_snapshot(parent, report).snapshot_hash
    identity = RunIdentity(
        program_id=parent.identity.program_id,
        process_id=parent.identity.process_id,
        run_id=run_id,
        branch_id=branch_id,
        parent_run_id=parent.identity.run_id,
        parent_snapshot_id=parent_snapshot_id,
    )
    fork_event = admit_event(
        ProposedEvent(
            event_id=f"{run_id}:fork",
            role=RoleName.ORCHESTRATOR,
            signal=None,
            role_local_ordinal=0,
            payload={
                "event_kind": "fork",
                "parent_run_id": parent.identity.run_id,
                "parent_branch_id": parent.identity.branch_id,
                "parent_frontier_hash": parent.frontier_hash,
                "parent_snapshot_id": parent_snapshot_id,
            },
        ),
        ordinal=1,
        cycle=0,
    )
    return DomainFrontier.create(
        **parent.model_dump(
            mode="python",
            exclude={
                "frontier_hash",
                "identity",
                "status",
                "events",
                "event_ordinal",
                "cycle_ordinal",
            },
        ),
        identity=identity,
        cycle_ordinal=0,
        events=(fork_event,),
        event_ordinal=fork_event.ordinal,
        status=RunStatus.RUNNING,
    )
