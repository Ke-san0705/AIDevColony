"""Local entry point for one tick on an existing SQLite project."""

import argparse
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from backend.demo import seed_demo
from backend.event_store import EventStore
from backend.live import LIVE_MODE, run_live_sessions
from backend.mock_adapter import DEMO_MODE, DEMO_TASKS
from backend.policy import DEFAULT_POLICY_PATH, load_policy
from backend.tick import reduce_tick, tick


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m backend")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("tick", help="run a single demo tick")
    run.add_argument("--db", type=Path, required=True)
    run.add_argument("--project", required=True)
    run.add_argument("--agent", required=True)
    run.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    seed = commands.add_parser("seed-demo", help="register mock agents and submit a demo task")
    seed.add_argument("--db", type=Path, required=True)
    seed.add_argument("--scenario", choices=DEMO_TASKS, default="coverage")
    seed.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH)
    live = commands.add_parser("live-sessions", help="exercise the isolated Gemini sessions")
    live.add_argument("--db", type=Path, required=True)
    live.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    mode = LIVE_MODE if args.command == "live-sessions" else DEMO_MODE

    try:
        if args.command == "tick" and not args.db.is_file():
            raise FileNotFoundError
        policy = load_policy(args.policy)
        store = EventStore(args.db, reduce_tick)
        if args.command == "seed-demo":
            result = {"mode": DEMO_MODE, "task_id": seed_demo(store, policy, args.scenario)}
        elif args.command == "live-sessions":
            result = run_live_sessions(store, policy)
        else:
            result = asdict(tick(store, args.project, args.agent, policy))
    except (KeyError, ValueError, OSError, sqlite3.Error, RuntimeError) as error:
        print(json.dumps({"mode": mode, "error": type(error).__name__}))
        return 1

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
