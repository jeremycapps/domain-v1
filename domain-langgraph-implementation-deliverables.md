---
title: Domain LangGraph Implementation Deliverables
date: 2026-07-29
status: ready_for_implementation
document_role: execution_handoff
implementation_target: Python LangGraph StateGraph
canonical_source: domain-example.yaml
scope: smallest executable Domain convergence runtime
---

# Domain LangGraph Implementation Deliverables

## Executive instruction

Implement Domain as a semantic convergence protocol executed by LangGraph.

Domain consists of:

- three active nodes: **Author**, **Implementer**, and **Verifier**;
- six maintained relations: three between the active nodes and three from the active nodes to the Orchestrator;
- one **Orchestrator sink** that evaluates the combined state;
- one recoverable snapshot emitted only at convergence.

LangGraph is the execution backend. It schedules functions, commits state at super-step boundaries, checkpoints runs, and resumes interrupted work. It must not redefine Domain’s roles, relations, version semantics, or closure rules.

The required outcome is an executable reference implementation that can load a Domain process, run the three responsibilities until they converge or suspend, and serialize the resulting Domain snapshot.

## 1. Architectural constraints

The implementation must preserve these distinctions.

| Domain concept | LangGraph implementation | Must not become |
|---|---|---|
| Author, Implementer, Verifier | StateGraph nodes | Hard-coded model providers |
| Maintained relations | Typed state fields/channels | LangGraph control-flow edges |
| Orchestrator sink | Deterministic reducer/router node | A fourth substantive agent |
| Synchronous cycle | Pregel super-step frontier | Simultaneous wall-clock writes |
| Reactivation | Conditional routing | A Domain relation |
| Run recovery | LangGraph checkpoint | A completed Domain snapshot |
| Domain output | Explicit admitted snapshot | An arbitrary final checkpoint |

LangGraph uses bulk-synchronous execution: actors selected for a step read the same committed state, their writes remain invisible to one another during that step, and the writes become visible at the next step. This is the execution behavior Domain should use for coherent version frontiers.

The first implementation must use `StateGraph`, not the lower-level `Pregel` API. Direct Pregel construction is deferred unless StateGraph proves unable to express Domain’s scheduling or channel semantics.

## 2. Canonical runtime topology

The LangGraph control graph is not the Domain work-state graph.

```text
START
  ↓
Orchestrator
  ├── schedules Author
  ├── schedules Implementer
  ├── schedules Verifier
  ├── suspends for escalation
  └── admits Snapshot → END

Author / Implementer / Verifier
  ↓
Orchestrator
```

The Orchestrator may schedule more than one active node in the same super-step when their required inputs are current and they write to non-conflicting state channels.

The six Domain relations remain data:

| Writer | Relation | Reader |
|---|---|---|
| Author | `contract` | Implementer |
| Author | `validation_reference` | Verifier |
| Implementer | `result_and_evidence` | Verifier |
| Author | `authored_state` | Orchestrator |
| Implementer | `implemented_state` | Orchestrator |
| Verifier | `verified_state` | Orchestrator |

## 3. Deliverable 1 — Package and dependency scaffold

Create a Python package with a locked dependency set and no required model provider.

Recommended structure:

```text
domain_runtime/
  pyproject.toml
  src/domain_runtime/
    models.py
    relations.py
    roles.py
    author.py
    implementer.py
    verifier.py
    orchestrator.py
    convergence.py
    graph.py
    persistence.py
    snapshot.py
    measurement.py
    serialization.py
    errors.py
    cli.py
  examples/
    domain-example.yaml
    deterministic_process.yaml
  tests/
    unit/
    integration/
    recovery/
    fixtures/
```

Required dependencies:

- `langgraph`;
- `pydantic` for validated runtime objects;
- a YAML parser;
- `pytest`;
- a development checkpointer suitable for tests and local execution.

Pin exact versions in the lockfile. Keep LangChain, LangSmith, and any model SDK optional.

Acceptance:

- the package installs in a clean environment;
- `python -m domain_runtime --help` succeeds;
- tests can execute without network access or model credentials.

## 4. Deliverable 2 — Typed Domain protocol

Define the canonical state independently of LangGraph so it can be executed by another backend later.

At minimum, implement:

```python
DomainRunState
VersionedArtifact[T]
DependencyRef
NodeState
Signal
Verdict
Escalation
ProposedEvent
AdmittedEvent
ConvergenceSnapshot
```

Every durable artifact must contain:

- stable object ID;
- object kind;
- monotonic version;
- canonical content hash;
- producing role;
- producing cycle ordinal;
- dependency references;
- payload.

Every node state must contain:

- node name;
- local status: `pending`, `active`, `settled`, `blocked`, or `escalated`;
- versions read;
- versions written;
- pending update reason, if any;
- emitted signal, if any;
- escalation record, if any.

