from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from domain_runtime.adapters.langgraph.context import DomainRuntimeContext
from domain_runtime.adapters.langgraph.failures import map_graph_failure
from domain_runtime.adapters.langgraph.graph import build_graph
from domain_runtime.bootstrap import initial_frontier
from domain_runtime.protocol.enums import FailureCode, RoleName, RunStatus
from domain_runtime.protocol.failures import DomainError, DomainFailure
from domain_runtime.protocol.frontier import DomainFrontier, RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import ResolutionProposal
from domain_runtime.roles.base import RoleContext
from domain_runtime.roles.deterministic import (
    DeterministicAuthor,
    DeterministicImplementer,
    DeterministicVerifier,
)
from domain_runtime.storage.base import AdmissionStore


def _validate_checkpoint_thread_identity(
    checkpointer: Any, identity: RunIdentity
) -> None:
    get_tuple = getattr(checkpointer, "get_tuple", None)
    if not callable(get_tuple):
        raise ValueError("checkpointer cannot validate thread identity")
    checkpoint_tuple = get_tuple(
        {"configurable": {"thread_id": identity.thread_id}}
    )
    if checkpoint_tuple is None:
        return
    checkpoint = checkpoint_tuple.checkpoint
    channel_values = checkpoint.get("channel_values", {})
    identity_value = channel_values.get("identity")
    if identity_value is None:
        raise ValueError("checkpoint thread lacks a run identity")
    checkpoint_identity = RunIdentity.model_validate(identity_value)
    if checkpoint_identity != identity:
        raise ValueError(
            "checkpoint thread is owned by a different run identity"
        )


def deterministic_context(
    store: AdmissionStore, policy: RunPolicy, fixture: dict
) -> DomainRuntimeContext:
    return DomainRuntimeContext(
        roles={
            RoleName.AUTHOR: DeterministicAuthor(),
            RoleName.IMPLEMENTER: DeterministicImplementer(),
            RoleName.VERIFIER: DeterministicVerifier(),
        },
        role_context=RoleContext(fixture=fixture),
        admission_store=store,
        run_policy=policy,
    )


def _incompatible_resume(frontier: DomainFrontier, message: str) -> DomainError:
    return DomainError(
        DomainFailure(
            code=FailureCode.INCOMPATIBLE_RESUME,
            message=message,
            run_id=frontier.identity.run_id,
            frontier_hash=frontier.frontier_hash,
            component="resume",
            permitted_next_action=None,
        )
    )


def run_deterministic(
    *,
    identity: RunIdentity,
    policy: RunPolicy,
    fixture: dict,
    store: AdmissionStore,
    checkpointer: Any = None,
) -> DomainFrontier:
    saver = checkpointer or InMemorySaver()
    _validate_checkpoint_thread_identity(saver, identity)
    try:
        existing = store.load_frontier(identity.run_id)
    except KeyError:
        existing = None
    if existing is not None:
        if existing.identity != identity:
            raise ValueError("existing run identity does not match re-entry")
        if existing.policy != policy:
            raise ValueError("existing run policy does not match re-entry")
        snapshot = store.load_snapshot(identity.run_id)
        if (
            existing.status == RunStatus.CONVERGED
            and snapshot is not None
            and snapshot.identity == identity
            and snapshot.frontier_hash == existing.frontier_hash
        ):
            return existing
        if existing.status == RunStatus.RUNNING and snapshot is None:
            frontier = existing
        else:
            raise ValueError(
                f"run already exists without recoverable closure: {identity.run_id}"
            )
    else:
        frontier = initial_frontier(identity, policy)
        store.create_run(frontier)
    graph = build_graph(saver)
    context = deterministic_context(store, policy, fixture)
    config = {
        "configurable": {"thread_id": identity.thread_id},
        "recursion_limit": max(100, 2 * policy.max_cycles + 10),
    }
    try:
        result = graph.invoke(
            {
                "identity": identity.model_dump(mode="json"),
                "frontier": frontier.model_dump(mode="json"),
            },
            config=config,
            context=context,
            durability="sync",
        )
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError(map_graph_failure(exc, frontier)) from exc
    return DomainFrontier.model_validate(result["frontier"])


def resume_deterministic(
    *,
    resolution: ResolutionProposal,
    fixture: dict,
    store: AdmissionStore,
    checkpointer: Any,
) -> DomainFrontier:
    frontier = store.load_frontier(resolution.run_id)
    _validate_checkpoint_thread_identity(checkpointer, frontier.identity)
    if frontier.status is RunStatus.CONVERGED:
        raise _incompatible_resume(frontier, "converged run cannot resume; create a fork")
    escalation = frontier.unresolved_escalation
    if frontier.status is not RunStatus.SUSPENDED or escalation is None:
        raise _incompatible_resume(frontier, "run is not suspended")
    if (
        resolution.frontier_hash != frontier.frontier_hash
        or resolution.escalation_id != escalation.escalation_id
        or resolution.reactivate_role != escalation.reactivate_role
    ):
        raise _incompatible_resume(
            frontier, "resolution does not match suspended frontier"
        )
    required = escalation.allowed_resolution_schema.get("required", ())
    missing = [key for key in required if key not in resolution.data]
    if missing:
        raise _incompatible_resume(
            frontier, f"resolution is missing required fields: {missing}"
        )
    for key, declaration in escalation.allowed_resolution_schema.get(
        "properties", {}
    ).items():
        if key not in resolution.data:
            continue
        expected = declaration.get("type")
        value = resolution.data[key]
        valid_type = (
            (expected == "boolean" and isinstance(value, bool))
            or (expected == "string" and isinstance(value, str))
            or (expected == "object" and isinstance(value, dict))
            or (expected == "array" and isinstance(value, list))
            or expected is None
        )
        if not valid_type:
            raise _incompatible_resume(
                frontier, f"resolution field has wrong type: {key}"
            )
    graph = build_graph(checkpointer)
    resumed_fixture = dict(fixture)
    resumed_fixture["_resolved_roles"] = tuple(
        set(fixture.get("_resolved_roles", ())) | {resolution.reactivate_role.value}
    )
    context = deterministic_context(store, frontier.policy, resumed_fixture)
    config = {
        "configurable": {"thread_id": frontier.identity.thread_id},
        "recursion_limit": max(100, 2 * frontier.policy.max_cycles + 10),
    }
    try:
        result = graph.invoke(
            Command(resume=resolution.model_dump(mode="json")),
            config=config,
            context=context,
            durability="sync",
        )
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError(map_graph_failure(exc, frontier)) from exc
    return DomainFrontier.model_validate(result["frontier"])
