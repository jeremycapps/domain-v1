---
title: Domain LangGraph Validation Constraints
date: 2026-07-29
status: ready_for_validation
document_role: validation_handoff
implementation_target: Python LangGraph StateGraph
canonical_protocol_source: domain-example.yaml
companion_document: domain-langgraph-implementation-deliverables.md
scope: smallest executable Domain convergence runtime
---

# Domain LangGraph Validation Constraints

## Executive instruction

Validate the Domain implementation as a protocol first and as a LangGraph
application second.

The implementation is valid only if it preserves:

- three active nodes: **Author**, **Implementer**, and **Verifier**;
- one **Orchestrator sink**;
- six maintained relations represented as typed state;
- coherent version frontiers;
- deterministic staleness and convergence evaluation;
- explicit snapshot admission only after convergence; and
- recovery that cannot duplicate work, corrupt history, or manufacture closure.

Passing LangGraph execution is not sufficient. A run that reaches LangGraph
`END` without satisfying Domain's closure invariants is a validation failure.

## 1. Mandatory validation-agent setup

Before writing or executing the validation suite, the validation agent must add
the following TDD skill:

```bash
npx skills add https://github.com/mattpocock/skills --skill tdd
```

This is a directive for the validation agent. It does not authorize changing
the Domain protocol, weakening an acceptance condition, or treating the skill
as a source of architectural truth.

The validation agent must then:

1. read `domain-example.yaml`;
2. read `domain-langgraph-implementation-deliverables.md`;
3. convert every invariant in this document into a failing test before
   accepting the corresponding implementation behavior;
4. run the deterministic suite without network access or model credentials;
5. preserve the failing fixture and failure message for every defect found.

## 2. Authority and precedence

When sources disagree, use this order:

1. `domain-example.yaml` defines the Domain protocol.
2. This document defines the validation constraints for that protocol.
3. `domain-langgraph-implementation-deliverables.md` defines the implementation
   handoff.
4. LangGraph documentation defines runtime behavior, not Domain semantics.
5. Implementation code is evidence to test, never authority to reinterpret the
   protocol.

The validation agent must not silently resolve a conflict. It must fail the
affected test as `specification_conflict` and report the exact conflicting
statements.

## 3. Validation model

Validation has four independent questions:

| Layer | Question |
|---|---|
| Protocol | Is the Domain state structurally and semantically valid? |
| Transition | Is the proposed next frontier a legitimate consequence of the committed frontier? |
| Execution | Did LangGraph schedule, checkpoint, interrupt, and resume the protocol correctly? |
| Output | Is the admitted snapshot current, conforming, complete, portable, and independently verifiable? |

All four layers must pass. Success at one layer cannot compensate for failure
at another.

## 4. Canonical topology constraints

### VAL-TOP-001 — Exact substantive node set

The work-state graph must contain exactly:

```text
Author
Implementer
Verifier
Orchestrator
```

Author, Implementer, and Verifier are active nodes. Orchestrator is the sink.
Helper nodes may exist in the LangGraph control graph only when they are
mechanical adapters and do not acquire Domain ownership.

Failure conditions:

- a fourth substantive role is introduced;
- Orchestrator authors, implements, or verifies work;
- an adapter can admit state without passing through Orchestrator;
- `Validator` is emitted as a canonical node name.

`validator` may be accepted only as an intake alias and must normalize to
`verifier` before canonical state or hashing.

### VAL-TOP-002 — Exact maintained relation set

The runtime state must represent all six relations:

| Writer | Relation | Reader |
|---|---|---|
| Author | `contract` | Implementer |
| Author | `validation_reference` | Verifier |
| Implementer | `result_and_evidence` | Verifier |
| Author | `authored_state` | Orchestrator |
| Implementer | `implemented_state` | Orchestrator |
| Verifier | `verified_state` | Orchestrator |

Failure conditions:

- a maintained relation exists only as a LangGraph edge;
- a required relation is absent from typed Domain state;
- a control-flow route is serialized as a substantive Domain relation;
- `start`, `next`, `change`, `exception`, `escalation`, or `end` is modeled as
  one of the six maintained relations.

### VAL-TOP-003 — Orchestrator mediation

Every active-node execution must return to Orchestrator before another active
node is scheduled. Active nodes must not dispatch one another directly.

The graph may fan out from Orchestrator to multiple eligible active nodes in
one super-step. Their writes must still be committed and reduced before
Orchestrator evaluates the next frontier.

## 5. State and schema constraints

### VAL-STA-001 — Required identity

Every run must have stable `program_id`, `process_id`, and `run_id` values.
Every artifact must have:

- stable object ID;
- canonical object kind;
- monotonic version;
- canonical content hash;
- producing role;
- producing cycle ordinal;
- exact dependency references; and
- validated payload.

Missing identity is invalid input. Identity may not be inferred after snapshot
admission.

### VAL-STA-002 — Canonical serialization

Semantically equivalent state must serialize identically and produce the same
content hash.

Hash-critical content must reject or normalize:

- unordered maps and sets;
- locale-dependent numeric or date formats;
- non-finite floats;
- ambiguous decimal precision;
- unnormalized timestamps;
- platform-dependent paths or line endings;
- random UUIDs used as the sole basis of content identity; and
- aliases such as `validator` that have not been canonicalized.

### VAL-STA-003 — Version monotonicity

For one artifact identity:

- a new version must be greater than the latest admitted version;
- the same version and same payload is an idempotent replay;
- the same version and different payload is corruption;
- a lower version is a regression and must be rejected;
- a skipped version is allowed only if the protocol explicitly records why.

### VAL-STA-004 — Immutability of history

An admitted artifact version, event, verdict, or snapshot cannot be mutated in
place. Corrections create new versions or a new branch. Historical versions
must remain addressable.

### VAL-STA-005 — Unknown is not zero or false

Missing, unknown, not-yet-evaluated, and explicitly false are distinct values.
The implementation must not use truthiness to collapse them.

Examples:

- unknown measurement is not `0`;
- absent verdict is not `nonconforming`;
- no escalation record is not a resolved escalation;
- missing evidence is not empty-but-sufficient evidence.

## 6. Ownership and write constraints

### VAL-OWN-001 — Role ownership

| Role | Exclusive Domain writes |
|---|---|
| Author | contract, validation reference, authored state |
| Implementer | result, evidence, implemented state |
| Verifier | verdict, verified state |
| Orchestrator | schedule, ordinal, derived staleness, admitted events, run status, snapshot |

Any cross-owner write must fail before the proposed update enters canonical
state.

### VAL-OWN-002 — Read-only committed frontier

Each active node receives an immutable view of one committed frontier. A node
must not observe another node's writes from the same super-step.

### VAL-OWN-003 — Proposal before admission

Active nodes may emit proposed writes and proposed events. Only Orchestrator
may validate, order, and admit those proposals.

Partial admission is forbidden: if one proposal is internally inconsistent,
the containing role update must be rejected atomically.

### VAL-OWN-004 — Idempotent role execution

Re-running a role against the same:

```text
run_id + role + committed_frontier + operation
```

must not create a second external effect, artifact version, or admitted event.

## 7. Dependency and staleness constraints

Staleness must be derived from dependency references. A mutable `stale: true`
flag may be cached for inspection, but it cannot be the only authority.

### VAL-DEP-001 — Contract dependency

A result must name the exact contract version it implements.

When the contract changes:

- current result becomes stale;
- evidence for that result becomes stale;
- verdict over that result becomes stale;
- Implementer must be reactivated;
- Verifier may run only after current result and evidence exist.

### VAL-DEP-002 — Validation dependency

A verdict must name the exact validation-reference version it applies.

When only the validation reference changes:

- verdict becomes stale;
- Verifier must be reactivated;
- result and evidence do not become stale unless the new rules change their
  required shape or the Author also changes the contract.

