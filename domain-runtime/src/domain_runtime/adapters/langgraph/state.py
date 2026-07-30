from __future__ import annotations

from typing import NotRequired, TypedDict


class DomainGraphState(TypedDict):
    identity: dict
    frontier: dict
    author_proposal: NotRequired[dict | None]
    implementer_proposal: NotRequired[dict | None]
    verifier_proposal: NotRequired[dict | None]
    author_failure: NotRequired[dict | None]
    implementer_failure: NotRequired[dict | None]
    verifier_failure: NotRequired[dict | None]
    resolution_proposal: NotRequired[dict | None]
    scheduled_roles: NotRequired[tuple[str, ...]]
    orchestrator_decision: NotRequired[dict | None]
    interrupt_payload: NotRequired[dict | None]
    terminal_status: NotRequired[str | None]
    snapshot_ref: NotRequired[dict | None]
    failure: NotRequired[dict | None]
