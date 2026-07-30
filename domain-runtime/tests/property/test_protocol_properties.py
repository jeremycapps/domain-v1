from __future__ import annotations

from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from domain_runtime.protocol.canonical import content_hash
from domain_runtime.protocol.snapshots import ConvergenceSnapshot


@given(st.dictionaries(st.text(min_size=1), st.integers(), max_size=20))
@settings(max_examples=100, derandomize=True)
def test_map_insertion_order_never_changes_hash(value: dict[str, int]) -> None:
    assert content_hash(value) == content_hash(dict(reversed(tuple(value.items()))))


@given(st.integers(min_value=0, max_value=10_000), st.text())
@settings(max_examples=100, derandomize=True)
def test_semantic_payload_change_changes_hash(number: int, text: str) -> None:
    base = {"number": number, "text": text}
    changed = {"number": number + 1, "text": text}
    assert content_hash(base) != content_hash(changed)


def test_any_snapshot_component_tamper_is_rejected(direct_process) -> None:
    from tests.conftest import run_process

    _, _, store = run_process("deterministic-process.yaml")
    snapshot = store.load_snapshot(direct_process["identity"]["run_id"])
    assert snapshot is not None
    fields = (
        ("identity", "run_id"),
        ("objects", 0),
        ("events", 0),
        ("relations", "contract"),
        ("convergence_report", "converged"),
    )
    for container, key in fields:
        data = snapshot.model_dump(mode="json")
        if container == "identity":
            data[container][key] = "tampered"
        elif container == "objects":
            data[container][key]["payload"] = {"tampered": True}
        elif container == "events":
            data[container][key]["payload"] = {"tampered": True}
        elif container == "relations":
            data[container][key]["version"] += 1
        else:
            data[container][key] = False
        with pytest_raises_validation():
            ConvergenceSnapshot.model_validate(data)


class pytest_raises_validation:
    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        return bool(exception_type and issubclass(exception_type, ValidationError))