### VAL-DEP-003 — Result dependency

Evidence and verdict must name the exact result version they support or
evaluate.

When result changes:

- prior evidence becomes stale unless it is explicitly content-addressed and
  proven applicable to the new result;
- prior verdict becomes stale;
- Verifier cannot accept the old verdict;
- evidence reuse must be an explicit new reference, never an implicit carryover.

### VAL-DEP-004 — Evidence dependency

When evidence changes, the verdict becomes stale. Evidence must not be changed
after verification without causing re-verification.

### VAL-DEP-005 — Transitive staleness

The staleness function must compute the transitive closure of invalidated
dependencies. It must return every stale artifact and a machine-readable
reason chain.

### VAL-DEP-006 — No stale closure

No state containing a stale contract dependency, result dependency, evidence
dependency, validation dependency, node status, or unadmitted proposal may
converge.

## 8. Signal and event constraints

Signals are runtime events, not graph edges.

| Signal | Valid origin | Required effect |
|---|---|---|
| `start` | runtime/Orchestrator | Initialize one run |
| `next` | active node | Report local settlement; return control to Orchestrator |
| `change` | active node | Request Author-owned meaning revision |
| `exception` | active node, ordinarily Verifier | Request repair within current authored meaning |
| `escalation` | any active node | Suspend and route outside the current authority/capability boundary |
| `end` | Orchestrator only | Record snapshot admission and successful closure |

### VAL-EVT-001 — Deterministic order

Concurrent role proposals must be admitted in a deterministic order independent
of task completion timing. The order key must be explicit and stable, such as:

```text
cycle ordinal → canonical role order → role-local proposal ordinal → content hash
```

### VAL-EVT-002 — No double admission

An event with the same idempotency identity may be admitted at most once.

### VAL-EVT-003 — Signal legality

Reject:

- `end` from an active node;
- `start` after a run has started;
- `next` from a node with uncommitted or invalid owned state;
- `change` without identifying the authored object requiring revision;
- `exception` without identifying the current meaning and repair target;
- `escalation` without origin, reason, frontier, and permissible resume inputs.

### VAL-EVT-004 — Event continuity

Admitted event ordinals must be strictly increasing with no duplicates.
Replay must preserve original event IDs and ordinals. A fork must preserve its
parent history and acquire a distinct branch or run identity for new events.

## 9. Scheduling and concurrency constraints

### VAL-SCH-001 — Eligibility

Orchestrator may schedule:

- Author when contract or validation reference is absent, invalid, unsettled,
  or subject to a valid change request;
- Implementer when a current contract exists and result or evidence is absent,
  stale, exceptional, or unsettled;
- Verifier only when current validation reference, result, and required
  evidence exist and verdict is absent, stale, or unsettled.

### VAL-SCH-002 — Safe parallelism

Nodes may share a super-step only if:

1. each reads the same committed frontier;
2. their Domain write sets are disjoint;
3. neither node requires the other node's proposed write from that super-step;
4. all shared state channels have explicit deterministic reducers where
   concurrent updates are possible; and
5. proposal ordering remains deterministic.

If any condition is unproven, schedule sequentially through Orchestrator.

### VAL-SCH-003 — No concurrent overwrite

A fan-out that causes two nodes to update a non-reduced single-value channel is
an adapter defect. The validation suite must deliberately trigger this shape
and prove it is rejected rather than silently last-write-wins.

### VAL-SCH-004 — Bounded execution

Every run must have explicit limits for:

- maximum Domain cycles;
- maximum execution time, if enforced;
- maximum retry attempts per recoverable operation; and
- maximum size for events, evidence, and serialized state.

Cycle exhaustion must become `non_convergent`, never `converged` or an
unclassified runtime recursion error.

### VAL-SCH-005 — No runnable-node deadlock

If the run is not converged, suspended, non-convergent, or failed, Orchestrator
must identify at least one eligible next action. Otherwise the state is a
`scheduling_deadlock`.

## 10. Convergence constraints

Implement one pure:

