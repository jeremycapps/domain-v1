from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

import yaml
from langgraph.checkpoint.sqlite import SqliteSaver

from domain_runtime.protocol.enums import RunStatus
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.ids import RunIdentity
from domain_runtime.protocol.proposals import ResolutionProposal
from domain_runtime.runtime import resume_deterministic, run_deterministic
from domain_runtime.serialization.verify import verify_snapshot_file
from domain_runtime.serialization.yaml import dump_snapshot
from domain_runtime.storage.sqlite import SqliteAdmissionStore

EXIT_CODES = {
    RunStatus.CONVERGED: 0,
    RunStatus.SUSPENDED: 10,
    RunStatus.NON_CONVERGENT: 20,
    RunStatus.FAILED: 30,
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="domain")
    parser.add_argument("--state-dir", default=".domain")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run")
    run.add_argument("process_file")
    run.add_argument("--output")

    resume = commands.add_parser("resume")
    resume.add_argument("run_id")
    resume.add_argument("--resolution", required=True)

    inspect = commands.add_parser("inspect")
    inspect.add_argument("run_id")

    history = commands.add_parser("history")
    history.add_argument("run_id")

    verify = commands.add_parser("verify")
    verify.add_argument("snapshot_file")

    export = commands.add_parser("export")
    export.add_argument("run_id")
    export.add_argument("--output", required=True)
    return parser


def _load_process(path: str | Path) -> tuple[RunIdentity, RunPolicy, dict]:
    value = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    fixture = value["fixture"]
    identity_value = value.get("identity") or {
        "program_id": value["program_id"],
        "process_id": value["process_id"],
        "run_id": str(uuid.uuid4()),
        "branch_id": "root",
    }
    return (
        RunIdentity.model_validate(identity_value),
        RunPolicy.model_validate(value.get("policy", {})),
        fixture,
    )


def _store(state_dir: Path) -> SqliteAdmissionStore:
    state_dir.mkdir(parents=True, exist_ok=True)
    return SqliteAdmissionStore(state_dir / "domain.sqlite3")


def _run(args: argparse.Namespace, state_dir: Path) -> int:
    identity, policy, fixture = _load_process(args.process_file)
    process_dir = state_dir / "processes"
    process_dir.mkdir(parents=True, exist_ok=True)
    process_value = yaml.safe_load(Path(args.process_file).read_text(encoding="utf-8"))
    (process_dir / f"{identity.run_id}.yaml").write_text(
        yaml.safe_dump(process_value, sort_keys=False),
        encoding="utf-8",
        newline="\n",
    )
    store = _store(state_dir)
    checkpoint_path = state_dir / "checkpoints.sqlite3"
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as saver:
        frontier = run_deterministic(
            identity=identity,
            policy=policy,
            fixture=fixture,
            store=store,
            checkpointer=saver,
        )
    snapshot = store.load_snapshot(identity.run_id)
    if snapshot is not None and args.output:
        dump_snapshot(snapshot, args.output)
    print(
        json.dumps(
            {
                "run_id": identity.run_id,
                "status": frontier.status.value,
                "cycle_ordinal": frontier.cycle_ordinal,
                "frontier_hash": frontier.frontier_hash,
                "snapshot_hash": snapshot.snapshot_hash if snapshot else None,
            },
            sort_keys=True,
        )
    )
    return EXIT_CODES.get(frontier.status, 30)


def _resume(args: argparse.Namespace, state_dir: Path) -> int:
    process_path = state_dir / "processes" / f"{args.run_id}.yaml"
    _, _, fixture = _load_process(process_path)
    resolution_value = yaml.safe_load(Path(args.resolution).read_text(encoding="utf-8"))
    resolution = ResolutionProposal.model_validate(resolution_value)
    if resolution.run_id != args.run_id:
        raise ValueError("resolution run ID does not match CLI run ID")
    store = _store(state_dir)
    checkpoint_path = state_dir / "checkpoints.sqlite3"
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as saver:
        frontier = resume_deterministic(
            resolution=resolution,
            fixture=fixture,
            store=store,
            checkpointer=saver,
        )
    snapshot = store.load_snapshot(args.run_id)
    print(
        json.dumps(
            {
                "run_id": args.run_id,
                "status": frontier.status.value,
                "frontier_hash": frontier.frontier_hash,
                "snapshot_hash": snapshot.snapshot_hash if snapshot else None,
            },
            sort_keys=True,
        )
    )
    return EXIT_CODES.get(frontier.status, 30)


def _inspect(args: argparse.Namespace, state_dir: Path) -> int:
    store = _store(state_dir)
    print(json.dumps(store.load_frontier(args.run_id).model_dump(mode="json"), indent=2))
    return 0


def _history(args: argparse.Namespace, state_dir: Path) -> int:
    store = _store(state_dir)
    frontier = store.load_frontier(args.run_id)
    print(
        json.dumps(
            [event.model_dump(mode="json") for event in frontier.events],
            indent=2,
        )
    )
    return 0


def _export(args: argparse.Namespace, state_dir: Path) -> int:
    store = _store(state_dir)
    snapshot = store.load_snapshot(args.run_id)
    if snapshot is None:
        raise ValueError("run has no admitted snapshot")
    dump_snapshot(snapshot, args.output)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    state_dir = Path(args.state_dir)
    try:
        if args.command == "run":
            return _run(args, state_dir)
        if args.command == "inspect":
            return _inspect(args, state_dir)
        if args.command == "history":
            return _history(args, state_dir)
        if args.command == "verify":
            snapshot = verify_snapshot_file(args.snapshot_file)
            print(json.dumps({"valid": True, "snapshot_hash": snapshot.snapshot_hash}))
            return 0
        if args.command == "export":
            return _export(args, state_dir)
        if args.command == "resume":
            return _resume(args, state_dir)
    except (KeyError, ValueError, OSError, yaml.YAMLError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return 30
    return 64
