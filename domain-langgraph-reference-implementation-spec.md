---
title: Domain LangGraph Reference Implementation Specification
date: 2026-07-29
status: ready_for_execution
document_role: implementation_specification
implementation_target: Python LangGraph StateGraph
canonical_protocol_source: domain-example.yaml
companion_deliverables: domain-langgraph-implementation-deliverables.md
companion_validation: domain-langgraph-validation-constraints.md
scope: smallest executable Domain convergence runtime
---

# Domain LangGraph Reference Implementation Specification

## Executive instruction

Implement the smallest executable Domain runtime as:

```text
Author + Implementer + Verifier
              ↓
      Orchestrator sink
              ↓
   admitted Domain snapshot
```

Author, Implementer, and Verifier are the three active Domain responsibilities.
The Orchestrator is a deterministic convergence sink. LangGraph schedules and
checkpoints the process, but Domain owns the protocol, maintained relations,
version frontier, admission rules, and recoverable snapshot.

The first implementation must prove the protocol with deterministic role
fixtures. It must run without network access or model credentials. LLM-backed
roles are optional adapters added only after the deterministic runtime passes
validation Gates A through E.

## 1. Mandatory implementation-agent setup

Before reading LangGraph implementation examples or writing runtime code, the
implementation agent must add the following documentation skill:

```bash
npx skills add https://github.com/langchain-ai/deepagents --skill langgraph-docs
```

This is a directive for the implementation agent. The skill provides current
LangGraph documentation and examples. It is not a source of Domain semantics
and does not authorize the agent to change the Domain protocol.

After adding the skill, the implementation agent must read these sources in
order:

1. `domain-example.yaml`
2. `domain-langgraph-implementation-deliverables.md`
3. `domain-langgraph-validation-constraints.md`
4. the current LangGraph StateGraph, persistence, checkpointer, interrupt, and
   testing documentation exposed by the skill

When the sources disagree, use this authority order:

1. `domain-example.yaml`
2. `domain-langgraph-validation-constraints.md`
3. `domain-langgraph-implementation-deliverables.md`
4. this implementation specification
5. LangGraph documentation
6. implementation code

The agent must stop and report `specification_conflict` rather than silently
resolving a conflict among the first four sources.

## 2. Required implementation result

The implementation must provide:

- a provider-neutral Python package;
- validated Domain protocol models independent of LangGraph;
- deterministic canonical serialization and hashing;
- an append-only Domain admission store;
- pure staleness, scheduling, and convergence kernels;
- deterministic Author, Implementer, and Verifier fixtures;
- a LangGraph StateGraph adapter;
- durable local checkpointing and interruption/resume;
- snapshot export and offline verification;
- a CLI;
- the complete required test suite; and
- one deterministic example that converges to a known snapshot.

The implementation is not complete merely because the LangGraph reaches
`END`. It is complete only when the Orchestrator has admitted a valid Domain
snapshot and the exported snapshot verifies without LangGraph.

## 3. Runtime boundaries

### 3.1 Domain owns

Domain owns:

- the identities of Program, Process, Run, Branch, objects, and snapshots;
- the three active responsibilities;
- the six maintained relations;
- object and event versioning;
- ownership and admission;
- dependency references;
- derived staleness;
- signal legality;
- convergence;
- terminal Domain status; and
- snapshot identity and verification.

### 3.2 LangGraph owns

LangGraph owns:

- super-step execution;
- active-node scheduling mechanics;
- control-flow routing;
- checkpoint creation;
- pending-write recovery;
- interruption and resume mechanics;
- state-history inspection; and
- execution streaming.

### 3.3 LangGraph must not own

LangGraph must not determine:

- whether a role is allowed to write an object;
- whether a dependency is current;
- whether a verdict is conforming;
- whether the Domain graph has converged;
- whether a checkpoint is a snapshot; or
- whether a run may emit `end`.

## 4. Package structure

Create this package shape unless a language-level constraint requires a
mechanical variation:

```text
domain-runtime/
├── pyproject.toml
├── uv.lock
├── README.md
├── src/domain_runtime/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── protocol/
│   │   ├── __init__.py
│   │   ├── ids.py
│   │   ├── enums.py
│   │   ├── references.py
│   │   ├── artifacts.py
│   │   ├── relations.py
│   │   ├── events.py
│   │   ├── proposals.py
│   │   ├── frontier.py
│   │   ├── snapshots.py
│   │   ├── failures.py
│   │   └── canonical.py
│   ├── kernel/
│   │   ├── ownership.py
│   │   ├── dependencies.py
│   │   ├── staleness.py
│   │   ├── admission.py
│   │   ├── scheduling.py
│   │   ├── convergence.py
│   │   ├── snapshot.py
│   │   └── measurement.py
│   ├── roles/
│   │   ├── base.py
│   │   ├── author.py
│   │   ├── implementer.py
│   │   ├── verifier.py
│   │   └── deterministic.py
│   ├── adapters/
│   │   └── langgraph/
│   │       ├── state.py
│   │       ├── context.py
│   │       ├── nodes.py
│   │       ├── routing.py
│   │       ├── graph.py
│   │       ├── checkpointing.py
│   │       └── failures.py
│   ├── storage/
│   │   ├── base.py
│   │   ├── memory.py
│   │   ├── sqlite.py
│   │   └── schema.sql
│   └── serialization/
│       ├── yaml.py
│       └── verify.py
├── examples/
│   ├── domain-example.yaml
│   ├── deterministic-process.yaml
│   └── expected-snapshot.yaml
└── tests/
    ├── unit/
    ├── property/
    ├── state_machine/
    ├── integration/
    ├── recovery/
    ├── mutation/
    ├── fixtures/
    └── golden/
```

