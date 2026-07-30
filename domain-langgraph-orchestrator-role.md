---
title: Domain LangGraph Orchestrator Role
date: 2026-07-29
status: ready_for_implementation
document_role: runtime_role_definition
implementation_target: Python LangGraph StateGraph
canonical_protocol_source: domain-example.yaml
companion_deliverables: domain-langgraph-implementation-deliverables.md
companion_validation: domain-langgraph-validation-constraints.md
companion_implementation: domain-langgraph-reference-implementation-spec.md
scope: deterministic convergence sink for one Domain process run
---

# Domain LangGraph Orchestrator Role

## Role statement

The Orchestrator governs convergence.

It is the sink for the current states of the Author, Implementer, and Verifier.
It receives their proposed updates, validates and admits legitimate state,
derives what has become stale, determines what may execute next, and closes the
run only when all three responsibilities are settled at one coherent version
frontier.

The Orchestrator is not a fourth substantive worker.

It does not author meaning, implement the result, produce evidence, or verify
conformance. It coordinates those responsibilities without absorbing them.

```text
Author ─────── authored_state ───────┐
Implementer ─ implemented_state ─────┼──▶ Orchestrator
Verifier ───── verified_state ───────┘
                                          │
                          ┌───────────────┼───────────────┐
                          ▼               ▼               ▼
                       schedule        suspend         snapshot
```

In the Domain work-state graph, the Orchestrator is a sink. In the LangGraph
control graph, it may route execution back to an active node. That outgoing
control flow is scheduling, not substantive Domain work.

## 1. Implementation directive

Implement the Orchestrator as deterministic code, not as an LLM-backed agent.

The implementation must be divided into:

1. a pure reducer that decides the legitimate next Domain state; and
2. an admission wrapper that atomically persists that decision.

The Orchestrator may use LangGraph to receive state and select control-flow
destinations. LangGraph must not determine Domain ownership, staleness,
convergence, snapshot validity, or successful termination.

## 2. Position in the protocol

Domain contains:

- three active responsibilities: Author, Implementer, and Verifier;
- six maintained relations;
- one Orchestrator sink; and
- one recoverable snapshot admitted only at convergence.

The Orchestrator reads the three sink relations:

| Source | Relation | State received |
|---|---|---|
| Author | `authored_state` | Contract readiness, authority state, and local settlement |
| Implementer | `implemented_state` | Result readiness, dependency state, and local settlement |
| Verifier | `verified_state` | Verdict, evidence status, conformance, and local settlement |

It also evaluates the three substantive relations:

| Writer | Relation | Reader |
|---|---|---|
| Author | `contract` | Implementer |
| Author | `validation_reference` | Verifier |
| Implementer | `result_and_evidence` | Verifier |

The relations are typed Domain state. They are not LangGraph routing edges.

## 3. Purpose

The Orchestrator has one purpose:

> Reduce independently maintained authored, implemented, and verified state
> into a single legitimate process decision.

At each committed frontier, that decision is exactly one of:

1. admit proposed state and schedule the next eligible role set;
2. suspend for a required escalation or external resolution;
3. terminate as non-convergent when the execution budget is exhausted;
4. fail because the protocol or runtime cannot continue safely; or
5. atomically admit a converged snapshot and emit `end`.

It must never invent a sixth outcome such as “mostly converged,” “best effort
snapshot,” or “successful LangGraph completion.”

## 4. Authority

The Orchestrator alone may:

- admit active-role proposals into canonical Domain state;
- deterministically order and admit events;
- increment Domain cycle and event ordinals;
- derive canonical staleness;
- select the next eligible active role or role set;
- admit escalation and resolution events;
- set the run status;
- construct and admit a convergence report;
- construct and admit the terminal snapshot;
- emit `end`; and
- route a successfully converged run to LangGraph `END`.

This authority is procedural, not substantive. It exists to protect the
coherence of the graph.

## 5. Prohibitions

The Orchestrator must not:

