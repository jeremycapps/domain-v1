from enum import StrEnum


class RoleName(StrEnum):
    AUTHOR = "author"
    IMPLEMENTER = "implementer"
    VERIFIER = "verifier"
    ORCHESTRATOR = "orchestrator"

    @classmethod
    def _missing_(cls, value: object) -> "RoleName | None":
        if value == "validator":
            return cls.VERIFIER
        return None


class ArtifactKind(StrEnum):
    CONTRACT = "contract"
    VALIDATION_REFERENCE = "validation_reference"
    RESULT = "result"
    EVIDENCE = "evidence"
    VERDICT = "verdict"
    SNAPSHOT = "snapshot"


class NodeStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    SETTLED = "settled"
    BLOCKED = "blocked"
    ESCALATED = "escalated"


class Signal(StrEnum):
    START = "start"
    NEXT = "next"
    CHANGE = "change"
    EXCEPTION = "exception"
    ESCALATION = "escalation"
    END = "end"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUSPENDED = "suspended"
    NON_CONVERGENT = "non_convergent"
    FAILED = "failed"
    CONVERGED = "converged"


class Conformance(StrEnum):
    CONFORMING = "conforming"
    NONCONFORMING = "nonconforming"
    UNKNOWN = "unknown"


class FailureCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    SPECIFICATION_CONFLICT = "specification_conflict"
    OWNERSHIP_VIOLATION = "ownership_violation"
    VERSION_CONFLICT = "version_conflict"
    INTEGRITY_FAILURE = "integrity_failure"
    STALE_DEPENDENCY = "stale_dependency"
    INVALID_SIGNAL = "invalid_signal"
    CONCURRENT_UPDATE_CONFLICT = "concurrent_update_conflict"
    SCHEDULING_DEADLOCK = "scheduling_deadlock"
    EXECUTION_FAILURE = "execution_failure"
    PERSISTENCE_FAILURE = "persistence_failure"
    SERIALIZATION_FAILURE = "serialization_failure"
    INCOMPATIBLE_RESUME = "incompatible_resume"
    ESCALATED = "escalated"
    NON_CONVERGENT = "non_convergent"
    CONVERGED = "converged"