Use Python 3.12 or later. Use `uv` or an equivalent lockfile-producing package
manager. Pin exact dependency versions in the lockfile rather than copying
unpinned versions from documentation.

Required runtime dependencies:

- `langgraph`;
- `langgraph-checkpoint-sqlite` for local durable execution;
- `pydantic` version 2;
- a safe YAML parser; and
- standard-library cryptographic hashing.

Required development dependencies:

- `pytest`;
- `pytest-asyncio`;
- `hypothesis`;
- coverage tooling;
- a mutation-testing tool; and
- static type and lint tooling.

Do not require LangChain, LangSmith, or a model-provider SDK for the
deterministic reference runtime.

## 5. Canonical protocol models

Implement Pydantic models for the Domain protocol. LangGraph state must use
serialized instances of these models; it must not replace them with an
independent competing schema.

### 5.1 Required identities

```python
class RunIdentity(BaseModel):
    program_id: str
    process_id: str
    run_id: str
    branch_id: str
    parent_run_id: str | None = None
    parent_snapshot_id: str | None = None
```

Rules:

- `program_id`, `process_id`, and `run_id` are required;
- every new run receives a unique `run_id`;
- `branch_id` is required even for the root branch;
- replay preserves identity and history;
- a fork creates a new run or branch identity;
- locator UUIDs may be random, but content integrity never depends on a random
  UUID alone; and
- LangGraph `thread_id` must be derived from the run identity and remain under
  the checkpointer's supported length.

### 5.2 Artifact reference

```python
class ArtifactRef(BaseModel):
    object_id: str
    kind: ArtifactKind
    version: int
    content_hash: str
```

### 5.3 Versioned artifact

```python
class VersionedArtifact(BaseModel):
    ref: ArtifactRef
    producing_role: RoleName
    producing_cycle: int
    dependencies: tuple[ArtifactRef, ...]
    payload: JsonValue
```

Required artifact kinds:

- `contract`;
- `validation_reference`;
- `result`;
- `evidence`;
- `verdict`; and
- `snapshot`.

Versions are positive, monotonic integers per stable `object_id`.

### 5.4 Node state

```python
class NodeState(BaseModel):
    role: RoleName
    status: NodeStatus
    input_frontier_hash: str
    versions_read: tuple[ArtifactRef, ...]
    versions_written: tuple[ArtifactRef, ...]
    pending_reason: str | None
    signal: Signal | None
    escalation: Escalation | None
```

Canonical roles:

```text
author
implementer
verifier
orchestrator
```

Accept `validator` only at intake. Normalize it to `verifier` before hashing,
storage, proposal validation, or event admission.

Required node statuses:

```text
pending
active
settled
blocked
escalated
```

### 5.5 Relation heads

The committed frontier must expose exactly these six maintained relations:

```python
class RelationHeads(BaseModel):
    contract: ArtifactRef | None
    validation_reference: ArtifactRef | None
    result_and_evidence: ResultEvidenceHead | None
    authored_state: NodeState
    implemented_state: NodeState
    verified_state: NodeState
```

The first three relations carry the substance of the work. The final three
carry each active node's current state to the Orchestrator sink.

`result_and_evidence` must preserve separate result and evidence identities,
versions, and hashes even though the maintained relation exposes them
together.

### 5.6 Frontier

```python
class DomainFrontier(BaseModel):
    schema_version: str
    identity: RunIdentity
    cycle_ordinal: int
    event_ordinal: int
    relations: RelationHeads
    current_verdict: ArtifactRef | None
    unresolved_signals: tuple[SignalRecord, ...]
    unresolved_escalation: Escalation | None
    stale: tuple[StaleRecord, ...]
    status: RunStatus
    frontier_hash: str
```

The frontier is an immutable committed view. Active roles receive it
read-only. A new frontier is created only by Orchestrator admission.

### 5.7 Role proposal

```python
class RoleProposal(BaseModel):
    proposal_id: str
    idempotency_key: str
    run_id: str
    role: RoleName
    base_frontier_hash: str
    proposed_cycle: int
    role_local_ordinal: int
    artifacts: tuple[VersionedArtifact, ...]
    node_state: NodeState
    events: tuple[ProposedEvent, ...]
```

The proposal is the only output type permitted from an active role.

