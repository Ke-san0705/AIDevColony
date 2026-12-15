"""Offline, single-project event transfer. No credentials or execution state."""
import json
import os
import sqlite3
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.event_store import EventStore
from backend.events import Event, EventDraft, check_sensitive_fields


class ArchiveError(ValueError):
    def __init__(self, line: int):
        super().__init__(f"イベント {line} 行目を処理できません。形式・版・順序・禁止項目を確認してください。")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _validated(data, project: str, line: int) -> Event:
    event = Event.model_validate(data)
    if event.project_id != project or event.sequence != line:
        raise ValueError("project or sequence mismatch")
    # The payload validator already checks nested keys and values. Apply its
    # credential marker check to free-form envelope strings as well.
    for key, value in event.model_dump(mode="json", exclude={"payload"}).items():
        if isinstance(value, str):
            check_sensitive_fields({"value": value})
            if data[key] != value:
                raise ValueError("noncanonical event field")
    return event


def export_events(store: EventStore, project: str, path: Path) -> int:
    count = 0
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
    try:
        with pending.open("wb") as output, store._transaction() as db:
            if not db.execute("SELECT 1 FROM projects WHERE project_id=?", (project,)).fetchone():
                raise KeyError("unknown project")
            # Do not use the UI's tolerant reader here. Even a trailing unknown
            # event must stop the export instead of silently losing a record.
            rows = db.execute("SELECT * FROM events WHERE project_id=? ORDER BY sequence", (project,))
            for count, row in enumerate(rows, 1):
                try:
                    data = dict(row)
                    data["payload"] = json.loads(data["payload"], object_pairs_hook=_unique)
                    event = _validated(data, project, count)
                    output.write(event.model_dump_json().encode() + b"\n")
                except (ValueError, RecursionError):
                    raise ArchiveError(count) from None
        os.link(pending, path)  # Publish only a complete file, never overwrite.
    finally:
        pending.unlink(missing_ok=True)
    return count


def import_events(store: EventStore, project: str, path: Path) -> int:
    count = 0
    with path.open("rb") as source, store._atomic_write() as db:
        if db.execute("SELECT 1 FROM projects WHERE project_id=?", (project,)).fetchone():
            raise FileExistsError("project already exists")
        store.create_project(project, repo_ref="archive", goal="Event replay",
                             default_branch="archive", state="STOPPED")
        for count, line in enumerate(source, 1):
            try:
                data = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
                event = _validated(data, project, count)
                draft = EventDraft.model_validate(event.model_dump(exclude={"sequence"}))
                store.append(draft)
            except (ValueError, RecursionError, sqlite3.IntegrityError):
                raise ArchiveError(count) from None
    return count
