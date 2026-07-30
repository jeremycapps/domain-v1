from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from domain_runtime.kernel.admission import OrchestratorDecision
from domain_runtime.protocol.canonical import canonicalize, content_hash
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.snapshots import ConvergenceSnapshot
from domain_runtime.storage.base import AdmissionResult

RELATION_NAMES = (
    "contract",
    "validation_reference",
    "result_and_evidence",
    "authored_state",
    "implemented_state",
    "verified_state",
)


def _json(value: object) -> str:
    return canonicalize(value).decode("utf-8")


class SqliteAdmissionStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.execute("PRAGMA foreign_keys = ON")
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        self.connection.executescript(schema)

    def close(self) -> None:
        self.connection.close()

    def create_run(self, frontier: DomainFrontier) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO runs(run_id,status,current_frontier_hash,identity_json) VALUES(?,?,?,?)",
                (
                    frontier.identity.run_id,
                    frontier.status.value,
                    frontier.frontier_hash,
                    _json(frontier.identity),
                ),
            )
            self._insert_frontier(frontier)

    def _insert_frontier(self, frontier: DomainFrontier) -> None:
        run_id = frontier.identity.run_id
        self.connection.execute(
            "INSERT OR IGNORE INTO frontiers(run_id,frontier_hash,cycle_ordinal,frontier_json)"
            " VALUES(?,?,?,?)",
            (run_id, frontier.frontier_hash, frontier.cycle_ordinal, _json(frontier)),
        )
        relations = frontier.relations.model_dump(mode="json")
        for name in RELATION_NAMES:
            self.connection.execute(
                "INSERT OR IGNORE INTO relations(run_id,frontier_hash,relation_name,relation_json)"
                " VALUES(?,?,?,?)",
                (run_id, frontier.frontier_hash, name, _json(relations[name])),
            )
        for artifact in frontier.objects:
            self.connection.execute(
                "INSERT OR IGNORE INTO objects"
                "(run_id,object_id,version,kind,content_hash,artifact_json) VALUES(?,?,?,?,?,?)",
                (
                    run_id,
                    artifact.ref.object_id,
                    artifact.ref.version,
                    artifact.ref.kind.value,
                    artifact.ref.content_hash,
                    _json(artifact),
                ),
            )
        for event in frontier.events:
            self.connection.execute(
                "INSERT OR IGNORE INTO events(run_id,event_ordinal,event_id,event_json)"
                " VALUES(?,?,?,?)",
                (run_id, event.ordinal, event.event_id, _json(event)),
            )

    def load_frontier(self, run_id: str) -> DomainFrontier:
        row = self.connection.execute(
            "SELECT f.frontier_json FROM runs r JOIN frontiers f"
            " ON f.run_id=r.run_id AND f.frontier_hash=r.current_frontier_hash"
            " WHERE r.run_id=?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return DomainFrontier.model_validate(json.loads(row[0]))

    def commit(
        self,
        base_frontier_hash: str,
        proposals: tuple[RoleProposal, ...],
        decision: OrchestratorDecision,
    ) -> AdmissionResult:
        run_id = decision.candidate_frontier.identity.run_id
        with self.connection:
            current_row = self.connection.execute(
                "SELECT current_frontier_hash FROM runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if current_row is None:
                raise KeyError(run_id)
            current_hash = current_row[0]
            duplicate = True
            original_decision: OrchestratorDecision | None = None
            for proposal in proposals:
                digest = content_hash(proposal)
                row = self.connection.execute(
                    "SELECT proposal_hash, decision_json FROM idempotency_keys"
                    " WHERE run_id=? AND idempotency_key=?",
                    (run_id, proposal.idempotency_key),
                ).fetchone()
                if row is None:
                    duplicate = False
                elif row[0] != digest:
                    raise ValueError("idempotency key reused with different content")
                else:
                    original_decision = OrchestratorDecision.model_validate(
                        json.loads(row[1])
                    )
            if current_hash != base_frontier_hash:
                if duplicate and original_decision is not None:
                    return AdmissionResult(
                        frontier=original_decision.candidate_frontier,
                        decision=original_decision,
                    )
                raise ValueError("base frontier changed before admission")
            for proposal in proposals:
                self.connection.execute(
                    "INSERT OR IGNORE INTO idempotency_keys"
                    "(run_id,idempotency_key,proposal_id,proposal_hash,decision_json)"
                    " VALUES(?,?,?,?,?)",
                    (
                        run_id,
                        proposal.idempotency_key,
                        proposal.proposal_id,
                        content_hash(proposal),
                        _json(decision),
                    ),
                )
            self._insert_frontier(decision.candidate_frontier)
            if decision.snapshot is not None:
                self.connection.execute(
                    "INSERT INTO snapshots(run_id,snapshot_hash,snapshot_json) VALUES(?,?,?)"
                    " ON CONFLICT(run_id) DO NOTHING",
                    (
                        run_id,
                        decision.snapshot.snapshot_hash,
                        _json(decision.snapshot),
                    ),
                )
                existing = self.connection.execute(
                    "SELECT snapshot_hash FROM snapshots WHERE run_id=?", (run_id,)
                ).fetchone()
                if existing is None or existing[0] != decision.snapshot.snapshot_hash:
                    raise ValueError("one run may admit at most one snapshot")
            updated = self.connection.execute(
                "UPDATE runs SET status=?, current_frontier_hash=?"
                " WHERE run_id=? AND current_frontier_hash=?",
                (
                    decision.status.value,
                    decision.candidate_frontier.frontier_hash,
                    run_id,
                    base_frontier_hash,
                ),
            )
            if updated.rowcount != 1:
                raise ValueError("optimistic frontier comparison failed")
        return AdmissionResult(frontier=decision.candidate_frontier, decision=decision)

    def load_snapshot(self, run_id: str) -> ConvergenceSnapshot | None:
        row = self.connection.execute(
            "SELECT snapshot_json FROM snapshots WHERE run_id=?", (run_id,)
        ).fetchone()
        return None if row is None else ConvergenceSnapshot.model_validate(json.loads(row[0]))