It must contain no canonical event ordinal and no admitted snapshot. Those are
Orchestrator-owned values.

### 5.8 Verdict

The verdict payload must contain:

- `conformance`: `conforming`, `nonconforming`, or `unknown`;
- exact contract, validation-reference, result, and evidence dependencies;
- evaluated criteria and outcomes;
- repair targets, when nonconforming;
- meaning-change requirement, when applicable; and
- evidence sufficiency.

`unknown` must never normalize to `nonconforming`, `false`, or zero.

### 5.9 Structured failure

```python
class DomainFailure(BaseModel):
    code: FailureCode
    message: str
    run_id: str | None
    frontier_hash: str | None
    component: str
    affected_refs: tuple[ArtifactRef, ...]
    retryable: bool
    permitted_next_action: str | None
    cause_type: str | None
    diagnostic_context: dict[str, JsonValue]
```

Implement every failure code defined by the validation constraints. Do not use
one generic exception for all protocol failures.

## 6. Canonical serialization and hashing

Implement one canonical serializer for every hash-critical Domain value.

Normalization rules:

1. convert Pydantic models to JSON-compatible data;
2. normalize strings to Unicode NFC;
3. sort object keys lexicographically;
4. preserve array order;
5. reject sets and unordered custom collections;
6. reject NaN and infinity;
7. reject binary floating-point values in hash-critical payloads;
8. represent exact decimals as normalized base-10 strings in an explicitly
   typed value;
9. represent timestamps as normalized UTC strings only when they are necessary;
10. exclude non-semantic runtime timestamps from content identities;
11. normalize line endings to LF;
12. encode as UTF-8 with no byte-order mark; and
13. hash the canonical bytes with SHA-256.

The canonical JSON form is the integrity basis. YAML is a portable human-facing
projection of the validated canonical data; YAML emitter formatting must not
change the content identity.

Implement:

```python
canonicalize(value) -> bytes
content_hash(value) -> str
verify_hash(value, expected_hash) -> None
```

### 6.1 Two required hashes

Preserve two different comparisons:

- `frontier_hash`: semantic content of the committed authored, implemented, and
  verified frontier;
- `snapshot_hash`: integrity hash of the complete portable snapshot, including
  run and branch identity.

Independent deterministic runs with different run identities may have
different `snapshot_hash` values while sharing a `frontier_hash`. Crash/resume
of the same run must reproduce both hashes exactly. Golden deterministic tests
that compare full snapshot hashes must use fixed identities.

## 7. Domain admission store

LangGraph checkpoints are not the canonical Domain body. Implement a separate
Domain admission store.

### 7.1 Local reference backend

Use SQLite for the local reference implementation. Keep the Domain database
separate from the LangGraph checkpoint database:

```text
.domain/
  domain.sqlite3
  checkpoints.sqlite3
```

The Domain store must contain append-only representations of:

- runs and branches;
- versioned objects;
- relations;
- admitted events;
- current frontier heads;
- escalations and resolutions;
- snapshots; and
- idempotency records.

Minimum logical tables:

```text
runs
objects
relations
events
frontiers
snapshots
idempotency_keys
```

Required uniqueness:

- `(object_id, version)`;
- `(run_id, event_ordinal)`;
- `(run_id, proposal_id)`;
- `(run_id, idempotency_key)`;
- one terminal snapshot per `run_id`; and
- snapshot content hash.

### 7.2 Atomic admission

Implement:

```python
AdmissionStore.commit(
    base_frontier_hash: str,
    proposals: tuple[RoleProposal, ...],
    decision: OrchestratorDecision,
) -> AdmissionResult
```

One transaction must:

1. lock or compare the current run frontier;
2. verify `base_frontier_hash`;
3. validate every proposal;
4. deterministically order proposal events;
5. append artifacts, relations, and events;
6. update frontier heads;
7. derive and store the new frontier;
8. optionally append the convergence report, snapshot, and `end` event; and
9. commit once.

If any proposal in one parallel super-step is invalid, no Domain frontier
update from that super-step may be partially admitted.

The same idempotency key with the same canonical content returns the original
admission result. The same key with different content fails as
`integrity_failure`.

### 7.3 Snapshot transaction

Successful convergence evaluation and snapshot admission must occur against
the same immutable frontier within one admission decision.

The transaction must atomically:

- confirm the evaluated frontier is still current;
- append the snapshot;
- append `end`;
- set the run status to `converged`; and
- preserve the snapshot for offline export.

A crash after this commit but before the CLI reports success must discover and
return the existing snapshot. It must never create a second snapshot.

## 8. Pure Domain kernel

The following functions must be pure, deterministic, and independently tested:

```python
validate_ownership(frontier, proposal) -> OwnershipReport
validate_dependencies(frontier, proposal) -> DependencyReport
derive_staleness(frontier) -> tuple[StaleRecord, ...]
order_proposals(proposals) -> tuple[RoleProposal, ...]
order_events(proposals) -> tuple[ProposedEvent, ...]
eligible_roles(frontier, policy) -> tuple[RoleName, ...]
evaluate_convergence(frontier) -> ConvergenceReport
construct_snapshot(frontier, report) -> ConvergenceSnapshot
measure(frontier, query) -> MeasurementObservation
```

