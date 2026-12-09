"""Collect and compare AC-05 evidence from two live-discover deliveries."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from backend.discovery import PROJECT, ROOT, git


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def snapshot(db, evidence):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        events = connection.execute(
            """SELECT project_id, sequence, event_id, type, mode, correlation_id,
                      agent_id, task_id, run_id, payload
               FROM events ORDER BY project_id, sequence"""
        ).fetchall()

    def records(kind):
        return [
            {**dict(event), "payload": json.loads(event["payload"])}
            for event in events if event["type"] == kind
        ]

    return {
        "events": [[row["project_id"], row["sequence"], row["event_id"], row["type"]] for row in events],
        "refs": git(evidence, "for-each-ref", "--sort=refname",
                    "--format=%(refname) %(objectname)").splitlines(),
        "commits": git(evidence, "rev-list", "--all").splitlines(),
        "integrations": records("integration.completed"),
        "provider_calls": records("tool.completed"),
    }


def deliver(command, log):
    result = subprocess.run(
        command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    try:
        summary = json.loads(result.stdout)
    except ValueError:
        summary = None
    if not isinstance(summary, dict):
        summary = None
    write_json(log, {"exit_code": result.returncode, "summary": summary})
    return result.returncode, summary or {}


def validate(directory, policy, delivery_id, report):
    db = directory / "run.db"
    evidence = directory / "fixture"
    command = [
        sys.executable, "-m", "backend", "live-discover", "--db", str(db),
        "--policy", str(policy), "--evidence", str(evidence), "--delivery-id", delivery_id,
    ]
    first_code, first = deliver(command, directory / "initial.json")
    completed = first.get("completed")
    head_sha = first.get("head_sha")
    if (
        first_code != 0 or first.get("mode") != "live" or first.get("correlation_id") != delivery_id
        or "status" in first or not isinstance(completed, list) or not completed
        or not all(isinstance(task, str) for task in completed)
        or len(set(completed)) != len(completed) or len(completed) != first.get("discovered")
        or not isinstance(head_sha, str)
    ):
        return "NOT_RUN", "No successful live discovery with completed tasks"

    before = snapshot(db, evidence)
    write_json(directory / "before.json", before)
    approved = {
        event["task_id"] for event in before["integrations"]
        if event["project_id"] == PROJECT and event["mode"] == "live"
        and event["correlation_id"] == delivery_id
        and event["payload"].get("decision") == "approved"
        and event["payload"].get("head_sha") in before["commits"]
    }
    if (
        not before["provider_calls"]
        or not all(
            event["project_id"] == PROJECT and event["mode"] == "live"
            and event["correlation_id"] == delivery_id
            and event["payload"].get("provider") == "gemini"
            and event["payload"].get("model")
            and isinstance(event["payload"].get("usage"), dict)
            for event in before["provider_calls"]
        )
        or approved != set(completed)
        or f"refs/heads/main {head_sha}" not in before["refs"]
        or head_sha not in before["commits"]
    ):
        return "NOT_RUN", "Initial run lacks Gemini usage or approved Git integration evidence"

    replay_code, replay = deliver(command, directory / "redelivery.json")
    after = snapshot(db, evidence)
    write_json(directory / "after.json", after)
    report["matching"] = {name: before[name] == after[name] for name in before}
    report["matching"]["summary"] = first == replay
    report["counts"] = {name: [len(before[name]), len(after[name])] for name in before}
    if not all(report["matching"][name] for name in before):
        return "FAIL", "Redelivery changed the recorded effects"
    if replay_code != 0 or not replay:
        return "NOT_RUN", "Redelivery did not return a usable summary"
    if not report["matching"]["summary"]:
        return "FAIL", "Redelivery returned a different summary"
    return "PASS", "Redelivery returned the saved summary with identical evidence"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True, help="live-discover policy")
    parser.add_argument("--output", type=Path, required=True, help="new evidence directory")
    args = parser.parse_args()
    if not args.policy.is_file():
        parser.error("--policy must point to an existing file")
    directory = args.output.resolve()
    try:
        directory.mkdir(mode=0o700)
    except OSError as error:
        parser.error(str(error))

    delivery_id = f"p7-02-{uuid4()}"
    report = {
        "correlation_id": delivery_id,
        "started_at_utc": datetime.now(UTC).isoformat(),
    }
    try:
        report["adc_commit"] = git(ROOT, "rev-parse", "HEAD")
        if not os.environ.get("GEMINI_API_KEY", "").strip():
            status, reason = "NOT_RUN", "GEMINI_API_KEY is unset or empty"
        else:
            status, reason = validate(directory, args.policy.resolve(), delivery_id, report)
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        status, reason = "NOT_RUN", f"Could not collect evidence ({type(error).__name__})"

    report.update(status=status, reason=reason)
    write_json(directory / "result.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return {"PASS": 0, "FAIL": 1, "NOT_RUN": 2}[status]


if __name__ == "__main__":
    raise SystemExit(main())
