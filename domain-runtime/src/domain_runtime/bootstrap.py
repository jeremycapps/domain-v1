from __future__ import annotations

from domain_runtime.kernel.admission import admit_event
from domain_runtime.protocol.enums import NodeStatus, RoleName, RunStatus, Signal
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.relations import NodeState, RelationHeads


def initial_frontier(identity: RunIdentity, policy: RunPolicy) -> DomainFrontier:
    pending = {
        role: NodeState(
            role=role,
            status=NodeStatus.PENDING,
            input_frontier_hash="genesis",
            pending_reason="initial scheduling",
        )
        for role in (RoleName.AUTHOR, RoleName.IMPLEMENTER, RoleName.VERIFIER)
    }
    start = admit_event(
        ProposedEvent(
            event_id=f"{identity.run_id}:start",
            role=RoleName.ORCHESTRATOR,
            signal=Signal.START,
            role_local_ordinal=0,
            payload={"schema_version": "domain.frontier/v1"},
        ),
        ordinal=1,
        cycle=0,
    )
    return DomainFrontier.create(
        identity=identity,
        policy=policy,
        cycle_ordinal=0,
        event_ordinal=1,
        relations=RelationHeads(
            authored_state=pending[RoleName.AUTHOR],
            implemented_state=pending[RoleName.IMPLEMENTER],
            verified_state=pending[RoleName.VERIFIER],
        ),
        objects=(),
        events=(start,),
        unresolved_signals=(),
        stale=(),
        status=RunStatus.RUNNING,
    )

