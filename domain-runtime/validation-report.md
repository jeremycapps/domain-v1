# Domain runtime validation report

Verdict: **conforming**. Signal: `next`. The implementation frontier is
eligible for Domain snapshot admission.

## Independent result

- Full offline suite: 88 passed, 0 failed, 0 skipped.
- Canonical edge matrix: 50 declared, 50 executable, 50 passed.
- Gates A through E: passed.
- Critical mutations: 9/9 killed, score 100%, no critical survivor.
- Ruff: passed.
- Mypy: passed across 50 source files.
- Deterministic smoke: passed.
- Model credentials and network: not required.

The EC-047 completion explicitly executes missing, extra, duplicate,
reordered, false-empty, malformed write/read manifests, plus a valid manifest
matching the actual staged set.

## Portable snapshot

Independent command:

```text
.venv/bin/domain verify examples/expected-snapshot.yaml
```

Result: valid without LangGraph.

- Frontier hash:
  `84fbaa2f4154314e34c332c4014e3b13287097128274eeea2ec25e6249789a72`
- Snapshot hash:
  `e08e7506dc8c37dc039d7c7d021e1b1417b058c63fc88b17f39bb97a078871d1`
- Snapshot file SHA-256:
  `2362948288853e148ec4e9f5c893be79c732460839e2e1bd2e3f85c12dc493e5`

## Exact commands

```text
.venv/bin/python -m pytest -q tests
.venv/bin/ruff check src tests
.venv/bin/mypy src
.venv/bin/python tools/smoke.py
.venv/bin/domain verify examples/expected-snapshot.yaml
```

There are no unresolved defects, required skips, expected failures, or
surviving critical mutations.
