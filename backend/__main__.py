"""Local entry point for one tick on an existing SQLite project."""

import argparse
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from backend.event_store import EventStore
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
    args = parser.parse_args()

    try:
        if not args.db.is_file():
            raise FileNotFoundError
        policy = load_policy(args.policy)
        summary = tick(EventStore(args.db, reduce_tick), args.project, args.agent, policy)
    except (KeyError, ValueError, OSError, sqlite3.Error, RuntimeError) as error:
        print(json.dumps({"error": type(error).__name__}))
        return 1

    print(json.dumps(asdict(summary)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