- create or revise a contract;
- create or revise a validation reference;
- implement or repair a result;
- create, embellish, or reinterpret evidence;
- issue, alter, or override a verdict;
- convert `unknown` to false, zero, nonconforming, or conforming;
- convert a nonconforming verdict into a conforming verdict;
- mark a stale artifact current without a valid dependency update;
- infer local settlement when a role has not declared and supported it;
- allow one active role to write another role's state;
- mutate an admitted artifact, event, verdict, or snapshot in place;
- use wall-clock timing, model confidence, or checkpoint position as proof of convergence;
- treat LangGraph `END` or a checkpoint as a Domain snapshot;
- bypass the admission transaction;
- silently repair malformed proposals;
- continue after an unresolved integrity failure; or
- resume a converged run in place.

When a required value is missing, the Orchestrator schedules its owner,
suspends, or fails. It does not synthesize the value.

## 6. Inputs

The pure Orchestrator reducer receives:

```python
reduce_frontier(
    frontier: DomainFrontier,
    proposals: tuple[RoleProposal, ...],
    resolution: ResolutionProposal | None,
    policy: RunPolicy,
) -> OrchestratorDecision
```

### 6.1 Committed frontier

`frontier` is the immutable canonical state admitted at the previous
Orchestrator decision. It contains:

- run, process, program, and branch identity;
- cycle and event ordinals;
- all six maintained relation heads;
- current artifact references and hashes;
- current verdict;
- active-node settlement states;
- unresolved signals and escalations;
- derived staleness;
- run status; and
- frontier hash.

### 6.2 Role proposals

Each active role may return one proposal scoped to the exact frontier it read.
A proposal contains:

- proposal identity and idempotency key;
- originating role;
- base frontier hash;
- proposed cycle and role-local ordinal;
- only artifacts owned by that role;
- its updated local node state; and
- proposed signals or events.

Proposals are not canonical state until the Orchestrator admits them.

### 6.3 Resolution

A resolution may be supplied only for a suspended run and must name:

- the run;
- the suspended frontier;
- the escalation being resolved;
- the permissible resolution schema;
- the authority supplying the resolution; and
- the role that may be reactivated.

### 6.4 Run policy

The policy contains every semantic execution limit, including:

- maximum Domain cycles;
- retry limits;
- size limits;
- safe-parallelism policy;
- schema version; and
- any measurement policy.

Policy affecting semantic output must be recorded in canonical run
configuration. It cannot exist only in LangGraph runtime context.

## 7. Outputs

The Orchestrator returns one `OrchestratorDecision` containing:

```python
class OrchestratorDecision(BaseModel):
    base_frontier_hash: str
    candidate_frontier: DomainFrontier
    admitted_proposal_ids: tuple[str, ...]
    ordered_events: tuple[AdmittedEvent, ...]
    staleness: tuple[StaleRecord, ...]
    convergence: ConvergenceReport
    scheduled_roles: tuple[RoleName, ...]
    status: RunStatus
    interrupt_payload: InterruptPayload | None
    snapshot: ConvergenceSnapshot | None
    failure: DomainFailure | None
```

The admission wrapper returns:

- the newly committed frontier;
- consumed proposal slots cleared;
- the admitted decision;
- the next scheduled role set, suspension, or terminal state;
- the snapshot reference, only when admitted; and
- a structured failure, when present.

## 8. Decision procedure

The Orchestrator must execute this order without reordering or skipping steps:

1. validate the current frontier;
2. reject activity against a terminal or incompatible run;
3. validate every proposal's schema and base frontier;
4. validate role ownership and legal signal origin;
5. validate versions, identities, hashes, and dependencies;
6. validate a supplied escalation resolution;
7. deterministically order proposals and proposed events;
8. derive one candidate next frontier;
9. derive transitive staleness and reason chains;
10. apply legal signal effects;
11. detect escalation, fatal failure, or execution-budget exhaustion;
12. evaluate every convergence invariant;
13. construct a snapshot only if every invariant passes;
14. otherwise compute the next eligible role set;
15. reject a nonterminal state with no eligible action as `scheduling_deadlock`;
16. return one complete decision for atomic admission.

Validation precedes scheduling. Scheduling precedes no admission. Snapshot
construction follows successful convergence evaluation against the exact
candidate frontier.

## 9. Proposal admission

Active roles propose; the Orchestrator admits.

For every proposal, the Orchestrator must prove:

- the proposal targets the current run and branch;
- `base_frontier_hash` equals the committed frontier hash;
- the originating role was eligible to run;
- the proposal writes only role-owned fields;
- versions are monotonic;
- dependencies exist and are exact;
- hashes match canonical content;
- the node state names the frontier and versions it read;
- the signal is legal for the originating role;
- the idempotency identity has not been reused with different content; and
- the proposal can participate in one atomic next frontier.

If one proposal in a parallel super-step is invalid, no proposal from that
super-step may be partially admitted.

The Orchestrator orders valid concurrent proposals by an explicit stable key:

```text
cycle ordinal
→ canonical role order
→ role-local proposal ordinal
→ proposal content hash
```

Task completion timing must never affect canonical event order.

## 10. Staleness

Staleness is derived from exact dependency references. It is never accepted as
truth merely because a mutable flag says `stale` or `current`.

Required invalidation:

| Admitted change | State invalidated |
|---|---|
| Contract | Result, evidence, and verdict |
| Validation reference | Verdict |
| Result | Evidence and verdict |
| Evidence | Verdict |

The Orchestrator must derive the transitive closure and preserve a
machine-readable reason chain for every stale artifact.

A stale artifact may remain historically addressable. It cannot satisfy
eligibility or convergence as though it were current.

## 11. Signal handling

Signals are admitted runtime events, not graph edges.

| Signal | Valid origin | Orchestrator response |
|---|---|---|
| `start` | Runtime or Orchestrator | Initialize exactly one run and first frontier |
| `next` | Active role | Admit local settlement and reevaluate the graph |
| `change` | Active role | Identify Author-owned revision target and schedule Author |
| `exception` | Active role, ordinarily Verifier | Identify repair target and schedule Implementer |
| `escalation` | Any active role | Admit suspension and produce an interrupt payload |
| `end` | Orchestrator only | Atomically admit snapshot and successful closure |

An active role attempting `end` produces `invalid_signal`.

The Orchestrator emits `end` only inside the same transaction that admits the
snapshot and marks the run `converged`.

## 12. Scheduling

Scheduling is a pure function of one committed frontier and admitted signals.

### 12.1 Author

Schedule Author when:

- the contract is absent or invalid;
- the validation reference is absent or invalid;
- authored state is unsettled;
- a valid `change` targets Author-owned meaning; or
- an escalation resolution explicitly reactivates Author.

### 12.2 Implementer

Schedule Implementer when:

- a current contract exists; and
- the result or required evidence is absent, stale, exceptional, or unsettled.

Do not schedule Implementer against an absent, invalid, or stale contract.

### 12.3 Verifier

Schedule Verifier only when:

- a current validation reference exists;
- a current result exists;
- required evidence for that exact result exists;
- none of those inputs is stale; and
- the verdict is absent, stale, or unsettled.

### 12.4 Safe parallelism

Schedule multiple roles in the same LangGraph super-step only when:

1. they read the same committed frontier;
2. their write sets are disjoint;
3. neither requires another scheduled role's proposed output;
4. proposal channels are distinct;
5. shared channels have deterministic reducers where required; and
6. one deterministic atomic admission is possible.

If independence is not proven, schedule sequentially.

The minimum deterministic path is:

```text
Orchestrator → Author → Orchestrator
             → Implementer → Orchestrator
             → Verifier → Orchestrator
             → Snapshot + end
```

## 13. Convergence

The Orchestrator must call one pure function:

```python
evaluate_convergence(frontier) -> ConvergenceReport
```

The report must evaluate each invariant separately. Convergence requires:

1. a current valid contract;
2. a current valid validation reference;
3. a result implementing the exact current contract version;
4. evidence supporting the exact current result version;
5. a verdict evaluating the exact validation-reference, result, and evidence versions;
6. a conforming verdict;
7. Author locally settled;
8. Implementer locally settled;
9. Verifier locally settled;
10. no stale artifact or node state;
11. no unadmitted proposal;
12. no pending update, change, exception, escalation, or resolution;
13. valid identities, hashes, versions, and event continuity; and
14. one internally coherent frontier.

All conditions are necessary.

The following are insufficient:

- all three roles reporting completion against different frontiers;
- a conforming verdict over old dependencies;
- zero measured velocity;
- zero measured acceleration;
- no recent updates;
- LangGraph reaching a terminal route;
- exhausting all scheduled nodes; or
- a checkpoint that appears complete.

