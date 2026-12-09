"""Stage CLI-produced histories in a disposable store for AC-09."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend.api import create_app
from backend.event_store import EventStore
from backend.events import EventDraft
from backend.read_repository import ReadRepository
from backend.tick import reduce_tick


def cli(*args):
    subprocess.run([sys.executable, "-m", "backend", *args], check=True)


def main():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "ac09.db"
        recording = os.environ.get("ADC_LIVE_DB")
        if recording:
            project_id = "local-discovery"
            repository = ReadRepository(Path(recording))
            project = next(row for row in repository.projects() if row["project_id"] == project_id)
            events = repository.store.read(project_id)
            operations = {
                event.payload.get("operation") for event in events
                if event.type == "tool.completed" and event.source == "discovery"
                and event.payload.get("provider") == "gemini"
            }
            if (
                any(event.mode != "live" or event.source in {"test", "mock_adapter"} for event in events)
                or not {"propose", "implement", "review"} <= operations
                or not any(event.type == "integration.completed"
                           and event.payload.get("decision") == "approved"
                           and event.payload.get("simulation") is not True for event in events)
                or [event.sequence for event in events] != list(range(1, len(events) + 1))
            ):
                raise ValueError("ADC_LIVE_DB must contain a completed live-discover history")

            store = EventStore(path, reduce_tick)
            store.create_project(project_id, repo_ref=project["repo_ref"], goal=project["goal"],
                                 default_branch=project["default_branch"], state=project["state"])

            def append(batch):
                with store._atomic_write():
                    for event in batch:
                        stored = store.append(EventDraft(**event.model_dump(exclude={"sequence"})))
                        if stored != event:
                            raise ValueError("Copied event differs from live recording")

            split = len(events) // 2
            append(events[:split])

            def advance():
                if not store.read(project_id, after=split):
                    append(events[split:])
        else:
            cli("seed-demo", "--db", str(path), "--scenario", "bug")

            def advance():
                cli("tick", "--db", str(path), "--project", "local-demo", "--agent", "demo-implementer")

        app = create_app(path)

        @app.post("/_test/advance")
        def advance_history():
            advance()
            return {"ok": True}

        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=18765, proxy_headers=False, http="h11",
        ))

        @app.post("/_test/disconnect")
        async def disconnect():
            streams = [
                connection for connection in server.server_state.connections
                if connection.scope and connection.scope["path"].endswith("/events/stream")
            ]
            for connection in streams:
                connection.transport.abort()
            return {"closed": len(streams)}

        server.run()


if __name__ == "__main__":
    main()
