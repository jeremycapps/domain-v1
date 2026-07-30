from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from domain_runtime.kernel.admission import OrchestratorDecision
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.snapshots import ConvergenceSnapshot


class AdmissionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: DomainFrontier
    decision: OrchestratorDecision


class AdmissionStore(Protocol):
    def create_run(self, frontier: DomainFrontier) -> None: ...

    def load_frontier(self, run_id: str) -> DomainFrontier: ...

    def commit(
        self,
        base_frontier_hash: str,
        proposals: tuple[RoleProposal, ...],
        decision: OrchestratorDecision,
    ) -> AdmissionResult: ...

    def load_snapshot(self, run_id: str) -> ConvergenceSnapshot | None: ...

