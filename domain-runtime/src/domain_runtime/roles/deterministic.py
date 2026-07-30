from __future__ import annotations

from decimal import Decimal
from typing import Any

from domain_runtime.protocol.artifacts import ArtifactKind, VersionedArtifact
from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.enums import Conformance, NodeStatus, RoleName, Signal
from domain_runtime.protocol.events import ProposedEvent
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.protocol.relations import Escalation, NodeState
from domain_runtime.roles.base import RoleContext


def _identity(
    frontier: DomainFrontier, role: RoleName, operation: str, payload: object
) -> str:
    return content_hash(
        {
            "run_id": frontier.identity.run_id,
            "role": role,
            "base_frontier_hash": frontier.frontier_hash,
            "operation": operation,
            "input": payload,
        }
    )


def _proposal(
    frontier: DomainFrontier,
    role: RoleName,
    artifacts: tuple[VersionedArtifact, ...],
    read: tuple = (),
    signal: Signal = Signal.NEXT,
    event_payload: dict | None = None,
) -> RoleProposal:
    operation = f"{role.value}_deterministic"
    key = _identity(frontier, role, operation, tuple(item.ref for item in artifacts))
    node = NodeState(
        role=role,
        status=NodeStatus.SETTLED,
        input_frontier_hash=frontier.frontier_hash,
        versions_read=read,
        versions_written=tuple(item.ref for item in artifacts),
        signal=signal,
    )
    return RoleProposal(
        proposal_id=f"{role.value}:{key[:24]}",
        idempotency_key=key,
        run_id=frontier.identity.run_id,
        role=role,
        base_frontier_hash=frontier.frontier_hash,
        proposed_cycle=frontier.cycle_ordinal + 1,
        role_local_ordinal=0,
        artifacts=artifacts,
        node_state=node,
        events=(
            ProposedEvent(
                event_id=f"{role.value}:{key[:24]}:event:0",
                role=role,
                signal=signal,
                role_local_ordinal=0,
                payload=event_payload or {},
            ),
        ),
    )


def _escalation_proposal(
    frontier: DomainFrontier, role: RoleName, reason: str
) -> RoleProposal:
    key = _identity(frontier, role, "escalate", {"reason": reason})
    escalation = Escalation(
        escalation_id=f"{role.value}:{key[:24]}:escalation",
        origin=role,
        reason=reason,
        frontier_hash=frontier.frontier_hash,
        missing="external_resolution",
        allowed_resolution_schema={
            "type": "object",
            "required": ["approved"],
            "properties": {"approved": {"type": "boolean"}},
        },
        reactivate_role=role,
    )
    node = NodeState(
        role=role,
        status=NodeStatus.ESCALATED,
        input_frontier_hash=frontier.frontier_hash,
        pending_reason=reason,
        signal=Signal.ESCALATION,
        escalation=escalation,
    )
    return RoleProposal(
        proposal_id=f"{role.value}:{key[:24]}",
        idempotency_key=key,
        run_id=frontier.identity.run_id,
        role=role,
        base_frontier_hash=frontier.frontier_hash,
        proposed_cycle=frontier.cycle_ordinal + 1,
        role_local_ordinal=0,
        artifacts=(),
        node_state=node,
        events=(
            ProposedEvent(
                event_id=f"{role.value}:{key[:24]}:event:0",
                role=role,
                signal=Signal.ESCALATION,
                role_local_ordinal=0,
                payload={"reason": reason},
            ),
        ),
    )


def _should_escalate(context: RoleContext, role: RoleName) -> bool:
    return (
        context.fixture.get("escalate_role") == role.value
        and role.value not in context.fixture.get("_resolved_roles", ())
    )


def _latest_version(frontier: DomainFrontier, object_id: str) -> int:
    return max(
        (
            artifact.ref.version
            for artifact in frontier.objects
            if artifact.ref.object_id == object_id
        ),
        default=0,
    )


def _versioned_fixture_value(
    fixture: dict, plural_key: str, fallback_key: str, version: int
) -> Any:
    values = fixture.get(plural_key)
    if isinstance(values, list) and values:
        return values[min(version - 1, len(values) - 1)]
    return fixture[fallback_key]


def _criterion_matches(criterion: dict[str, Any], actual: Any) -> bool:
    if criterion.get("operation") != "exact_match":
        return False
    expected = criterion.get("expected")
    tolerance = criterion.get("tolerance")
    if tolerance is None:
        return bool(actual == expected)
    if not (
        isinstance(actual, Decimal)
        and isinstance(expected, Decimal)
        and isinstance(tolerance, Decimal)
        and tolerance >= 0
    ):
        return False
    return abs(actual - expected) <= tolerance


class DeterministicAuthor:
    role = RoleName.AUTHOR

    def propose(self, frontier: DomainFrontier, context: RoleContext) -> RoleProposal:
        if _should_escalate(context, self.role):
            return _escalation_proposal(frontier, self.role, "author requires external authority")
        fixture = context.fixture
        cycle = frontier.cycle_ordinal + 1
        contract_version = _latest_version(frontier, fixture["object_ids"]["contract"]) + 1
        validation_version = (
            _latest_version(frontier, fixture["object_ids"]["validation_reference"]) + 1
        )
        contract = VersionedArtifact.create(
            object_id=fixture["object_ids"]["contract"],
            kind=ArtifactKind.CONTRACT,
            version=contract_version,
            producing_role=self.role,
            producing_cycle=cycle,
            payload=_versioned_fixture_value(
                fixture, "authored_targets", "authored_target", contract_version
            ),
        )
        validation = VersionedArtifact.create(
            object_id=fixture["object_ids"]["validation_reference"],
            kind=ArtifactKind.VALIDATION_REFERENCE,
            version=validation_version,
            producing_role=self.role,
            producing_cycle=cycle,
            payload=_versioned_fixture_value(
                fixture,
                "authored_acceptance_versions",
                "authored_acceptance",
                validation_version,
            ),
        )
        mode = fixture.get("author_revision_mode", "both")
        artifacts: tuple[VersionedArtifact, ...]
        if frontier.relations.contract is None or frontier.relations.validation_reference is None:
            artifacts = (contract, validation)
        elif mode == "contract_only":
            artifacts = (contract,)
        elif mode == "validation_only":
            artifacts = (validation,)
        else:
            artifacts = (contract, validation)
        return _proposal(frontier, self.role, artifacts)

    prepare_proposal = propose


