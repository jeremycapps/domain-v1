from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.storage.base import AdmissionStore


def memory_checkpointer() -> InMemorySaver:
    return InMemorySaver()


@contextmanager
def sqlite_checkpointer(path: str | Path) -> Iterator[SqliteSaver]:
    with SqliteSaver.from_conn_string(str(path)) as saver:
        yield saver


def reconcile_frontier(
    *,
    run_id: str,
    checkpoint_frontier: dict | None,
    admission_store: AdmissionStore,
) -> tuple[DomainFrontier, str]:
    """Reconcile execution state against authoritative admitted Domain state."""
    admitted = admission_store.load_frontier(run_id)
    if checkpoint_frontier is None:
        return admitted, "domain_reprojected"
    checkpoint = DomainFrontier.model_validate(checkpoint_frontier)
    if checkpoint.frontier_hash == admitted.frontier_hash:
        return admitted, "coherent"
    if checkpoint.cycle_ordinal < admitted.cycle_ordinal:
        return admitted, "domain_reprojected"
    if checkpoint.identity != admitted.identity:
        raise ValueError("checkpoint and Domain run identities differ")
    return admitted, "checkpoint_writes_require_readmission"