They must not:

- call an LLM;
- read wall-clock time;
- generate random IDs;
- access LangGraph checkpoint metadata;
- mutate the input;
- write storage;
- perform network I/O; or
- catch and weaken protocol errors.

## 9. Ownership enforcement

Use one static ownership map:

| Role | Exclusive proposed writes |
|---|---|
| Author | contract, validation reference, authored state |
| Implementer | result, evidence, implemented state |
| Verifier | verdict, verified state |
| Orchestrator | schedule, cycle ordinal, staleness, admitted events, run status, convergence report, snapshot |

Ownership must be checked twice:

1. when a role returns its proposal; and
2. inside the admission transaction.

No active role receives an admission-store mutation handle.

## 10. Dependency and staleness kernel

Dependencies are exact `(object_id, version, content_hash)` references.

Required dependency graph:

```text
contract ───────────────▶ result
result ─────────────────▶ evidence
validation_reference ───▶ verdict
result ─────────────────▶ verdict
evidence ───────────────▶ verdict
```

Required invalidation:

| Change | Becomes stale |
|---|---|
| contract | result, evidence, verdict |
| validation reference | verdict |
| result | evidence, verdict |
| evidence | verdict |

The staleness function must return the transitive closure and a reason chain:

```python
class StaleRecord(BaseModel):
    artifact: ArtifactRef
    invalidated_by: ArtifactRef
    path: tuple[ArtifactRef, ...]
    reason: str
```

Do not trust a mutable boolean `stale` flag as authority. A cached flag may be
stored only as a projection of the dependency calculation.

## 11. Scheduling kernel

Implement scheduling as a pure decision over one committed frontier.

### 11.1 Eligibility

Schedule Author when:

- contract is absent;
- validation reference is absent;
- authored state is unsettled;
- a valid `change` targets Author-owned meaning; or
- an escalation resolution explicitly reactivates Author.

Schedule Implementer when:

- a current contract exists; and
- result or evidence is absent, stale, exceptional, or unsettled.

Schedule Verifier only when:

- a current validation reference exists;
- current result and required evidence exist;
- none of those inputs is stale; and
- verdict is absent, stale, or unsettled.

### 11.2 Safe parallelism

The scheduler may return multiple roles only when:

- all read the same committed frontier;
- their writes are disjoint;
- no scheduled role needs another scheduled role's proposed output;
- proposal channels are distinct; and
- deterministic batch admission is possible.

If safety is not proven, schedule sequentially.

The initial deterministic path is:

```text
Orchestrator → Author → Orchestrator
             → Implementer → Orchestrator
             → Verifier → Orchestrator
             → END
```

A safe parallel test must also be implemented, such as an Author
validation-only revision running beside an Implementer update based on an
unchanged current contract.

### 11.3 Bounded execution

Domain `cycle_ordinal`, not LangGraph recursion count, is the canonical loop
budget.

When `cycle_ordinal == max_cycles` and convergence is false, admit a
`non_convergent` terminal status and no snapshot.

Set LangGraph `recursion_limit` above the maximum expected control super-steps,
for example:

```python
recursion_limit = max(100, 2 * max_cycles + 10)
```

The LangGraph recursion limit is a backstop. A Domain loop must normally
terminate through the Domain cycle policy before `GraphRecursionError`.

## 12. Convergence kernel

Implement:

```python
evaluate_convergence(frontier: DomainFrontier) -> ConvergenceReport
```

The report must contain a result for every required invariant rather than one
opaque boolean.

Convergence requires:

1. current valid contract;
2. current valid validation reference;
3. current result implementing the exact contract version;
4. current evidence supporting the exact result version;
5. current verdict evaluating the exact validation-reference, result, and
   evidence versions;
6. conforming verdict;
7. Author settled;
8. Implementer settled;
9. Verifier settled;
10. no stale artifact or node state;
11. no unadmitted proposal;
12. no pending update, change, exception, escalation, or resume resolution;
13. valid identities, hashes, versions, and event continuity; and
14. one internally coherent frontier.

The report is advisory until admitted by the Orchestrator transaction.

Local settlement is not closure. A conforming but stale verdict is not
closure. `velocity == 0` and `acceleration == 0` are not closure.

## 13. Role interfaces

Define:

```python
class RoleFunction(Protocol):
    role: RoleName

    def propose(
        self,
        frontier: DomainFrontier,
        context: RoleContext,
    ) -> RoleProposal: ...
```

The role receives:

- one immutable frontier;
- its bounded responsibility;
- its role-specific process input;
- an idempotency facility for external operations; and
- no direct canonical-write capability.

The role must:

