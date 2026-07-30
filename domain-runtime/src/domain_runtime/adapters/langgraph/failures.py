from langgraph.errors import GraphRecursionError, InvalidUpdateError

from domain_runtime.protocol.enums import FailureCode, RoleName
from domain_runtime.protocol.failures import DomainFailure
from domain_runtime.protocol.frontier import DomainFrontier


def map_graph_failure(exc: Exception, frontier: DomainFrontier) -> DomainFailure:
    exhausted = isinstance(exc, GraphRecursionError) and (
        frontier.cycle_ordinal >= frontier.policy.max_cycles
    )
    if isinstance(exc, InvalidUpdateError):
        code = FailureCode.CONCURRENT_UPDATE_CONFLICT
    elif exhausted:
        code = FailureCode.NON_CONVERGENT
    else:
        code = FailureCode.EXECUTION_FAILURE
    return DomainFailure(
        code=code,
        message=str(exc),
        run_id=frontier.identity.run_id,
        frontier_hash=frontier.frontier_hash,
        component="langgraph",
        retryable=False,
        permitted_next_action=None,
        cause_type=type(exc).__name__,
    )


def map_role_failure(
    exc: Exception,
    frontier: DomainFrontier,
    role: RoleName,
    attempts: int,
) -> DomainFailure:
    return DomainFailure(
        code=FailureCode.EXECUTION_FAILURE,
        message=str(exc),
        run_id=frontier.identity.run_id,
        frontier_hash=frontier.frontier_hash,
        component=f"role:{role.value}",
        retryable=isinstance(exc, TimeoutError),
        permitted_next_action=None,
        cause_type=type(exc).__name__,
        diagnostic_context={
            "role": role.value,
            "attempts": attempts,
            "retries_allowed": frontier.policy.max_retries,
        },
    )
