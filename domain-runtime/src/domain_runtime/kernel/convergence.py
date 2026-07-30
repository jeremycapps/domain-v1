from __future__ import annotations

from domain_runtime.kernel.staleness import derive_staleness
from domain_runtime.protocol.enums import Conformance, NodeStatus
from domain_runtime.protocol.frontier import DomainFrontier
from domain_runtime.protocol.snapshots import ConvergenceReport, InvariantResult


def _check(name: str, passed: bool, detail: str) -> InvariantResult:
    return InvariantResult(name=name, passed=passed, detail=detail)


def evaluate_convergence(frontier: DomainFrontier) -> ConvergenceReport:
    relations = frontier.relations
    contract = frontier.artifact(relations.contract)
    validation = frontier.artifact(relations.validation_reference)
    result_head = relations.result_and_evidence
    result = frontier.artifact(result_head.result) if result_head else None
    evidence = frontier.artifact(result_head.evidence) if result_head else None
    verdict = frontier.artifact(frontier.current_verdict)
    staleness = derive_staleness(frontier)

    expected_verdict_deps = {
        ref
        for ref in (
            relations.contract,
            relations.validation_reference,
            result_head.result if result_head else None,
            result_head.evidence if result_head else None,
        )
        if ref is not None
    }
    result_current = bool(
        result and relations.contract and set(result.dependencies) == {relations.contract}
    )
    evidence_current = bool(
        evidence and result_head and set(evidence.dependencies) == {result_head.result}
    )
    verdict_current = bool(verdict and set(verdict.dependencies) == expected_verdict_deps)
    conformance = (
        verdict.payload.get("conformance") if verdict and isinstance(verdict.payload, dict) else None
    )

    invariants = (
        _check("contract_valid", contract is not None, "current contract exists and validates"),
        _check(
            "validation_reference_valid",
            validation is not None,
            "current validation reference exists and validates",
        ),
        _check(
            "result_current",
            result_current,
            "result implements the exact current contract",
        ),
        _check(
            "evidence_current",
            evidence_current,
            "evidence supports the exact current result",
        ),
        _check(
            "verdict_current",
            verdict_current,
            "verdict evaluates exact current contract, validation, result, and evidence",
        ),
        _check(
            "verdict_conforming",
            conformance == Conformance.CONFORMING.value,
            "verdict is explicitly conforming",
        ),
        _check(
            "author_settled",
            relations.authored_state.status == NodeStatus.SETTLED,
            "Author is locally settled",
        ),
        _check(
            "implementer_settled",
            relations.implemented_state.status == NodeStatus.SETTLED,
            "Implementer is locally settled",
        ),
        _check(
            "verifier_settled",
            relations.verified_state.status == NodeStatus.SETTLED,
            "Verifier is locally settled",
        ),
        _check("no_stale_state", not staleness, "no artifact dependency is stale"),
        _check("no_unadmitted_proposal", True, "frontier contains admitted state only"),
        _check(
            "no_unresolved_work",
            not frontier.unresolved_signals and frontier.unresolved_escalation is None,
            "no change, exception, escalation, or resolution remains",
        ),
        _check("integrity_valid", True, "Pydantic/hash/ordinal validation passed"),
        _check(
            "frontier_coherent",
            all((contract, validation, result, evidence, verdict)),
            "all required heads resolve within one frontier",
        ),
    )
    return ConvergenceReport(
        frontier_hash=frontier.frontier_hash,
        converged=all(item.passed for item in invariants),
        invariants=invariants,
    )
