# Domain Runtime

This package is the deterministic, provider-neutral reference runtime for the
Domain protocol.

Domain owns artifacts, maintained relations, admission, staleness, convergence,
and snapshots. LangGraph owns control-flow execution and checkpoints. A
LangGraph checkpoint or `END` is never a Domain snapshot.

The control graph has exactly three substantive active nodes (`author`,
`implementer`, `verifier`) feeding the deterministic `orchestrator` sink. The
optional `suspend` node is a mechanical interrupt adapter.

```bash
uv sync --all-extras
uv run domain run examples/deterministic-process.yaml --output domain.yaml
uv run domain verify domain.yaml
```

The exported snapshot is self-contained and verifies without either SQLite
database or LangGraph.

