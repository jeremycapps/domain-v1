from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from typing import Protocol

from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.enums import RoleName
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal


@dataclass(frozen=True)
class RoleContext:
    fixture: dict
    operation_idempotency_key: str | None = None


def external_operation_identity(
    *,
    frontier: DomainFrontier,
    role: RoleName,
    operation_name: str,
    operation_input: Any,
) -> str:
    return content_hash(
        {
            "run_id": frontier.identity.run_id,
            "role": role,
            "base_frontier_hash": frontier.frontier_hash,
            "operation_name": operation_name,
            "operation_input": operation_input,
        }
    )


class RoleFunction(Protocol):
    role: RoleName

    def propose(self, frontier: DomainFrontier, context: RoleContext) -> RoleProposal: ...