- reference the exact frontier it read;
- write only owned artifacts;
- use monotonic versions;
- produce a locally complete atomic proposal;
- emit legal signals;
- be safe to rerun against the same frontier; and
- return malformed or impossible work as a structured failure or escalation,
  never an invented artifact.

### 13.1 Idempotency key

Compute the operation identity from:

```text
run_id
+ role
+ base_frontier_hash
+ operation_name
+ normalized operation input
```

Hash that value to create the external-effect idempotency key.

### 13.2 Deterministic fixture roles

Ship one fixture process:

1. Author creates contract v1 with a fixed target and validation reference v1.
2. Implementer deterministically derives result v1 and evidence v1 from the
   contract.
3. Verifier deterministically compares the result and evidence with the
   validation reference.
4. Verifier emits a conforming verdict v1.
5. All roles settle.
6. Orchestrator admits the expected snapshot.

Use fixed identities in the golden fixture so the expected snapshot hash can
be committed to the repository.

Also implement deterministic fixture variants for:

- one repair loop;
- one contract-change loop;
- one validation-only change;
- one escalation and resume;
- one oscillation ending as `non_convergent`; and
- one safe parallel super-step.

## 14. Orchestrator implementation

The Orchestrator has two layers.

### 14.1 Pure reducer

```python
reduce_frontier(
    frontier: DomainFrontier,
    proposals: tuple[RoleProposal, ...],
    resolution: ResolutionProposal | None,
    policy: RunPolicy,
) -> OrchestratorDecision
```

It must:

1. validate current frontier integrity;
2. validate proposal ownership;
3. validate proposal base-frontier identities;
4. validate versions and dependencies;
5. deterministically order proposals and events;
6. derive the candidate next frontier;
7. derive transitive staleness;
8. apply legal signal effects;
9. detect escalation, budget exhaustion, or failure;
10. evaluate convergence;
11. construct a snapshot when converged; and
12. otherwise select the next eligible role set.

### 14.2 Admission wrapper

The LangGraph Orchestrator node calls the pure reducer and then commits the
decision through `AdmissionStore`.

The wrapper may perform storage I/O. It must not change the reducer's decision.

The return value must contain:

- the newly committed frontier;
- cleared proposal slots;
- the admitted decision;
- scheduled roles or suspension;
- terminal status;
- snapshot reference, if admitted; and
- structured failure, if any.

## 15. LangGraph adapter state

Use `TypedDict` for the LangGraph adapter state and validated serialized Domain
models for its values.

```python
class DomainGraphState(TypedDict):
    identity: dict
    frontier: dict

    author_proposal: dict | None
    implementer_proposal: dict | None
    verifier_proposal: dict | None
    resolution_proposal: dict | None

    scheduled_roles: tuple[str, ...]
    orchestrator_decision: dict | None
    interrupt_payload: dict | None
    terminal_status: str | None
    snapshot_ref: dict | None
    failure: dict | None
```

Do not maintain one concurrently appended canonical event list in LangGraph
state. Each active role writes only its own proposal slot. Orchestrator merges
and clears those slots.

No reducer is required for the three role proposal slots because their writers
are disjoint. Any channel with more than one possible writer must define and
test a deterministic reducer or be redesigned.

## 16. LangGraph runtime context

Use a `context_schema` for non-state dependencies:

```python
@dataclass(frozen=True)
class DomainRuntimeContext:
    roles: RoleRegistry
    admission_store: AdmissionStore
    run_policy: RunPolicy
```

The context is not canonical Domain state. Connections, adapters, and role
implementations belong here. Any policy value that affects semantic output,
including maximum Domain cycles, must also be versioned or recorded in the
run's canonical configuration.

Resume must recreate a compatible runtime context. It must not silently swap
role behavior, schema version, or policy for a suspended run.

## 17. StateGraph topology

Build this control graph:

```text
START
  ↓
Orchestrator
  ├── Author ───────┐
  ├── Implementer ──┼──▶ Orchestrator
  ├── Verifier ─────┘
  ├── Suspend ─────────▶ Orchestrator
  └── END
```

The graph builder must:

```python
builder = StateGraph(
    DomainGraphState,
    context_schema=DomainRuntimeContext,
)

builder.add_node("orchestrator", orchestrator_node)
builder.add_node("author", author_node)
builder.add_node("implementer", implementer_node)
builder.add_node("verifier", verifier_node)
builder.add_node("suspend", suspend_node)

builder.add_edge(START, "orchestrator")
builder.add_conditional_edges("orchestrator", route_from_orchestrator)
builder.add_edge("author", "orchestrator")
builder.add_edge("implementer", "orchestrator")
builder.add_edge("verifier", "orchestrator")
builder.add_edge("suspend", "orchestrator")
```

`route_from_orchestrator` may return:

- one role node;
- a list of safely parallel role nodes;
- `suspend`; or
- `END`.

Do not add static outgoing edges from Orchestrator in addition to its
conditional routing. LangGraph executes all applicable routes when static and
dynamic mechanisms are mixed.