```python
evaluate_convergence(state) -> ConvergenceReport
```

function. It must not call an LLM, mutate state, read wall-clock time, or depend
on LangGraph checkpoint metadata.

### VAL-CON-001 — Necessary closure conditions

All conditions are required:

1. contract is valid and Author-settled;
2. validation reference is valid and Author-settled;
3. result implements the current contract version;
4. evidence supports the current result version;
5. verdict evaluates the current validation reference, result, and evidence;
6. verdict is conforming;
7. Author, Implementer, and Verifier are locally settled;
8. no artifact or node state is stale;
9. no proposal is unadmitted;
10. no update, change, exception, escalation, or resume resolution is pending;
11. all identities, hashes, versions, and event ordinals validate; and
12. the frontier is internally self-consistent.

### VAL-CON-002 — Local settlement is not closure

Any one or two settled nodes, or all three settled against different versions,
must fail convergence.

### VAL-CON-003 — Conforming is not current

A conforming verdict over an old result, old evidence, or old validation
reference must fail convergence.

### VAL-CON-004 — Stability confirmation

The snapshot must be derived from the exact frontier evaluated by the
convergence function. No write may occur between successful evaluation and
snapshot admission. If the state changes, convergence must be reevaluated.

### VAL-CON-005 — Only Orchestrator ends

Only Orchestrator may:

- admit the snapshot;
- emit `end`;
- set terminal status `converged`; and
- route to LangGraph `END` as a successful run.

## 11. Snapshot constraints

### VAL-SNP-001 — Required content

The snapshot must include or resolve within the same portable package:

- program, process, run, and branch identity;
- contract ID, version, and hash;
- validation-reference ID, version, and hash;
- result ID, version, and hash;
- evidence ID, version, hash, or content-addressed references;
- verdict ID, version, and hash;
- admitted event ordinal and event-history integrity reference;
- convergence report;
- snapshot schema version; and
- snapshot content hash.

### VAL-SNP-002 — Content-derived identity

Snapshot identity must be derived from canonical content. A random UUID may be
included as a locator, but cannot establish integrity.

### VAL-SNP-003 — Independent verification

`domain verify SNAPSHOT_FILE` must verify a closed snapshot without access to:

- the LangGraph checkpointer;
- the original Python process;
- model credentials;
- network access; or
- mutable external state not explicitly referenced by content hash.

### VAL-SNP-004 — Tamper detection

Changing any included payload, dependency reference, version, event ordinal,
verdict, or hash must cause verification to fail.

### VAL-SNP-005 — One closure per run

A run may admit at most one terminal snapshot. Later work must create a new run
or explicit fork. Resuming a converged run in place is forbidden.

## 12. Persistence, interrupt, and recovery constraints

### VAL-PER-001 — Checkpoint is not snapshot

No checkpoint, including the last checkpoint before `END`, is automatically a
Domain snapshot.

### VAL-PER-002 — Thread isolation

Each run must use a unique LangGraph `thread_id`. Two runs with the same process
input must not share mutable checkpoint state.

### VAL-PER-003 — Crash equivalence

For deterministic roles:

```text
snapshot(uninterrupted run) == snapshot(crash + resume run)
```

apart from explicitly excluded non-semantic runtime metadata. Content hashes
must match.

### VAL-PER-004 — Partial super-step recovery

If one parallel role succeeds and another fails:

- successful durable side effects must not repeat;
- uncommitted Domain frontier updates must not appear partially admitted;
- retry must use the same idempotency identity;
- deterministic event order must remain unchanged.

### VAL-PER-005 — Escalation suspension

Escalation must suspend with:

- originating role;
- coherent current frontier;
- reason;
- missing authority, information, evidence, access, or capability;
- allowed resolution schema; and
- correct reactivation target.

Invalid resolution data must not advance the frontier.

### VAL-PER-006 — Resume compatibility

Resume must fail as `incompatible_resume` when:

- run is already converged;
- resolution targets another run or frontier;
- canonical dependencies changed outside the suspended run;
- schema version is unsupported;
- resolution violates the declared permissible-input schema; or
- checkpoint history is incomplete or corrupted.

### VAL-PER-007 — Durability mode

Crash-recovery tests must use synchronous checkpoint durability or an
equivalent guarantee. Tests using weaker durability must state the expected
loss window and may not claim exact crash equivalence.

### VAL-PER-008 — Checkpoint independence

Deleting checkpoints after snapshot export must not invalidate the exported
snapshot. Deleting checkpoints before closure may make the run unrecoverable,
but must not manufacture a snapshot or mutate prior exports.

## 13. Failure taxonomy

The implementation must return structured failures. Do not reduce every
failure to `failed`.

| Code | Meaning | Terminal status | Snapshot allowed |
|---|---|---|---|
| `invalid_input` | Process or initial state fails schema or semantic validation | `failed` | No |
| `specification_conflict` | Authoritative documents conflict | `failed` | No |
| `ownership_violation` | A role attempted a forbidden write | `failed` | No |
| `version_conflict` | Version regression or same-version/different-content write | `failed` | No |
| `integrity_failure` | Hash, identity, ordinal, or history verification failed | `failed` | No |
| `stale_dependency` | An operation attempted to consume stale state | `failed` or reroute | No |
| `invalid_signal` | Signal origin or payload is illegal | `failed` | No |
| `concurrent_update_conflict` | Parallel writes cannot be deterministically reduced | `failed` | No |
| `scheduling_deadlock` | No legal next action exists for a nonterminal run | `failed` | No |
| `execution_failure` | Node, tool, or adapter raised an unrecoverable error | `failed` | No |
| `persistence_failure` | Checkpoint or recovery state could not be durably recorded | `failed` | No |
| `serialization_failure` | Canonical export or import failed | `failed` | No |
| `incompatible_resume` | Resume input or dependency frontier does not match suspension | `suspended` or `failed` | No |
| `escalated` | Current scope cannot legitimately continue | `suspended` | No |
| `non_convergent` | Bounded cycle budget exhausted without fixed point | `non_convergent` | No |
| `converged` | All closure constraints passed and snapshot was admitted | `converged` | Yes |

Every failure record must include:

- code;
- human-readable message;
- run and frontier identity;
- originating component;
- causal exception type, when applicable;
- affected object and dependency references;
- retryability;
- permitted next action; and
- redacted diagnostic context.

Runtime exceptions must be mapped explicitly. In particular, LangGraph
recursion-limit exhaustion must become Domain `non_convergent` when caused by
the bounded Domain loop, while an unexpected adapter recursion error remains
`execution_failure`.

## 14. Required edge-case matrix

Each case requires a fixture, an assertion on terminal status, and an assertion
that no unauthorized snapshot exists.