## 14. Snapshot admission

When and only when every convergence invariant passes, the Orchestrator may
construct the recoverable snapshot.

The convergence check and snapshot admission must target the same immutable
frontier. One transaction must:

1. confirm the evaluated frontier is still current;
2. append the convergence report;
3. append the snapshot;
4. append exactly one `end` event;
5. mark the run `converged`; and
6. commit once.

The snapshot must include or content-address:

- run, process, program, and branch identity;
- contract;
- validation reference;
- result;
- evidence;
- verdict;
- all six maintained relation heads;
- admitted event history through `end`;
- run policy and schema version;
- convergence report; and
- canonical integrity hashes.

The snapshot is Domain output. The LangGraph checkpoint is execution state.

## 15. Suspension

When an active role cannot legitimately continue within its authority,
information, evidence, access, or capability boundary, the Orchestrator must:

1. validate the escalation;
2. admit the escalation event;
3. preserve the coherent current frontier;
4. set run status to `suspended`;
5. construct a JSON-serializable interrupt payload;
6. declare the permissible resolution schema;
7. identify the role eligible after resolution; and
8. route to the LangGraph interrupt node.

Invalid resolution data must leave the frontier and suspension unchanged.

The Orchestrator must not turn an escalation into a guess.

## 16. Non-convergence and failure

The Orchestrator must distinguish a valid process that does not converge from
an invalid or broken process.

### 16.1 Non-convergent

Return `non_convergent` with no snapshot when:

- the maximum Domain cycle count is reached;
- the frontier oscillates until the configured budget is exhausted; or
- the process remains valid but cannot reach a conforming fixed point under
  the current bounded policy.

### 16.2 Failed

Return `failed` with no snapshot for conditions including:

- invalid input;
- ownership violation;
- version conflict;
- integrity failure;
- illegal signal;
- concurrent update conflict;
- scheduling deadlock;
- unrecoverable execution failure;
- persistence failure; or
- serialization failure.

### 16.3 Suspended

Return `suspended` with no snapshot when:

- a valid escalation awaits external resolution; or
- a resume attempt is incompatible but policy preserves the suspended run.

No failure, suspension, or non-convergence path may construct, export, or
imply the existence of a snapshot.

## 17. Bounded execution

`cycle_ordinal` is the canonical Domain loop budget. LangGraph recursion count
is only a runtime backstop.

When `cycle_ordinal == max_cycles` and convergence is false, the Orchestrator
must admit terminal status `non_convergent` and no snapshot.

The Orchestrator must not schedule speculative work beyond the configured
budget, even when one additional cycle might converge.

## 18. Persistence and crash behavior

The admission store is authoritative for admitted Domain state.

The Orchestrator admission wrapper must commit one frontier decision
atomically. It must support these recovery rules:

| Crash window | Required recovery |
|---|---|
| Before Domain admission commit | Reevaluate proposals; no partial frontier exists |
| After Domain admission but before LangGraph checkpoint | Reproject the admitted Domain frontier into execution state; do not readmit |
| After convergence check but before snapshot transaction | Reevaluate or atomically complete; never manufacture closure |
| After snapshot commit but before caller response | Return the existing snapshot; never create a second snapshot |

On startup or resume, compare the checkpoint frontier hash with the admitted
Domain frontier hash. Irreconcilable histories fail as `integrity_failure`.

## 19. LangGraph node contract

The LangGraph Orchestrator node must:

1. parse and validate the committed frontier;
2. gather all non-null role-specific proposal slots;
3. gather a valid resolution proposal, when present;
4. call the pure reducer;
5. commit the decision through the admission store;
6. return the newly committed frontier and routing decision;
7. clear every consumed proposal slot; and
8. expose structured suspension, terminal status, snapshot reference, or failure.

It must not change the reducer's decision after admission begins.

```python
def orchestrator_node(
    state: DomainGraphState,
    runtime: Runtime[DomainRuntimeContext],
) -> dict:
    frontier = DomainFrontier.model_validate(state["frontier"])
    proposals = collect_role_proposals(state)
    resolution = parse_resolution(state.get("resolution_proposal"))

    decision = reduce_frontier(
        frontier=frontier,
        proposals=proposals,
        resolution=resolution,
        policy=runtime.context.run_policy,
    )

    admitted = runtime.context.admission_store.commit(
        base_frontier_hash=frontier.frontier_hash,
        proposals=proposals,
        decision=decision,
    )

    return project_admission_to_graph_state(admitted)
```