Canonical node name: `verifier`. Accept `validator` only as an intake compatibility alias; never emit it in new Domain state.

Signals remain runtime events, not graph edges:

```text
start
next
change
exception
escalation
end
```

Origin constraints:

- `start` begins a run;
- `next` reports that a local responsibility is settled and a dependent responsibility may be evaluated;
- `change` requests reauthoring of the current contract or validation reference;
- `exception` requests correction within the current authored meaning;
- `escalation` may originate from any active node when it cannot act legitimately;
- `end` may be emitted only by the Orchestrator after admitting a snapshot.

Acceptance:

- all invalid status, signal, and dependency combinations fail schema validation;
- versioned artifacts are content-addressable;
- canonical serialization produces the same hash for semantically identical input ordering;
- no hash-critical payload permits an unnormalized timestamp, unordered collection, or ambiguous floating-point value.

## 5. Deliverable 3 — Maintained relation state

Represent each Domain relation as a typed field in `DomainRunState`.

Required substantive state:

```text
contract
validation_reference
result
evidence
verdict
```

Required sink state:

```text
authored_state
implemented_state
verified_state
```

Dependency rules:

- a result identifies the exact contract version it implements;
- evidence identifies the exact result version it supports;
- a verdict identifies the exact result, evidence, and validation-reference versions it evaluates;
- a snapshot identifies every admitted artifact and verdict version it contains.

Staleness must be derived, never manually asserted as the only source of truth.

Examples:

- a new contract version makes the current result, evidence, and verdict stale;
- a new validation-reference version makes the current verdict stale, but not necessarily the result;
- a new result version makes the current evidence and verdict stale;
- a new evidence version makes the current verdict stale.

Acceptance:

- one pure function returns all stale artifacts and the reason for each;
- stale state cannot satisfy convergence;
- historical versions remain addressable after a new version is written;
- active nodes cannot overwrite objects owned by another active node.

## 6. Deliverable 4 — Pluggable role functions

Define each role as a callable protocol or interface:

```python
AuthorFunction
ImplementerFunction
VerifierFunction
```

Each role:

- receives a read-only view of the current committed Domain frontier;
- writes only its owned artifacts and local node state;
- returns proposed events rather than directly mutating the canonical event ledger;
- may declare itself settled;
- may raise an escalation;
- must be safe to re-run from the same committed input.

Ownership:

| Role | May write |
|---|---|
| Author | contract, validation reference, authored state |
| Implementer | result, evidence, implemented state |
| Verifier | verdict, verified state |
| Orchestrator | schedule, ordinal, staleness, admitted events, run status, snapshot |

Ship deterministic reference role functions before LLM-backed versions. The deterministic functions should execute a fixture process whose correct output is known.

LLM-backed roles, when later added, must return structured proposals validated by the same protocol models. They do not receive authority to mutate canonical state directly.

Acceptance:

- each role is unit-tested as a pure transformation from committed state to proposed writes;
- the same input produces the same deterministic fixture output;
- a role cannot write a field outside its ownership boundary;
- role side effects use idempotency keys based on run ID, role, frontier, and operation.

## 7. Deliverable 5 — Deterministic Orchestrator sink

Implement the Orchestrator as deterministic code, not an LLM.

It must perform, in order:

1. validate the current state;
2. admit and deterministically order proposed events;
3. increment the cycle ordinal;
4. derive staleness from version dependencies;
5. detect escalation or an exhausted execution budget;
6. evaluate convergence;
7. admit a snapshot and emit `end`, or schedule the next eligible node set.

Scheduling rules:

- schedule Author when no valid contract or validation reference exists, when reauthoring is requested, or when authored state is unsettled;
- schedule Implementer when the contract is current but the result is absent, stale, exceptional, or unsettled;
- schedule Verifier when the validation reference, result, and evidence are current but the verdict is absent, stale, or unsettled;
- schedule multiple nodes only when their current inputs permit independent work;
- suspend when escalation requires authority or information outside the run;
- fail with a bounded non-convergence result when the maximum cycle count is reached.

Do not allow active nodes to append concurrently to one canonical event list. Each node should write proposed events to its own role-scoped channel. The Orchestrator must merge and admit them in one deterministic order.

Acceptance:

- routing is a pure function of committed Domain state;
- no LLM decides whether the graph has converged;
- parallel role writes do not produce update conflicts or nondeterministic event order;
- every loop has a configurable cycle limit;
- cycle exhaustion returns `non_convergent`, never a false snapshot.

## 8. Deliverable 6 — Convergence kernel and snapshot admission

Implement `evaluate_convergence(state) -> ConvergenceReport`.

Convergence requires all of the following:

