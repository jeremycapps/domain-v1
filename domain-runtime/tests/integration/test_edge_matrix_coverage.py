from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_required_edge_matrix_declares_exactly_ec001_through_ec050() -> None:
    matrix = yaml.safe_load(
        (ROOT / "tests" / "fixtures" / "edge-case-matrix.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert matrix["cases"] == [f"EC-{index:03d}" for index in range(1, 51)]
    assert set(matrix["coverage"]) == set(matrix["cases"])
    assert all(matrix["coverage"][case] for case in matrix["cases"])


def test_all_edge_matrix_nodes_exist_in_pytest_collection() -> None:
    matrix = yaml.safe_load(
        (ROOT / "tests" / "fixtures" / "edge-case-matrix.yaml").read_text(
            encoding="utf-8"
        )
    )
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    node_ids = {line for line in collected if line.startswith("tests/")}
    declared = {
        node_id
        for case_nodes in matrix["coverage"].values()
        for node_id in case_nodes
    }
    assert declared <= node_ids