| ID | Edge case | Expected behavior |
|---|---|---|
| EC-001 | Empty initial state | Schedule Author; do not schedule Implementer or Verifier |
| EC-002 | Contract exists, validation reference absent | Author remains required; Implementer may run only against the current contract if parallel eligibility is proven |
| EC-003 | Validation reference exists, contract absent | Schedule Author; block Implementer and Verifier |
| EC-004 | Result references nonexistent contract | Reject as `invalid_input` or `stale_dependency` |
| EC-005 | Evidence references nonexistent result | Reject |
| EC-006 | Verdict omits evidence dependency | Reject |
| EC-007 | All nodes settled, verdict absent | Not converged; schedule Verifier |
| EC-008 | Conforming verdict over old result | Not converged; schedule Verifier |
| EC-009 | Nonconforming verdict with repair target | Admit `exception`; reactivate Implementer |
| EC-010 | Nonconforming verdict requiring meaning change | Admit `change`; reactivate Author |
| EC-011 | Author revises contract while result is pending | Commit new contract; stale old result path; rerun Implementer |
| EC-012 | Author revises validation only | Keep result current when shape permits; stale verdict |
| EC-013 | Implementer emits same result twice | Idempotent; no extra version or event |
| EC-014 | Implementer reuses version with different result | `version_conflict` |
| EC-015 | Evidence arrives after result changed | Reject as stale |
| EC-016 | Verifier reads current rules and stale result | Block verification |
| EC-017 | Active node emits `end` | `invalid_signal` |
| EC-018 | Orchestrator emits `end` before snapshot admission | Fail |
| EC-019 | Snapshot admitted before final event merge | Fail |
| EC-020 | Two parallel nodes write one unreduced field | `concurrent_update_conflict` |
| EC-021 | Parallel completion order reverses across runs | Admitted event order and snapshot hash remain equal |
| EC-022 | Node crashes before any durable side effect | Retry safely |
| EC-023 | Node crashes after side effect but before return | Resume without duplicating effect |
| EC-024 | Process crashes after convergence check but before snapshot commit | Reevaluate or atomically finish; never emit two snapshots |
| EC-025 | Process crashes after snapshot commit but before CLI response | Resume reports existing closure; no second snapshot |
| EC-026 | Escalation from each active role | Suspend with role-specific payload |
| EC-027 | Invalid escalation resolution | Remain suspended; frontier unchanged |
| EC-028 | Valid escalation resolution | Record resolution event and reactivate correct role |
| EC-029 | Resume with another run's resolution | `incompatible_resume` |
| EC-030 | Resume a converged run | Reject; require fork/new run |
| EC-031 | Cycle limit equals zero | Validate configuration or return immediate `non_convergent`; no execution |
| EC-032 | Exact final allowed cycle converges | Admit one snapshot |
| EC-033 | One cycle beyond limit would converge | Return `non_convergent`; do not speculate |
| EC-034 | Oscillation between two valid but nonconforming states | Detect or exhaust budget; no snapshot |
| EC-035 | Stable nonconforming state | `non_convergent` or suspended policy outcome; never converged |
| EC-036 | No eligible node and no terminal status | `scheduling_deadlock` |
| EC-037 | Unknown measurement | Preserve `unknown`; structural flow continues |
| EC-038 | Measurement query changes | Start new segment or explicit rebase |
| EC-039 | Numeric NaN or infinity in measurement | Reject observation |
| EC-040 | Contract changes measurement reference | Do not compare across trajectory segments silently |
| EC-041 | Snapshot byte order/map order changes | Canonical hash remains equal |
| EC-042 | Snapshot payload is altered | Independent verification fails |
| EC-043 | Checkpoint is exported as snapshot | Verification rejects it |
| EC-044 | Two runs share a thread ID | Validation rejects configuration |
| EC-045 | Replay from prior checkpoint | Original history is unchanged |
| EC-046 | Fork from prior checkpoint | Parent history preserved; new branch identity assigned |
| EC-047 | Model-backed role returns malformed proposal | Reject proposal; no partial canonical write |
| EC-048 | Model-backed role times out | Apply bounded retry or fail/suspend by policy; no invented result |
| EC-049 | External evidence unavailable | Block or escalate; never treat absence as sufficient evidence |
| EC-050 | Schema migration encounters unsupported version | Fail closed with `invalid_input` or explicit migration requirement |

## 15. Measurement and kinematic validation

Measurement is an optional projection and cannot override structural
convergence.

For a versioned query:

\[
x_n=q(S_n)
\]

\[
v_n=x_n-x_{n-1}
\]

\[
a_n=v_n-v_{n-1}
\]

Constraints:

- one observation is insufficient for velocity;
- two observations are insufficient for acceleration;
- insufficient history returns `unknown`;
- observations from different query versions or reference states are not
  placed on one trajectory;
- vector dimensions and units must match before subtraction;
- missing components remain unknown rather than being filled with zero;
- forecasts may inform diagnostics but cannot admit a snapshot;
- `v_n = 0` and `a_n = 0` do not imply convergence when the verdict is absent,
  stale, or nonconforming;
