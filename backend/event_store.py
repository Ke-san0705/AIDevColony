"""SQLite repository for v1 events and project checkpoints."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue, TypeAdapter

from backend.db_version import check_version, initialize, preflight
from backend.events import Event, EventDraft, EventType, NonBlank

_KNOWN = ", ".join("?" for _ in EventType)
_PROJECT_ID = TypeAdapter(NonBlank, config={"hide_input_in_errors": True})
MAX_SEQUENCE = 2**63 - 1

type State = dict[str, JsonValue]
type Reducer = Callable[[State, Event], State]


@dataclass(frozen=True)
class Snapshot:
    project_id: str
    sequence: int
    state: State


class EventStore:
    """Store one deterministic projection of the v1 event stream per database.

    The reducer starts with an empty object and returns JSON object state.
    Keep its semantics stable for existing checkpoints. Persist only state
    derived from approved event data and keep the reducer free of side effects.
    """

    def __init__(self, path: Path, reducer: Reducer, *, read_only: bool = False) -> None:
        self._path = path
        self._reducer = reducer
        self._batch: ContextVar[sqlite3.Connection | None] = ContextVar("event_store_batch", default=None)
        self._read_only = read_only
        preflight(path)
        if not read_only:
            existing = path.is_file() and path.stat().st_size > 0
            with closing(self._connect()) as db:
                initialize(db, path, existing)

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        if self._read_only:
            db = sqlite3.connect(
                f"{self._path.resolve().as_uri()}?mode=ro",
                uri=True, timeout=1, isolation_level=None,
            )
        else:
            db = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        try:
            check_version(db)
        except BaseException:
            db.close()
            raise
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def _atomic_write(self) -> Iterator[sqlite3.Connection]:
        """Group synchronous store operations into one SQLite commit."""
        with self._transaction(write=True) as db:
            token = self._batch.set(db)
            try:
                yield db
            finally:
                self._batch.reset(token)

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        if (db := self._batch.get()) is not None:
            db.execute("SAVEPOINT store_operation")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK TO store_operation")
                raise
            finally:
                db.execute("RELEASE store_operation")
            return
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def create_project(
        self,
        project_id: str,
        *,
        repo_ref: str,
        goal: str,
        default_branch: str,
        state: str,
        policy_id: str | None = None,
    ) -> None:
        project_id = _PROJECT_ID.validate_python(project_id)
        with self._transaction(write=True) as db:
            db.execute(
                """INSERT INTO projects (project_id, repo_ref, goal, default_branch, state, policy_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (project_id, repo_ref, goal, default_branch, state, policy_id),
            )

    def append(self, draft: EventDraft) -> Event:
        """Validate again at the persistence boundary and assign the next cursor."""
        with self._transaction(write=True) as db:
            return self._append(db, draft)

    @staticmethod
    def _append(db: sqlite3.Connection, draft: EventDraft) -> Event:
        draft = EventDraft.model_validate(draft.model_dump())
        sequence = db.execute(
            "SELECT COALESCE(MAX(sequence), 0) FROM events WHERE project_id = ?",
            (draft.project_id,),
        ).fetchone()[0] + 1
        event = Event.model_validate({**draft.model_dump(), "sequence": sequence})
        fields = event.model_dump(mode="json")
        fields["payload"] = json.dumps(fields["payload"], allow_nan=False)
        db.execute(
            """INSERT INTO events (
                   project_id, sequence, event_id, schema_version, timestamp, type,
                   agent_id, task_id, run_id, correlation_id, source, mode, payload
               ) VALUES (
                   :project_id, :sequence, :event_id, :schema_version, :timestamp, :type,
                   :agent_id, :task_id, :run_id, :correlation_id, :source, :mode, :payload
               )""",
            fields,
        )
        return event

    def read(self, project_id: str, *, after: int = 0, limit: int = -1,
             through: int = MAX_SEQUENCE) -> list[Event]:
        """Read events strictly after the project cursor, in sequence order.

        The optional through cursor is inclusive. A limit of -1 reads all matches.
        """
        if type(after) is not int or not 0 <= after <= MAX_SEQUENCE:
            raise ValueError("after must be a nonnegative SQLite integer")
        if type(through) is not int or not 0 <= through <= MAX_SEQUENCE:
            raise ValueError("through must be a nonnegative SQLite integer")
        project_id = _PROJECT_ID.validate_python(project_id)
        with self._transaction() as db:
            return list(self._events(db, project_id, after, limit=limit, through=through))

    @staticmethod
    def _events(
        db: sqlite3.Connection, project_id: str, after: int, *, limit: int = -1,
        through: int = MAX_SEQUENCE,
    ) -> Iterator[Event]:
        rows = db.execute(
            "SELECT * FROM events WHERE project_id = ? AND sequence > ? AND sequence <= ? "
            f"AND (schema_version != 1 OR type IN ({_KNOWN})) ORDER BY sequence LIMIT ?",
            (project_id, after, through, *EventType, limit),
        )
        for row in rows:
            yield EventStore._decode_event(row)

    @staticmethod
    def _decode_event(row: sqlite3.Row) -> Event:
        data = dict(row)
        data["payload"] = json.loads(data["payload"])
        return Event.model_validate(data)

    def _replay(
        self, db: sqlite3.Connection, project_id: str, *, from_checkpoint: bool
    ) -> Snapshot:
        if db.execute(
            "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone() is None:
            raise KeyError("unknown project")

        sequence = 0
        state: State = {}
        if from_checkpoint:
            checkpoint = db.execute(
                """SELECT sequence, state FROM checkpoints WHERE project_id = ?
                   ORDER BY sequence DESC LIMIT 1""",
                (project_id,),
            ).fetchone()
            if checkpoint is not None:
                sequence = checkpoint["sequence"]
                state = json.loads(checkpoint["state"])

        for event in self._events(db, project_id, sequence):
            state = self._reducer(state, event)
            sequence = event.sequence
        return Snapshot(project_id, sequence, state)

    def rebuild(self, project_id: str, *, from_checkpoint: bool = True) -> Snapshot:
        """Reconstruct state at the latest committed cursor using one read snapshot."""
        project_id = _PROJECT_ID.validate_python(project_id)
        with self._transaction() as db:
            return self._replay(db, project_id, from_checkpoint=from_checkpoint)

    def checkpoint(self, project_id: str) -> Snapshot:
        """Persist the reconstructed state together with its last applied cursor."""
        project_id = _PROJECT_ID.validate_python(project_id)
        with self._transaction(write=True) as db:
            snapshot = self._replay(db, project_id, from_checkpoint=True)
            db.execute(
                """INSERT INTO checkpoints (project_id, sequence, state) VALUES (?, ?, ?)
                   ON CONFLICT (project_id, sequence) DO NOTHING""",
                (project_id, snapshot.sequence, json.dumps(snapshot.state, allow_nan=False)),
            )
        return snapshot
