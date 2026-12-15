"""Local commands for the ADC backend."""

import argparse
import json
import sqlite3
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

from backend.bridge_adapter import BRIDGE_PROVIDERS
from backend.cli_adapter import CLI_PROVIDERS
from backend.demo import IMPLEMENTER, PROJECT, seed_demo
from backend.discovery import (
    AC03_SCENARIO,
    COMPARISON_SCENARIO,
    DiscoveryAdapters,
    run_discovery,
)
from backend.db_version import NewerDatabase
from backend.event_archive import ArchiveError, export_events, import_events
from backend.event_store import EventStore
from backend.live import LIVE_MODE, run_live_sessions
from backend.mock_adapter import DEMO_MODE, DEMO_TASKS
from backend.policy import DEFAULT_POLICY_PATH, load_policy
from backend.state_sync import restore_database, synced_database
from backend.tick import reduce_tick, tick
from backend.worker import (
    DEFAULT_PAUSE_DRAIN_SECONDS,
    DEFAULT_STATE_POLL_SECONDS,
    DEFAULT_STATE_SYNC_SECONDS,
    DEFAULT_TERM_GRACE_SECONDS,
    DEFAULT_WORKER_DB,
    run_worker,
    run_worker_task,
)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m backend")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("tick", help="run a single demo tick")
    run.add_argument("--db", type=Path, help="local database or initial seed for adc-state")
    run.add_argument("--state-remote", help="Git repository URL or path for adc-state")
    run.add_argument("--project", required=True)
    run.add_argument("--agent", required=True)
    run.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    worker = commands.add_parser("worker", help="run the resident demo worker")
    worker.add_argument("--db", type=Path, default=DEFAULT_WORKER_DB)
    worker.add_argument("--project", default=PROJECT)
    worker.add_argument("--agent", default=IMPLEMENTER)
    worker.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    worker.add_argument(
        "--state-poll-seconds", type=float, default=DEFAULT_STATE_POLL_SECONDS,
        help="interval for checking organization state (default: %(default)s)",
    )
    worker.add_argument(
        "--term-grace-seconds", type=float, default=DEFAULT_TERM_GRACE_SECONDS,
        help="grace period after SIGTERM before SIGKILL (default: %(default)s)",
    )
    worker.add_argument(
        "--pause-drain-seconds", type=float, default=DEFAULT_PAUSE_DRAIN_SECONDS,
        help="time for admitted work to finish on pause (default: %(default)s)",
    )
    worker.add_argument("--state-remote", help="Git repository URL or path for adc-state")
    worker.add_argument("--state-tip", help="initial full adc-state SHA, or 'absent' for a new branch")
    worker.add_argument(
        "--state-sync-seconds", type=float, default=DEFAULT_STATE_SYNC_SECONDS,
        help="minimum interval between publish attempts (default: %(default)s)",
    )
    restore = commands.add_parser("restore-state", help="restore adc-state to a fresh worker database")
    restore.add_argument("--db", type=Path, default=DEFAULT_WORKER_DB)
    restore.add_argument("--state-remote", required=True)
    child = commands.add_parser("worker-task")
    child.add_argument("--db", type=Path, required=True)
    child.add_argument("--project", required=True)
    child.add_argument("--policy", type=Path, required=True)
    child.add_argument("request")
    seed = commands.add_parser("seed-demo", help="register mock agents and submit a demo task")
    seed.add_argument("--db", type=Path, required=True)
    seed.add_argument("--scenario", choices=DEMO_TASKS, default="coverage")
    seed.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    live = commands.add_parser("live-sessions", help="exercise the isolated Gemini sessions")
    live.add_argument("--db", type=Path, required=True)
    live.add_argument("--policy", type=Path, required=True)
    discover = commands.add_parser("live-discover", help="discover and repair the local demo fixture")
    discover.add_argument("--db", type=Path, required=True)
    discover.add_argument("--policy", type=Path, required=True)
    discover.add_argument("--scenario", choices=("default", AC03_SCENARIO, COMPARISON_SCENARIO), default="default")
    for role in ("planner", "implementer", "reviewer"):
        choices = ("gemini", *BRIDGE_PROVIDERS) + (CLI_PROVIDERS if role == "reviewer" else ())
        discover.add_argument(f"--{role}-adapter", choices=choices, help=f"provider for the fixture {role}")
    discover.add_argument("--providers", type=Path, help="fixture role assignments (TOML)")
    discover.add_argument("--bridge-dir", type=Path, help="queue directory (default: bridge beside --db)")
    discover.add_argument("--delivery-id", help="stable run identifier to reuse on redelivery")
    discover.add_argument("--evidence", type=Path, required=True, help="new directory for the fixture Git history")
    serve = commands.add_parser("serve", help="serve the local read-only API")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--bridge-dir", type=Path, help="queue directory (default: bridge beside --db)")
    serve.add_argument("--port", type=int, default=8765)
    for action in ("export-events", "import-events"):
        archive = commands.add_parser(action, help="transfer one project event history as JSONL")
        archive.add_argument("--db", type=Path, required=True)
        archive.add_argument("--project", required=True)
        archive.add_argument("--file", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "tick" and args.db is None and args.state_remote is None:
        run.error("--db is required unless --state-remote is set")
    if args.command == "worker" and args.state_tip is not None and args.state_remote is None:
        worker.error("--state-tip requires --state-remote")
    if args.command == "serve":
        if not 1 <= args.port <= 65535:
            serve.error("--port must be between 1 and 65535")
        import uvicorn

        from backend.api import create_app

        try:
            app = create_app(args.db, args.bridge_dir)
        except NewerDatabase as error:
            print(str(error), file=sys.stderr)
            return 1
        uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
        return 0

    mode = LIVE_MODE if args.command in {"live-sessions", "live-discover"} else DEMO_MODE

    exit_code = 0
    try:
        remote = args.state_remote if args.command == "tick" else None
        if args.command == "tick" and remote is None and not args.db.is_file():
            raise FileNotFoundError
        if args.command == "restore-state":
            print(json.dumps({"state_tip": restore_database(args.state_remote, args.db)}))
            return 0
        if args.command in {"export-events", "import-events"}:
            exporting = args.command == "export-events"
            store = EventStore(args.db, reduce_tick, read_only=exporting)
            transfer = export_events if exporting else import_events
            print(json.dumps({"events": transfer(store, args.project, args.file)}))
            return 0
        policy = load_policy(args.policy)
        if args.command == "worker":
            run_worker(
                args.db, args.project, args.agent, policy, args.policy,
                state_poll=args.state_poll_seconds, term_grace=args.term_grace_seconds,
                pause_drain=args.pause_drain_seconds, state_remote=args.state_remote,
                state_tip=args.state_tip, state_sync_interval=args.state_sync_seconds,
            )
            return 0
        database = synced_database(remote, args.db) if remote is not None else nullcontext(args.db)
        with database as path:
            store = EventStore(path, reduce_tick)
            if args.command == "seed-demo":
                result = {"mode": DEMO_MODE, "task_id": seed_demo(store, policy, args.scenario)}
            elif args.command == "worker-task":
                result = run_worker_task(store, args.project, policy, args.request)
            elif args.command == "live-sessions":
                result = run_live_sessions(store, policy)
            elif args.command == "live-discover":
                result = run_discovery(
                    store, policy, args.evidence, delivery_id=args.delivery_id, scenario=args.scenario,
                    adapters=DiscoveryAdapters.load(
                        args.providers, args.bridge_dir, planner=args.planner_adapter,
                        implementer=args.implementer_adapter, reviewer=args.reviewer_adapter,
                    ),
                )
                exit_code = int("status" in result or len(result["completed"]) != result["discovered"])
            else:
                result = asdict(tick(store, args.project, args.agent, policy))
    except (NewerDatabase, ArchiveError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (KeyError, ValueError, OSError, sqlite3.Error, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"mode": mode, "error": type(error).__name__}),
              file=sys.stderr if args.command == "worker-task" else sys.stdout)
        return 1

    print(json.dumps(result))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