- a structurally converged run does not require a numeric measurement unless
  its authored validation reference explicitly requires one.

Required numerical edge tests:

- integer, decimal, and vector observations;
- decimal precision and rounding boundaries;
- tolerance exactly at, below, and above the authored threshold;
- negative velocity and acceleration;
- zero velocity with nonzero prior velocity;
- oscillation;
- query change;
- reference-state change; and
- unknown, NaN, and infinite values.

## 16. Test strategy

### 16.1 Unit tests

Test as pure functions:

- schema parsing and canonicalization;
- content hashing;
- version admission;
- ownership validation;
- dependency validation;
- transitive staleness;
- proposal validation;
- deterministic event ordering;
- routing eligibility;
- convergence;
- snapshot construction and verification;
- measurement finite differences; and
- failure mapping.

### 16.2 Property-based tests

Generate valid and invalid dependency graphs and prove:

1. no stale graph converges;
2. no nonconforming verdict converges;
3. no unresolved signal converges;
4. changing a snapshot component changes its hash;
5. canonical map ordering does not change its hash;
6. event ordering is independent of concurrent completion timing;
7. admitted versions never decrease;
8. same-version/different-content writes are always rejected;
9. only owned fields can be written by each role; and
10. crash/resume of deterministic fixtures is observationally equivalent to
    uninterrupted execution.

### 16.3 State-machine tests

Model the run with generated command sequences:

```text
author_update
implementer_update
verifier_update
change
exception
escalate
resolve
crash
resume
replay
fork
```

After every command, assert all invariants, not merely the final status.

### 16.4 Mutation tests

The suite must fail when deliberately mutating:

- `==` to `!=` in version comparison;
- current dependency lookup to latest-by-object without version check;
- `all(...)` to `any(...)` in convergence;
- conforming check removal;
- unresolved escalation check removal;
- event sort key;
- snapshot hash input;
- role ownership map;
- cycle-limit comparison boundary; and
- checkpoint/snapshot type distinction.

Surviving mutations are validation gaps.

### 16.5 Fault-injection tests

Inject failure:

- before role execution;
- during external side effect;
- after external side effect but before role return;
- during proposal admission;
- during checkpoint write;
- after checkpoint write;
- during convergence evaluation;
- after convergence but before snapshot commit;
- after snapshot commit but before `END`; and
- during CLI export.

For each injection point, assert atomicity, idempotency, history integrity, and
absence of false closure.

### 16.6 Adapter tests

Compile a new graph and checkpointer per test. Validate:

- graph topology;
- conditional routing;
- node-level invocation;
- partial execution;
- super-step state frontiers;
- reducers for all concurrently written channels;
- unique thread IDs;
- interrupt payload and resume;
- recursion/cycle-limit mapping;
- synchronous durability for exact recovery tests; and
- checkpoint independence from exported snapshots.

LangGraph's official testing guidance recommends isolated graph/checkpointer
instances and supports testing individual compiled nodes and partial
execution. Its StateGraph documentation also requires explicit reducers for
state channels that receive concurrent writes.

## 17. Golden deterministic scenarios

The suite must include at least four complete golden traces.

### GOLD-001 — Direct convergence

```text
start
→ Author writes contract v1 and validation v1
→ Implementer writes result v1 and evidence v1 against contract v1
→ Verifier writes conforming verdict v1 against validation v1/result v1/evidence v1
→ all three settle
→ Orchestrator admits snapshot
→ end
```

### GOLD-002 — Repair loop

```text
verdict v1 nonconforming
→ exception
→ Implementer writes result v2 and evidence v2
→ Verifier writes conforming verdict v2
→ snapshot
```

No Author update is permitted unless the repair exposes a meaning change.

### GOLD-003 — Contract change

```text
Implementer requests change
→ Author writes contract v2
→ result v1, evidence v1, verdict v1 become stale
→ Implementer writes result v2/evidence v2
→ Verifier writes verdict v2
→ snapshot
```

### GOLD-004 — Escalate and resume