The adapter tests must prove that a parallel fan-out joins at one Orchestrator
evaluation after all role proposals from that super-step are available.

## 18. LangGraph node behavior

### 18.1 Active role nodes

Each active node:

1. parses and validates `state["frontier"]`;
2. calls only its registered role function;
3. validates the returned proposal;
4. validates immediate ownership;
5. writes its role-specific proposal slot; and
6. returns to Orchestrator through the static edge.

It does not:

- update the committed frontier;
- append an admitted event;
- update the run status;
- route another active role;
- admit a snapshot; or
- emit `end`.

### 18.2 Orchestrator node

The Orchestrator node:

1. parses the committed frontier;
2. gathers all non-null role proposal slots;
3. gathers a valid resume resolution, if present;
4. calls the pure reducer;
5. atomically commits the decision;
6. returns the committed frontier and routing decision; and
7. clears consumed proposal slots.

### 18.3 Suspend node

The suspend node contains no side effect before `interrupt()`.

```python
def suspend_node(state: DomainGraphState) -> dict:
    resolution = interrupt(state["interrupt_payload"])
    validated = ResolutionProposal.model_validate(resolution)
    return {"resolution_proposal": validated.model_dump(mode="json")}
```

On resume, LangGraph restarts the node from its beginning. Therefore:

- interrupt ordering must remain stable;
- the payload must be JSON-serializable;
- no broad `try/except` may wrap `interrupt()`; and
- all code before the interrupt must be repeat-safe.

The CLI resumes with the same `thread_id` using `Command(resume=...)`.

## 19. Signals

Signals are admitted events, not StateGraph edges.

| Signal | Origin | Implementation effect |
|---|---|---|
| `start` | runtime/Orchestrator | initialize run and first frontier |
| `next` | active role | record local settlement; return to sink |
| `change` | active role | mark authored target for revision; schedule Author |
| `exception` | active role, ordinarily Verifier | mark repair target; schedule Implementer |
| `escalation` | any active role | commit suspension and route to interrupt |
| `end` | Orchestrator only | atomically admit snapshot and close run |

An active role that attempts `end` fails as `invalid_signal`.

## 20. Persistence and durability

### 20.1 Checkpointers

Use:

- `InMemorySaver` for isolated unit and most integration tests;
- `SqliteSaver` or `AsyncSqliteSaver` for local CLI and recovery tests; and
- a PostgreSQL checkpointer adapter only as a production extension.

Compile the graph with a checkpointer. Use one unique `thread_id` per Domain
run:

```python
config = {
    "configurable": {"thread_id": f"domain:{run_id}"},
    "recursion_limit": recursion_limit,
}
```

### 20.2 Durability

Use LangGraph `durability="sync"` for:

- local reference runs;
- crash-equivalence tests;
- escalation suspension;
- snapshot-admission tests; and
- any run claiming exact recovery.

Weaker durability may be an explicit production optimization only when its
loss window is documented and it does not weaken Domain admission-store
atomicity.

### 20.3 Recovery reconciliation

On startup or resume:

1. load the LangGraph checkpoint by `thread_id`;
2. load the Domain run by `run_id`;
3. compare checkpoint frontier hash with admitted Domain frontier hash;
4. if equal, continue;
5. if Domain is ahead because admission committed before checkpointing, project
   the admitted Domain frontier back into execution state without readmitting
   it;
6. if the checkpoint is ahead of Domain canonical state, treat its proposals
   as unadmitted and revalidate them; and
7. fail as `integrity_failure` when histories cannot be reconciled.

The Domain admission store is authoritative for admitted work.

## 21. Replay and fork

LangGraph checkpoint replay is an execution operation, not a mutation of
admitted Domain history.

### Replay

- preserve `run_id`, branch identity, event IDs, and prior ordinals;
- re-execute only unadmitted work;
- return the already admitted result for duplicate idempotency keys; and
- never create a second snapshot for a converged run.

### Fork

- preserve parent history by reference;
- allocate a new `run_id` or `branch_id`;
- record parent run, checkpoint, frontier, and snapshot references;
- begin new event ordinals in the child according to the branch schema; and
- never overwrite the parent frontier.

Direct `update_state()` calls must not be exposed as a way to mutate canonical
Domain history. A user-visible edit creates a validated resolution, new
artifact version, or fork.

## 22. Snapshot structure

The portable snapshot must contain:

```yaml
schema_version: domain.snapshot/v1
identity:
  program_id: ...
  process_id: ...
  run_id: ...
  branch_id: ...
frontier:
  cycle_ordinal: ...
  event_ordinal: ...
  frontier_hash: ...
objects:
  - ...
relations:
  - ...
events:
  - ...
convergence_report:
  ...
snapshot_hash: ...
```

It must include or content-address:

- contract;
- validation reference;
- result;
- evidence;
- verdict;
- all six maintained relation heads;
- admitted event history through `end`;
- convergence report;
- run policy and schema version; and
- integrity hashes.

`domain verify` must load this file and verify it without:

- LangGraph;
- either SQLite database;
- model credentials;
- network access; or
- the original process.

## 23. CLI

Implement:

```text
domain run PROCESS_FILE
domain resume RUN_ID --resolution RESOLUTION_FILE
domain inspect RUN_ID
domain history RUN_ID
domain verify SNAPSHOT_FILE
domain export RUN_ID --output domain.yaml
```

### 23.1 `domain run`

1. parse and validate process input;
2. create run identity and canonical run policy;
3. initialize the Domain store;
4. initialize the LangGraph thread;
5. stream execution with synchronous durability;
6. report role settlement separately from process closure; and
7. export only an admitted snapshot.

### 23.2 `domain resume`

1. load suspended run and checkpoint;
2. validate the resolution against the interrupt's declared schema;
3. confirm run and frontier identity;
4. resume with the same thread ID;
5. admit the resolution through Orchestrator; and
6. continue or remain suspended.

### 23.3 Exit codes

Use stable documented exit codes:

| Domain status | Exit code |
|---|---:|
| `converged` | 0 |
| `suspended` | 10 |
| `non_convergent` | 20 |
| `failed` | 30 |
| invalid CLI usage | 64 |

Do not export a snapshot for exit codes 10, 20, 30, or 64.

## 24. Measurement extension

Implement measurement only after structural convergence and recovery pass.

```python
class MeasurementQuery(BaseModel):
    query_id: str
    version: int
    coordinate_schema: CoordinateSchema
    reference_state: ArtifactRef | None

class MeasurementObservation(BaseModel):
    query: MeasurementQuery
    frontier_hash: str
    cycle_ordinal: int
    value: ExactScalar | ExactVector | Unknown
```

Canonical finite differences:

```text
x_n = q(S_n)
v_n = x_n - x_(n-1)
a_n = v_n - v_(n-1)
```

Rules:

- one observation cannot produce velocity;
- two observations cannot produce acceleration;
- unknown remains unknown;
- query, dimension, unit, and reference state must match;
- a query or reference change begins a new segment or explicit rebase;
- forecasts are diagnostic projections; and
- measurement never overrides structural closure.

## 25. Model-backed role adapters

Model-backed roles are optional and must use the same `RoleFunction` interface.

Each model adapter must:

- use the provider-neutral execution boundary defined by the surrounding
  Domain architecture;
- request one structured `RoleProposal`;
- preserve the raw model artifact outside hash-critical normalized state;
- validate the response before returning it;
- apply bounded retry;
- convert timeout or malformed output into structured failure;
- use the same ownership and admission path as deterministic roles; and
- never decide convergence.

No provider identity belongs in the Domain protocol schema.

## 26. Failure handling

Map failures at the boundary where they occur:

| Boundary | Examples | Domain result |
|---|---|---|
| Intake | invalid YAML, missing identity | `invalid_input` |
| Role proposal | forbidden write, malformed output | `ownership_violation` or `invalid_input` |
| Admission | version reuse, stale base frontier | `version_conflict` or `stale_dependency` |
| Scheduling | no valid next role | `scheduling_deadlock` |
| Role execution | unrecoverable adapter error | `execution_failure` |
| Checkpointing | durable write failure | `persistence_failure` |
| Resume | wrong run/frontier/schema | `incompatible_resume` |
| Convergence | cycle budget exhausted | `non_convergent` |
| Verification | hash or history mismatch | `integrity_failure` |

Catch `GraphRecursionError` outside graph execution. Map it to:

- `non_convergent` only when the Domain loop legitimately exhausted its
  configured budget; or
- `execution_failure` when the adapter exceeded recursion unexpectedly.

No failure path may construct or export a snapshot.

## 27. Test implementation order

The implementation agent must follow red-green-refactor behavior and make each
validation gate executable before proceeding.

### Phase 0 — Scaffold

Deliver:

- package install;
- locked dependencies;
- CLI help;
- offline test command.

Exit gate: clean install and empty suite execution succeed.

### Phase 1 — Protocol

Implement:

- enums and aliases;
- identities;
- artifact references and versions;
- relation heads;
- node states;
- frontier;
- proposals;
- failures;
- canonical serialization.

Exit gate: Validation Gate A passes.

### Phase 2 — Admission store

Implement:

- SQLite schema;
- append-only writes;
- optimistic frontier comparison;
- event ordering;
- idempotency;
- atomic batch admission;
- snapshot uniqueness.

Exit gate: version, atomicity, idempotency, and tamper tests pass.

### Phase 3 — Kernel

Implement:

- ownership;
- dependencies;
- transitive staleness;
- signal legality;
- scheduling;
- convergence;
- snapshot construction.

Exit gate: Validation Gate B passes, including property and mutation tests.

### Phase 4 — Deterministic roles

Implement all golden fixture roles and expected traces.

Exit gate: the pure kernel produces the expected frontiers and snapshot without
LangGraph.

### Phase 5 — StateGraph adapter

Implement:

