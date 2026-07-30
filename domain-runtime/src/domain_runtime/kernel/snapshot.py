from __future__ import annotations

from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.snapshots import ConvergenceReport, ConvergenceSnapshot


def construct_snapshot(
    frontier: DomainFrontier, report: ConvergenceReport
) -> ConvergenceSnapshot:
    if not report.converged or report.frontier_hash != frontier.frontier_hash:
        raise ValueError("snapshot requires convergence over the exact current frontier")
    return ConvergenceSnapshot.create(
        identity=frontier.identity,
        cycle_ordinal=frontier.cycle_ordinal,
        event_ordinal=frontier.event_ordinal,
        frontier_hash=frontier.frontier_hash,
        policy=frontier.policy.model_dump(mode="json"),
        objects=frontier.objects,
        relations=frontier.relations,
        events=frontier.events,
        convergence_report=report,
    )