class DeterministicImplementer:
    role = RoleName.IMPLEMENTER

    def propose(self, frontier: DomainFrontier, context: RoleContext) -> RoleProposal:
        if _should_escalate(context, self.role):
            return _escalation_proposal(
                frontier, self.role, "implementer requires external capability"
            )
        contract = frontier.relations.contract
        if contract is None:
            raise ValueError("Implementer requires current contract")
        fixture = context.fixture
        if (
            fixture.get("request_contract_change") is True
            and contract.version == 1
            and frontier.relations.result_and_evidence is None
        ):
            return _proposal(
                frontier,
                self.role,
                (),
                read=(contract,),
                signal=Signal.CHANGE,
                event_payload={
                    "target_object_id": contract.object_id,
                    "reason": "deterministic fixture requests authored revision",
                },
            )
        cycle = frontier.cycle_ordinal + 1
        result_version = _latest_version(frontier, fixture["object_ids"]["result"]) + 1
        evidence_version = _latest_version(frontier, fixture["object_ids"]["evidence"]) + 1
        result = VersionedArtifact.create(
            object_id=fixture["object_ids"]["result"],
            kind=ArtifactKind.RESULT,
            version=result_version,
            producing_role=self.role,
            producing_cycle=cycle,
            dependencies=(contract,),
            payload=_versioned_fixture_value(
                fixture, "result_versions", "expected_result", result_version
            ),
        )
        evidence = VersionedArtifact.create(
            object_id=fixture["object_ids"]["evidence"],
            kind=ArtifactKind.EVIDENCE,
            version=evidence_version,
            producing_role=self.role,
            producing_cycle=cycle,
            dependencies=(result.ref,),
            payload=_versioned_fixture_value(
                fixture, "evidence_versions", "expected_evidence", evidence_version
            ),
        )
        return _proposal(frontier, self.role, (result, evidence), read=(contract,))

    prepare_proposal = propose


class DeterministicVerifier:
    role = RoleName.VERIFIER

    def propose(self, frontier: DomainFrontier, context: RoleContext) -> RoleProposal:
        if _should_escalate(context, self.role):
            return _escalation_proposal(
                frontier, self.role, "verifier requires additional evidence"
            )
        relations = frontier.relations
        if (
            relations.contract is None
            or relations.validation_reference is None
            or relations.result_and_evidence is None
        ):
            raise ValueError("Verifier requires current authored and implemented state")
        fixture = context.fixture
        result = frontier.artifact(relations.result_and_evidence.result)
        evidence = frontier.artifact(relations.result_and_evidence.evidence)
        validation = frontier.artifact(relations.validation_reference)
        if result is None or evidence is None or validation is None:
            raise ValueError("Verifier dependencies must resolve")
        if (
            fixture.get("request_validation_change") is True
            and relations.validation_reference.version == 1
            and frontier.current_verdict is None
        ):
            return _proposal(
                frontier,
                self.role,
                (),
                read=(
                    relations.contract,
                    relations.validation_reference,
                    result.ref,
                    evidence.ref,
                ),
                signal=Signal.CHANGE,
                event_payload={
                    "target_object_id": relations.validation_reference.object_id,
                    "reason": "deterministic fixture requests validation revision",
                },
            )
        criterion = validation.payload["criteria"][0]
        actual = result.payload["statement"]
        criterion_passed = _criterion_matches(criterion, actual)
        evidence_ok = evidence.dependencies == (result.ref,)
        conforming = criterion_passed and evidence_ok
        payload = {
            "conformance": (
                Conformance.CONFORMING.value
                if conforming
                else Conformance.NONCONFORMING.value
            ),
            "evidence_sufficiency": "sufficient" if evidence_ok else "insufficient",
            "criteria_outcomes": [
                {"criterion_id": "statement_exact", "passed": criterion_passed},
                {"criterion_id": "evidence_binds_result", "passed": evidence_ok},
            ],
            "repair_targets": [] if conforming else ["result"],
            "meaning_change_required": False,
        }
        cycle = frontier.cycle_ordinal + 1
        verdict_version = _latest_version(frontier, fixture["object_ids"]["verdict"]) + 1
        verdict = VersionedArtifact.create(
            object_id=fixture["object_ids"]["verdict"],
            kind=ArtifactKind.VERDICT,
            version=verdict_version,
            producing_role=self.role,
            producing_cycle=cycle,
            dependencies=(
                relations.contract,
                relations.validation_reference,
                result.ref,
                evidence.ref,
            ),
            payload=payload,
        )
        signal = Signal.NEXT if conforming else Signal.EXCEPTION
        return _proposal(
            frontier,
            self.role,
            (verdict,),
            read=verdict.dependencies,
            signal=signal,
            event_payload={} if conforming else {"repair_target": "result"},
        )

    prepare_proposal = propose