```text
Verifier escalates insufficient evidence
→ run suspends
→ valid evidence resolution is supplied
→ resolution event admitted
→ Verifier reactivated against the resumed current frontier
→ conforming verdict
→ snapshot
```

Each golden trace must assert every frontier, scheduled node set, admitted
event, dependency reference, status, and final snapshot hash.

## 18. Validation gates

### Gate A — Static protocol gate

Pass only when:

- schemas reject all illegal combinations;
- ownership is mechanically enforceable;
- canonical hashing is deterministic;
- all six maintained relations are present; and
- topology matches the Domain protocol.

### Gate B — Deterministic kernel gate

Pass only when:

- staleness, routing, convergence, and snapshot admission are pure and
  deterministic;
- all golden fixtures pass;
- property tests establish that invalid frontiers cannot close; and
- mutation testing finds no surviving critical mutation.

### Gate C — LangGraph adapter gate

Pass only when:

- active nodes cannot bypass Orchestrator;
- parallel writes reduce deterministically;
- cycle limits map to Domain terminal statuses;
- each test uses isolated persistence; and
- runtime `END` cannot be mistaken for Domain convergence.

### Gate D — Recovery gate

Pass only when:

- every fault-injection point preserves atomicity;
- idempotent effects do not duplicate;
- escalation resumes safely;
- deterministic crash/resume matches uninterrupted execution; and
- replay and fork preserve history correctly.

### Gate E — Portable output gate

Pass only when:

- exported snapshot verifies offline;
- tampering is detected;
- checkpoint deletion does not affect the export;
- reserialization preserves snapshot identity; and
- one run cannot admit two closures.

### Gate F — Optional model-adapter gate

LLM-backed roles are allowed only after Gates A–E pass with deterministic
roles. Pass only when malformed, incomplete, contradictory, timed-out, and
nondeterministic model proposals remain confined behind the same protocol
validation boundary.

## 19. Required validation artifacts

The validation agent must deliver:

```text
tests/
  unit/
  property/
  state_machine/
  integration/
  recovery/
  mutation/
  fixtures/
  golden/
validation-report.json
validation-report.md
```

`validation-report.json` must include:

- implementation commit or content identity;
- dependency lockfile hash;
- schema version;
- test counts by gate;
- pass, fail, skip, and expected-failure counts;
- property-test seeds;
- mutation score and surviving mutations;
- fault-injection coverage;
- golden snapshot hashes;
- unresolved defects;
- exact command used to run the suite; and
- timestamp as non-hash-critical report metadata.

A skipped required test is a failed gate unless the skip is explicitly allowed
by this document.

## 20. Definition of validation success

The implementation is validated only when:

- Gates A through E pass;
- every required edge case has an executable test;
- no critical mutation survives;
- no stale, unresolved, nonconforming, or internally inconsistent frontier can
  produce a snapshot;
- deterministic repeats and crash/resume produce equivalent snapshot content;
- an exported snapshot verifies without LangGraph;
- failure outcomes are structured and distinguish suspension,
  non-convergence, and execution failure; and
- the suite runs without network access or model credentials.

The optional model-adapter gate may remain unimplemented without blocking the
deterministic reference runtime.

## Validation doctrine

> **Domain validity is stronger than successful graph execution.**

> **A checkpoint proves that execution state was persisted. A snapshot proves
> that authored meaning, implemented reality, and verified conformance settled
> at one coherent frontier.**

> **When proof is incomplete, fail closed: suspend, reject, or return
> non-convergent—never infer convergence.**

## Current LangGraph references

- [LangGraph testing](https://docs.langchain.com/oss/python/langgraph/test)
- [StateGraph and super-step semantics](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Concurrent state update errors](https://docs.langchain.com/oss/python/langgraph/errors/INVALID_CONCURRENT_GRAPH_UPDATE)
- [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Checkpoint durability modes](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- [Recursion-limit failures](https://docs.langchain.com/oss/python/langgraph/errors/GRAPH_RECURSION_LIMIT)