The node must not contain hidden Domain logic that is absent from the pure
reducer.

## 20. Routing contract

`route_from_orchestrator` may return only:

- `"author"`;
- `"implementer"`;
- `"verifier"`;
- a safely parallel list of those active nodes;
- `"suspend"`; or
- `END`.

Routing requirements:

- active nodes always return to Orchestrator;
- active nodes never dispatch one another;
- `END` is legal only for an admitted `converged` decision with a snapshot reference;
- failed and non-convergent runs terminate without a snapshot;
- suspended runs route to the interrupt path;
- no static outgoing edge may be combined with Orchestrator conditional routing.

## 21. Determinism

Given the same:

- committed frontier;
- valid proposals;
- valid resolution;
- canonical run policy; and
- fixed run identity,

the Orchestrator must produce the same:

- proposal order;
- event order and ordinals;
- staleness report;
- convergence report;
- scheduled role set;
- terminal status;
- frontier hash; and
- snapshot hash, when converged.

The pure reducer must not:

- call an LLM;
- read wall-clock time;
- access network state;
- generate random IDs;
- inspect LangGraph checkpoint metadata;
- mutate its input; or
- perform storage I/O.

## 22. Measurement boundary

The Orchestrator may record measurements over committed frontiers:

```text
x_n = q(S_n)
v_n = x_n - x_(n-1)
a_n = v_n - v_(n-1)
```

Measurements may describe the run as progressing, decelerating, stalled,
oscillating, or insufficiently measured.

They do not decide closure.

Unknown measurements remain unknown. A changed query, unit, dimension, or
reference state starts a new segment or requires an explicit rebase.

Structural convergence always governs snapshot admission.

## 23. Required tests

At minimum, test that the Orchestrator:

- schedules Author from an empty frontier;
- blocks Implementer when no current contract exists;
- blocks Verifier until current validation, result, and evidence exist;
- derives transitive staleness after contract, result, evidence, and validation changes;
- schedules repair after a valid `exception`;
- schedules Author after a valid `change`;
- suspends after a valid escalation from each active role;
- rejects an active-role `end`;
- rejects cross-role writes;
- rejects proposals based on a stale frontier;
- deterministically orders reversed parallel completion;
- atomically rejects a parallel batch containing one invalid proposal;
- refuses a conforming but stale verdict;
- refuses settlement against mixed dependency versions;
- produces `scheduling_deadlock` when no legal next action exists;
- returns `non_convergent` at the exact cycle limit;
- does not speculate about a cycle beyond the limit;
- admits exactly one snapshot and one `end`;
- returns the same admitted snapshot after a post-commit crash;
- rejects resume of a converged run;
- produces crash/resume equivalence for deterministic roles; and
- verifies the exported snapshot without LangGraph or either database.

Every negative test must assert that no unauthorized snapshot exists.

## 24. Acceptance criteria

The Orchestrator role is correctly implemented only when:

- it exists as deterministic code rather than an LLM role;
- its pure reducer is independently testable without LangGraph;
- its admission wrapper cannot alter reducer decisions;
- it receives all three active-node states through typed maintained relations;
- all active-node writes remain proposals until admitted;
- ownership is checked before and during admission;
- staleness is derived transitively from exact dependencies;
- all scheduling decisions use one committed frontier;
- unsafe parallelism is rejected;
- local settlement never becomes process closure by itself;
- all convergence invariants are reported separately and must pass;
- snapshot admission and `end` are atomic;
- no checkpoint is treated as a snapshot;
- suspension, non-convergence, and failure remain distinct;
- every loop is bounded by Domain policy;
- crash recovery never duplicates admission;
- only one terminal snapshot may exist for a run; and
- an exported snapshot verifies independently of LangGraph.

## Definition

> **The Author governs meaning. The Implementer governs realization. The
> Verifier governs conformance. The Orchestrator governs convergence.**

The Orchestrator is the role that prevents activity from being mistaken for
completion. It admits the process output only when authored intent,
implemented reality, and verified conformance agree at the same recoverable
version frontier.
