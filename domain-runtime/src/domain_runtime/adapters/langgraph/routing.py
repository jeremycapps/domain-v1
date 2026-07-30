from __future__ import annotations

from langgraph.graph import END

from domain_runtime.adapters.langgraph.state import DomainGraphState


def route_from_orchestrator(state: DomainGraphState) -> str | list[str]:
    status = state.get("terminal_status")
    if status in ("converged", "non_convergent", "failed"):
        return END
    if status == "suspended":
        return "suspend"
    roles = list(state.get("scheduled_roles", ()))
    if not roles:
        return END
    return roles[0] if len(roles) == 1 else roles

