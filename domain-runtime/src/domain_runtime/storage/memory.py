from __future__ import annotations

from domain_runtime.kernel.admission import OrchestratorDecision
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.snapshots import ConvergenceSnapshot
from domain_runtime.storage.base import AdmissionResult


class MemoryAdmissionStore:
    def __init__(self) -> None:
        self.frontiers: dict[str, DomainFrontier] = {}
        self.snapshots: dict[str, ConvergenceSnapshot] = {}
        self.idempotency: dict[tuple[str, str], tuple[str, AdmissionResult]] = {}

    def create_run(self, frontier: DomainFrontier) -> None:
        run_id = frontier.identity.run_id
        if run_id in self.frontiers:
            raise ValueError(f"run already exists: {run_id}")
        self.frontiers[run_id] = frontier

    def load_frontier(self, run_id: str) -> DomainFrontier:
        return self.frontiers[run_id]

    def commit(
        self,
        base_frontier_hash: str,
        proposals: tuple[RoleProposal, ...],
        decision: OrchestratorDecision,
    ) -> AdmissionResult:
        run_id = decision.candidate_frontier.identity.run_id
        current = self.frontiers[run_id]
        proposal_digests = {
            (run_id, proposal.idempotency_key): content_hash(proposal) for proposal in proposals
        }
        duplicates = all(
            self.idempotency.get(key) is not None
            and self.idempotency[key][0] == digest
            for key, digest in proposal_digests.items()
        )
        if current.frontier_hash != base_frontier_hash:
            if duplicates and proposals:
                return self.idempotency[(run_id, proposals[0].idempotency_key)][1]
            raise ValueError("base frontier changed before admission")
        for key, digest in proposal_digests.items():
            existing = self.idempotency.get(key)
            if existing is not None and existing[0] != digest:
                raise ValueError("idempotency key reused with different content")
        self.frontiers[run_id] = decision.candidate_frontier
        if decision.snapshot is not None:
            if run_id in self.snapshots and self.snapshots[run_id] != decision.snapshot:
                raise ValueError("one run may admit at most one snapshot")
            self.snapshots[run_id] = decision.snapshot
        result = AdmissionResult(frontier=decision.candidate_frontier, decision=decision)
        for key, digest in proposal_digests.items():
            self.idempotency[key] = (digest, result)
        return result

    def load_snapshot(self, run_id: str) -> ConvergenceSnapshot | None:
        return self.snapshots.get(run_id)