- the contract and validation reference are settled;
- the result implements the current contract version;
- the evidence supports the current result version;
- the verdict evaluates the current result, evidence, and validation-reference versions;
- the verdict is conforming;
- no artifact is stale;
- all three active nodes are locally settled;
- no proposed write is unadmitted;
- no update, exception, change, or escalation remains unresolved.

The output is not merely the implemented result. The admitted snapshot must include or resolve within the same portable package:

- contract version;
- validation-reference version;
- result version;
- evidence version or references;
- verdict version;
- admitted event ordinal;
- canonical hashes;
- run, process, and program identity.

The snapshot ID must be derived from canonical snapshot content, not from a random UUID alone.

Acceptance:

- only the Orchestrator can admit a snapshot;
- no arbitrary LangGraph checkpoint is treated as a Domain snapshot;
- changing any included artifact changes the snapshot hash;
- serializing, loading, and revalidating a snapshot preserves identity;
- a closed run cannot silently resume against mutated dependencies; it must fork or begin a new run.

## 9. Deliverable 7 — LangGraph StateGraph adapter

Build the executable graph:

```text
START → Orchestrator
Orchestrator → Author | Implementer | Verifier | Interrupt | Snapshot
Author → Orchestrator
Implementer → Orchestrator
Verifier → Orchestrator
Snapshot → END
```

Use:

- conditional routing or `Command` for Orchestrator scheduling;
- parallel destinations only for active nodes chosen for the same next super-step;
- a checkpointer at compile time;
- a unique `thread_id` per Domain run;
- streamed state updates for inspection.

Do not mix static and dynamic routing from the same Orchestrator node.

Acceptance:

- the deterministic example reaches `END` with one admitted snapshot;
- graph state shows the expected version frontier at every super-step;
- a contract update reactivates Implementer and then Verifier;
- a result update reactivates Verifier without unnecessarily reauthoring;
- the graph cannot bypass the Orchestrator between active nodes.

## 10. Deliverable 8 — Persistence, interruption, and recovery

Use LangGraph checkpoints for durable execution, failure recovery, inspection, replay, and human-in-the-loop suspension.

Development:

- in-memory checkpointer for unit tests;
- SQLite-backed checkpointer for local CLI runs.

Production adapter:

- PostgreSQL-backed checkpointer or deployment-managed persistence.

Escalation must suspend the run with a structured payload containing:

- originating role;
- current frontier;
- reason;
- missing authority, evidence, access, or capability;
- permissible resume inputs.

Resuming must validate the supplied resolution, record a new event, and reactivate the correct role.

Any side effect that can occur before an interrupt or retry must be idempotent. Prefer moving side effects into dedicated nodes or adapters.

Acceptance:

- terminate the process mid-run, restart it, and reach the same snapshot;
- successful writes from a partially failed parallel super-step are not duplicated on resume;
- replay and fork preserve the original execution history;
- resuming an escalation with invalid data fails validation without advancing the frontier;
- checkpoint deletion does not alter an already exported Domain snapshot.

## 11. Deliverable 9 — Portable serialization and CLI

Provide commands:

```text
domain run PROCESS_FILE
domain resume RUN_ID --resolution RESOLUTION_FILE
domain inspect RUN_ID
domain history RUN_ID
domain verify SNAPSHOT_FILE
domain export RUN_ID --output domain.yaml
```

`domain run` must:

1. load and validate the process input;
2. assign program, process, and run identities;
3. initialize the LangGraph thread;
4. stream role and sink updates;
5. exit with a clear terminal status;
6. export a snapshot only when Domain convergence succeeds.

Terminal statuses:

```text
converged
suspended
non_convergent
failed
```

Acceptance:

- a fresh environment can run the supplied deterministic example;
- the exported `domain.yaml` alone is sufficient to verify and inspect the closed run;
- CLI output distinguishes role settlement from process end;
- exit codes distinguish success, suspension, non-convergence, and execution failure.

## 12. Deliverable 10 — Measurement and kinematic extension

Do not assign numeric “position” directly to a role. Implement a measurement interface:

```python
MeasurementQuery
MeasurementObservation
MotionMetrics
```

A query projects a committed graph frontier into a scalar or vector:

\[
x_n = q(S_n)
\]

Finite differences are canonical:

\[
v_n = x_n - x_{n-1}
\]

\[
a_n = v_n - v_{n-1}
\]

Required semantics:

- the measurement query and version are stored with every observation;
- values from different queries or reference states are not placed on one trajectory;
- a contract or query change starts a new segment or explicitly rebases the series;
- `unknown` is preserved and never converted to zero;
- continuous kinematic equations are optional forecasts, not canonical execution truth.

Initial useful measurements:

- acceptance criteria satisfied;
- unresolved requirements;
- evidence coverage;
- distance from target state.