- adapter state;
- runtime context;
- five nodes;
- conditional routing;
- safe fan-out/fan-in;
- in-memory checkpointer.

Exit gate: Validation Gate C passes.

### Phase 6 — Durable recovery

Implement:

- SQLite checkpointer;
- synchronous durability;
- interrupt/resume;
- checkpoint/Domain reconciliation;
- crash fault injection;
- replay and fork.

Exit gate: Validation Gate D passes.

### Phase 7 — Portable output and CLI

Implement:

- YAML export;
- offline verification;
- all CLI commands;
- terminal statuses and exit codes.

Exit gate: Validation Gate E passes.

### Phase 8 — Measurement

Implement versioned measurement queries and finite differences.

Exit gate: all numerical and unknown-value tests pass without changing
structural convergence.

### Phase 9 — Optional model adapters

Implement only after Phases 0 through 8 pass.

Exit gate: optional Validation Gate F passes.

## 28. Required golden execution

The first end-to-end acceptance trace is:

```text
frontier 0
  no contract
  no validation reference
  no result
  no evidence
  no verdict

Orchestrator schedules Author

frontier 1
  contract v1
  validation reference v1
  Author settled

Orchestrator schedules Implementer

frontier 2
  result v1 → contract v1
  evidence v1 → result v1
  Implementer settled

Orchestrator schedules Verifier

frontier 3
  verdict v1 → validation v1/result v1/evidence v1
  verdict conforming
  Verifier settled

Orchestrator evaluates all closure invariants
Orchestrator admits one snapshot
Orchestrator emits end
LangGraph routes to END
offline snapshot verification passes
```

The test must assert:

- every committed frontier hash;
- every artifact version and dependency;
- every scheduled role set;
- every admitted event and ordinal;
- all six maintained relation heads;
- the convergence report;
- exactly one `end`;
- exactly one snapshot; and
- the expected snapshot hash.

## 29. Edge-case implementation requirements

The validation document's 50 edge cases are mandatory. The implementation must
also make these engineering responses explicit:

| Situation | Required implementation response |
|---|---|
| Same proposal retried after checkpoint recovery | Return original admission result |
| Same version, different content | Reject before frontier mutation |
| One parallel role fails | Admit no Domain frontier from that super-step |
| Domain commit succeeds, checkpoint write fails | Recover from Domain frontier; do not readmit |
| Checkpoint exists, Domain commit does not | Treat writes as proposals and revalidate |
| Crash after snapshot commit | Return existing snapshot |
| Conforming stale verdict | Reactivate Verifier; no closure |
| Stable nonconforming frontier | Repair, change, escalate, or exhaust budget |
| No eligible role and no terminal state | `scheduling_deadlock` |
| Invalid resume | Remain suspended with unchanged frontier |
| Converged run resumed | Reject; require new run or fork |
| Unknown measurement | Preserve unknown and continue structural evaluation |

## 30. Continuous integration

CI must run without network or model credentials:

```text
format
lint
typecheck
unit
property
state-machine
integration
recovery
mutation
golden
offline-snapshot-verification
```

Required outputs:

- test report;
- validation gate report;
- coverage report;
- mutation report;
- golden snapshot hashes;
- dependency lockfile hash; and
- implementation commit hash.

A skipped required test fails its gate.

## 31. Definition of done

The reference implementation is done only when:

- the mandatory LangGraph documentation skill directive has been followed by
  the implementation agent;
- a clean environment installs the package from the lockfile;
- the deterministic runtime needs no network or model credentials;
- exactly three substantive active role nodes feed one Orchestrator sink;
- exactly six maintained Domain relations exist in typed state;
- active nodes can only propose owned writes;
- Orchestrator alone admits events, frontiers, snapshots, and `end`;
- staleness is derived transitively from exact dependencies;
- no stale, unresolved, nonconforming, or internally inconsistent state closes;
- parallel execution admits one deterministic atomic frontier;
- cycle exhaustion returns `non_convergent`;
- escalation suspends and resumes against the same coherent frontier;
- crash/resume is equivalent to uninterrupted execution for deterministic runs;
- checkpoints can be deleted after export without invalidating the snapshot;
- an exported snapshot verifies offline;
- the complete validation Gates A through E pass; and
- replacing deterministic role functions with optional model adapters does not
  change the Domain protocol.

## Implementation doctrine

> **Domain defines the work-state graph. LangGraph executes the control graph.**

> **The active roles propose. The Orchestrator validates, orders, and admits.**

> **A checkpoint preserves execution. A snapshot proves convergence.**

> **Author establishes what should become true. Implementer establishes what
> became true. Verifier establishes their relationship. The Orchestrator admits
> the state only when all three are settled at one coherent version frontier.**

## Current LangGraph references

- [Graph API and super-step semantics](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Checkpointers and durability modes](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- [Interrupt and resume behavior](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [Time travel, replay, and fork](https://docs.langchain.com/oss/python/langgraph/use-time-travel)
- [Testing LangGraph applications](https://docs.langchain.com/oss/python/langgraph/test)
