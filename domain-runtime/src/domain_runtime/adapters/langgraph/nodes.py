from __future__ import annotations

from dataclasses import replace

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from domain_runtime.adapters.langgraph.context import DomainRuntimeContext
from domain_runtime.adapters.langgraph.failures import map_role_failure
from domain_runtime.adapters.langgraph.state import DomainGraphState
from domain_runtime.kernel.admission import fail_frontier, reduce_frontier
from domain_runtime.kernel.ownership import validate_ownership
from domain_runtime.protocol.enums import RoleName
from domain_runtime.protocol.failures import DomainFailure
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import ResolutionProposal, RoleProposal
from domain_runtime.roles.base import external_operation_identity


def _external_effect_committed(exc: Exception) -> bool:
    return bool(getattr(exc, "effect_committed", False)) or (
        isinstance(exc, TimeoutError)
        and "after external side effect" in str(exc).lower()
    )


def _role_node(
    role: RoleName,
    slot: str,
    failure_slot: str,
    state: DomainGraphState,
    runtime: Runtime[DomainRuntimeContext],
) -> dict:
    frontier = DomainFrontier.model_validate(state["frontier"])
    operation_key = external_operation_identity(
        frontier=frontier,
        role=role,
        operation_name=f"{role.value}_propose",
        operation_input=runtime.context.role_context.fixture,
    )
    role_context = replace(
        runtime.context.role_context,
        operation_idempotency_key=operation_key,
    )
    role_function = runtime.context.roles[role]
    prepare = getattr(role_function, "prepare_proposal", None)
    if operation_key not in runtime.context.prepared_operations and callable(prepare):
        try:
            prepared_candidate = RoleProposal.model_validate(
                prepare(frontier, role_context)
            )
        except Exception:
            prepared_candidate = None
        if prepared_candidate is not None:
            runtime.context.prepared_operations[operation_key] = prepared_candidate
    attempts = 0
    while True:
        attempts += 1
        try:
            proposal = role_function.propose(frontier, role_context)
            proposal = RoleProposal.model_validate(proposal)
            cached_prepared = runtime.context.prepared_operations.get(operation_key)
            if cached_prepared is not None and proposal != cached_prepared:
                raise ValueError(
                    "operation identity produced a different proposal"
                )
            ownership = validate_ownership(frontier, proposal)
            if not ownership.valid:
                raise ValueError("; ".join(ownership.violations))
            return {
                slot: proposal.model_dump(mode="json"),
                failure_slot: None,
            }
        except Exception as exc:
            cached_prepared = runtime.context.prepared_operations.get(operation_key)
            if cached_prepared is not None and _external_effect_committed(exc):
                ownership = validate_ownership(frontier, cached_prepared)
                if not ownership.valid:
                    failure = map_role_failure(
                        ValueError("; ".join(ownership.violations)),
                        frontier,
                        role,
                        attempts,
                    )
                    return {
                        slot: None,
                        failure_slot: failure.model_dump(mode="json"),
                    }
                return {
                    slot: cached_prepared.model_dump(mode="json"),
                    failure_slot: None,
                }
            if (
                isinstance(exc, TimeoutError)
                and attempts <= frontier.policy.max_retries
            ):
                continue
            failure = map_role_failure(exc, frontier, role, attempts)
            return {
                slot: None,
                failure_slot: failure.model_dump(mode="json"),
            }


def author_node(
    state: DomainGraphState, runtime: Runtime[DomainRuntimeContext]
) -> dict:
    return _role_node(
        RoleName.AUTHOR, "author_proposal", "author_failure", state, runtime
    )


def implementer_node(
    state: DomainGraphState, runtime: Runtime[DomainRuntimeContext]
) -> dict:
    return _role_node(
        RoleName.IMPLEMENTER,
        "implementer_proposal",
        "implementer_failure",
        state,
        runtime,
    )


def verifier_node(
    state: DomainGraphState, runtime: Runtime[DomainRuntimeContext]
) -> dict:
    return _role_node(
        RoleName.VERIFIER,
        "verifier_proposal",
        "verifier_failure",
        state,
        runtime,
    )


def _collect(state: DomainGraphState) -> tuple[RoleProposal, ...]:
    proposals = []
    for slot in ("author_proposal", "implementer_proposal", "verifier_proposal"):
        value = state.get(slot)
        if value is not None:
            proposals.append(RoleProposal.model_validate(value))
    return tuple(proposals)


def _collect_failures(state: DomainGraphState) -> tuple[DomainFailure, ...]:
    failures = []
    for slot in ("author_failure", "implementer_failure", "verifier_failure"):
        value = state.get(slot)
        if value is not None:
            failures.append(DomainFailure.model_validate(value))
    return tuple(failures)


def orchestrator_node(
    state: DomainGraphState, runtime: Runtime[DomainRuntimeContext]
) -> dict:
    frontier = DomainFrontier.model_validate(state["frontier"])
    proposals = _collect(state)
    failures = _collect_failures(state)
    resolution_data = state.get("resolution_proposal")
    resolution = (
        ResolutionProposal.model_validate(resolution_data)
        if resolution_data is not None
        else None
    )
    if failures:
        proposals = ()
        decision = fail_frontier(frontier, failures[0])
    else:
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
    snapshot_ref = (
        {
            "run_id": admitted.frontier.identity.run_id,
            "snapshot_hash": decision.snapshot.snapshot_hash,
        }
        if decision.snapshot is not None
        else None
    )
    return {
        "frontier": admitted.frontier.model_dump(mode="json"),
        "author_proposal": None,
        "implementer_proposal": None,
        "verifier_proposal": None,
        "author_failure": None,
        "implementer_failure": None,
        "verifier_failure": None,
        "resolution_proposal": None,
        "scheduled_roles": tuple(role.value for role in decision.scheduled_roles),
        "orchestrator_decision": decision.model_dump(mode="json"),
        "interrupt_payload": decision.interrupt_payload,
        "terminal_status": decision.status.value,
        "snapshot_ref": snapshot_ref,
        "failure": decision.failure.model_dump(mode="json") if decision.failure else None,
    }


def suspend_node(state: DomainGraphState) -> dict:
    resolution = interrupt(state["interrupt_payload"])
    validated = ResolutionProposal.model_validate(resolution)
    return {"resolution_proposal": validated.model_dump(mode="json")}