This extension may classify a run as progressing, decelerating, stalled, oscillating, or insufficiently measured. It must not replace the structural convergence test.

Acceptance:

- two consecutive observations produce velocity;
- three consecutive observations produce acceleration;
- insufficient history returns `unknown`;
- measurements cannot close a structurally stale or nonconforming run;
- changing the measurement query prevents silent comparison with the previous trajectory.

## 13. Deliverable 11 — Required test matrix

Implement at least these integration cases.

| Case | Expected result |
|---|---|
| Happy path | One conforming snapshot, then `end` |
| Contract revision | Result, evidence, and verdict become stale; Implementer and Verifier rerun |
| Validation revision | Verdict becomes stale; Verifier reruns |
| Result revision | Evidence and verdict become stale; Verifier cannot accept the old evidence |
| Repairable nonconformance | Verifier emits `exception`; Implementer is reactivated |
| Meaning change required | Implementer emits `change`; Author is reactivated |
| Escalation from Author | Run suspends |
| Escalation from Implementer | Run suspends |
| Escalation from Verifier | Run suspends |
| Stale false-positive attempt | Sink refuses closure |
| Parallel eligible nodes | Writes merge without conflict or nondeterministic event order |
| Cycle exhaustion | `non_convergent`, no snapshot |
| Crash and resume | Final snapshot matches uninterrupted execution |
| Replay | Original history remains intact |
| Fork | New branch receives a distinct run or branch identity |
| Deterministic repeat | Equivalent deterministic inputs produce equivalent snapshot content hashes |
| Unknown measurement | Remains unknown; never treated as zero |

Property tests should generate version combinations and prove that no stale dependency graph can satisfy convergence.

## 14. Deliverable 12 — Documentation and executable example

Ship:

- architecture README explaining Domain versus LangGraph responsibilities;
- state schema reference;
- role-authoring guide;
- convergence and staleness specification;
- persistence and recovery guide;
- deterministic walkthrough showing every super-step;
- LLM adapter guide that makes model providers optional;
- one example exported `domain.yaml`;
- one event-history trace for the example.

The walkthrough must show:

1. initial empty frontier;
2. Author writes contract and validation reference;
3. Implementer writes result and evidence against the contract version;
4. Verifier writes a verdict against the exact authored and implemented versions;
5. Orchestrator proves all nodes settled at one frontier;
6. Orchestrator admits the snapshot and emits `end`.

## 15. Implementation order

Execute in this order:

1. Package scaffold.
2. Protocol models and canonical serialization.
3. Dependency and staleness functions.
4. Convergence kernel.
5. Deterministic role fixtures.
6. Deterministic Orchestrator.
7. StateGraph adapter.
8. Test matrix for the in-memory graph.
9. Durable checkpointer and interrupt/resume flow.
10. Snapshot export and CLI.
11. Measurement interface and finite-difference metrics.
12. Optional LLM role adapters.

Do not begin with prompts, agents, tools, or a user interface. The protocol must first prove that deterministic functions can converge, suspend, recover, and emit an independently verifiable snapshot.

## 16. Definition of done

The Domain LangGraph reference implementation is complete when:

- a clean install runs the deterministic example without network access;
- the execution contains exactly three substantive role nodes plus the Orchestrator sink;
- all six Domain relations exist as maintained typed state;
- the Orchestrator alone owns routing, staleness, closure, and snapshot admission;
- contract, result, evidence, and verdict versions remain traceable;
- stale or unresolved state can never close;
- escalation suspends and resumes safely;
- crash recovery does not duplicate admitted events or external effects;
- the resulting portable `domain.yaml` verifies independently of the LangGraph checkpoint;
- the complete required test matrix passes;
- optional LLM-backed roles can be substituted without changing the Domain protocol.

## 17. Non-goals for the first implementation

Do not include:

- a general multi-agent framework;
- arbitrary user-defined graph topology;
- a web interface;
- direct construction with the Pregel API;
- automatic selection of kinematic equations as a closure condition;
- LangGraph checkpoints as canonical Domain output;
- model-specific state embedded in the Domain schema;
- knowledge storage unrelated to the bounded process;
- program- or organization-wide orchestration beyond one process run.

## Implementation doctrine

> **Domain defines the responsibilities, maintained relations, convergence test, and recoverable output. LangGraph executes the cycles.**

> **Author establishes what should become true. Implementer establishes what became true. Verifier establishes their relationship. The Orchestrator admits the state only when all three are settled at one coherent version frontier.**

## Current technical references

- [LangGraph runtime and bulk-synchronous super-steps](https://docs.langchain.com/oss/python/langgraph/pregel)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [LangGraph time travel](https://docs.langchain.com/oss/python/langgraph/use-time-travel)
- [LangGraph testing](https://docs.langchain.com/oss/python/langgraph/test)

