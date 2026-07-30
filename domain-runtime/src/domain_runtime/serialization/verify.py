from __future__ import annotations

from pathlib import Path

from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.enums import RunStatus, Signal
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.snapshots import ConvergenceSnapshot
from domain_runtime.serialization.yaml import load_snapshot


def verify_snapshot(snapshot: ConvergenceSnapshot) -> ConvergenceSnapshot:
    if snapshot.schema_version != "domain.snapshot/v1":
        raise ValueError(f"unsupported snapshot schema: {snapshot.schema_version}")
    for event in snapshot.events:
        event_envelope = event.model_dump(mode="json", exclude={"content_hash"})
        expected_event_hash = content_hash(event_envelope)
        if event.content_hash != expected_event_hash:
            raise ValueError(
                f"event hash mismatch at ordinal {event.ordinal}: "
                f"expected {expected_event_hash}, got {event.content_hash}"
            )
    end_events = [event for event in snapshot.events if event.signal == Signal.END]
    if len(end_events) != 1 or snapshot.events[-1].signal != Signal.END:
        raise ValueError("snapshot must contain exactly one final end event")
    if snapshot.event_ordinal != len(snapshot.events):
        raise ValueError("snapshot event history is incomplete")
    verdict_refs = tuple(
        artifact.ref
        for artifact in snapshot.objects
        if artifact.ref.kind.value == "verdict"
    )
    current_verdict = (
        max(verdict_refs, key=lambda ref: ref.version).model_dump(mode="json")
        if verdict_refs
        else None
    )
    frontier = DomainFrontier.model_validate(
        {
            "schema_version": "domain.frontier/v1",
            "identity": snapshot.identity.model_dump(mode="json"),
            "policy": RunPolicy.model_validate(snapshot.policy).model_dump(mode="json"),
            "cycle_ordinal": snapshot.cycle_ordinal,
            "event_ordinal": snapshot.event_ordinal,
            "relations": snapshot.relations.model_dump(mode="json"),
            "current_verdict": current_verdict,
            "objects": [artifact.model_dump(mode="json") for artifact in snapshot.objects],
            "events": [event.model_dump(mode="json") for event in snapshot.events],
            "unresolved_signals": [],
            "unresolved_escalation": None,
            "stale": [],
            "status": RunStatus.CONVERGED.value,
            "frontier_hash": snapshot.frontier_hash,
        }
    )
    report = evaluate_convergence(frontier)
    if not report.converged:
        raise ValueError("snapshot frontier is not independently converged")
    if report != snapshot.convergence_report:
        raise ValueError("snapshot convergence report does not match recomputation")
    return snapshot


def verify_snapshot_file(path: str | Path) -> ConvergenceSnapshot:
    return verify_snapshot(load_snapshot(path))
