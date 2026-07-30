from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from domain_runtime.protocol.artifacts import ArtifactRef
from domain_runtime.protocol.frontier import DomainFrontier


class Unknown(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["unknown"] = "unknown"
    reason: str


ExactScalar = Decimal
ExactVector = tuple[Decimal, ...]
ExactValue = ExactScalar | ExactVector
MeasurementValue = ExactValue | Unknown


class MeasurementQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    query_id: str
    version: int = Field(gt=0)
    metric: Literal["acceptance_criteria_satisfied", "unresolved_requirements", "evidence_coverage"]
    unit: str
    reference_state: ArtifactRef | None = None


class MeasurementObservation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    query: MeasurementQuery
    frontier_hash: str
    cycle_ordinal: int
    value: MeasurementValue


class MotionMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    position: MeasurementValue
    velocity: MeasurementValue
    acceleration: MeasurementValue


def _current_reference_states(frontier: DomainFrontier) -> tuple[ArtifactRef, ...]:
    refs = [
        frontier.relations.contract,
        frontier.relations.validation_reference,
        frontier.current_verdict,
    ]
    result_and_evidence = frontier.relations.result_and_evidence
    if result_and_evidence is not None:
        refs.extend((result_and_evidence.result, result_and_evidence.evidence))
    return tuple(ref for ref in refs if ref is not None)


def measure(frontier: DomainFrontier, query: MeasurementQuery) -> MeasurementObservation:
    verdict = frontier.artifact(frontier.current_verdict)
    if (
        query.reference_state is not None
        and query.reference_state not in _current_reference_states(frontier)
    ):
        value: MeasurementValue = Unknown(
            reason="measurement reference state is not current"
        )
    elif verdict is None or not isinstance(verdict.payload, dict):
        value = Unknown(reason="verdict is not available")
    elif query.metric == "acceptance_criteria_satisfied":
        outcomes = verdict.payload.get("criteria_outcomes")
        if not isinstance(outcomes, list) or not outcomes:
            value = Unknown(reason="criteria outcomes are unavailable")
        else:
            passed = sum(1 for outcome in outcomes if outcome.get("passed") is True)
            value = Decimal(passed) / Decimal(len(outcomes))
    elif query.metric == "evidence_coverage":
        value = (
            Decimal("1")
            if verdict.payload.get("evidence_sufficiency") == "sufficient"
            else Decimal("0")
        )
    else:
        value = Decimal(len(frontier.unresolved_signals))
    return MeasurementObservation(
        query=query,
        frontier_hash=frontier.frontier_hash,
        cycle_ordinal=frontier.cycle_ordinal,
        value=value,
    )


def _difference(current: ExactValue, previous: ExactValue) -> ExactValue | None:
    if isinstance(current, Decimal) and isinstance(previous, Decimal):
        return current - previous
    if (
        isinstance(current, tuple)
        and isinstance(previous, tuple)
        and len(current) > 0
        and len(current) == len(previous)
    ):
        return tuple(
            current_component - previous_component
            for current_component, previous_component in zip(current, previous)
        )
    return None


def motion(observations: tuple[MeasurementObservation, ...]) -> MotionMetrics:
    if not observations:
        unknown = Unknown(reason="no observations")
        return MotionMetrics(position=unknown, velocity=unknown, acceleration=unknown)
    latest_observation = observations[-1]
    values: list[ExactValue] = []
    for observation in observations:
        if (
            observation.query != latest_observation.query
            or isinstance(observation.value, Unknown)
        ):
            unknown = Unknown(
                reason="observations are unknown or belong to different segments"
            )
            return MotionMetrics(
                position=latest_observation.value,
                velocity=unknown,
                acceleration=unknown,
            )
        values.append(observation.value)
    latest = values[-1]
    if isinstance(latest, tuple) and not latest:
        unknown = Unknown(reason="observations are unknown or belong to different segments")
        return MotionMetrics(position=latest, velocity=unknown, acceleration=unknown)
    if len(observations) < 2:
        return MotionMetrics(
            position=latest,
            velocity=Unknown(reason="two observations required"),
            acceleration=Unknown(reason="three observations required"),
        )
    previous = values[-2]
    velocity = _difference(latest, previous)
    if velocity is None:
        unknown = Unknown(reason="measurement shapes or dimensions differ")
        return MotionMetrics(
            position=latest,
            velocity=unknown,
            acceleration=unknown,
        )
    if len(observations) < 3:
        return MotionMetrics(
            position=latest,
            velocity=velocity,
            acceleration=Unknown(reason="three observations required"),
        )
    earlier = values[-3]
    previous_velocity = _difference(previous, earlier)
    acceleration = (
        None
        if previous_velocity is None
        else _difference(velocity, previous_velocity)
    )
    if acceleration is None:
        unknown = Unknown(reason="measurement shapes or dimensions differ")
        return MotionMetrics(
            position=latest,
            velocity=unknown,
            acceleration=unknown,
        )
    return MotionMetrics(
        position=latest,
        velocity=velocity,
        acceleration=acceleration,
    )
