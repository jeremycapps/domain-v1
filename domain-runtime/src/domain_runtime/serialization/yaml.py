from __future__ import annotations

from pathlib import Path

import yaml

from domain_runtime.protocol.snapshots import ConvergenceSnapshot


def dump_snapshot(snapshot: ConvergenceSnapshot, path: str | Path) -> None:
    Path(path).write_text(
        yaml.safe_dump(
            snapshot.model_dump(mode="json"),
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
        newline="\n",
    )


def load_snapshot(path: str | Path) -> ConvergenceSnapshot:
    value = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return ConvergenceSnapshot.model_validate(value)
