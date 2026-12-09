"""Serve a temporary recorded history through the production read API."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend.api import create_app
from backend.event_store import EventStore
from backend.events import EventDraft
from backend.tick import reduce_tick


def main():
    with TemporaryDirectory() as directory:
        db = Path(directory) / "replay.db"
        store = EventStore(db, reduce_tick)
        store.create_project(
            "replay", repo_ref="https://github.com/example/replay",
            goal="Replay test", default_branch="main", state="running",
        )
        history = [
            ("agent.created", "worker", None, {"role": "implement", "status": "running"}),
            ("task.claimed", "worker", "task-a", {}),
            ("agent.status.changed", "worker", None, {"to": "WAITING"}),
            ("run.checkpointed", None, None, {"state": "WAITING"}),
            ("message.recorded", "reviewer", "task-b", {"summary": "テスト結果を確認しました"}),
            ("decision.made", "reviewer", "task-b", {"decision": "承認", "minority_opinion": "要確認"}),
            ("tool.completed", "worker", "task-a", {
                "operation": "memory_lookup", "evidence_refs": ["artifact:memory"],
            }),
            ("verification.completed", "worker", "task-a", {
                "passed": True, "ci_url": "https://github.com/example/replay/actions/runs/1",
            }),
        ]
        for index, (kind, agent, task, payload) in enumerate(history, start=1):
            store.append(EventDraft(
                schema_version=1, project_id="replay", event_id=f"event-{index}",
                timestamp=datetime(2026, 12, 9, tzinfo=UTC) + timedelta(seconds=index),
                type=kind, agent_id=agent, task_id=task, payload=payload, mode="demo", source="test",
            ))
        uvicorn.run(create_app(db), host="127.0.0.1", port=18765)


if __name__ == "__main__":
    main()
