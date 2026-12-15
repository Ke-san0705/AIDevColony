"""SQLite queries for the read API, including evidence present only in events."""

import json
from enum import Enum
from pathlib import Path

from backend.event_store import EventStore
from backend.events import EventType
from backend.tick import reduce_tick


class Entity(Enum):
    AGENT = ("agents", "agent_id", ("capabilities", "active_roles"))
    TASK = ("tasks", "task_id", ("dependencies", "criteria", "lease"))
    RUN = ("runs", "run_id", ())


class AmbiguousEntity(LookupError):
    """The same entity ID exists in multiple projects."""


class ReadRepository:
    def __init__(self, path: Path) -> None:
        self.store = EventStore(path.resolve(), reduce_tick, read_only=True)

    def check_ready(self) -> None:
        with self.store._transaction() as db:
            for table in (
                "projects", "agents", "tasks", "runs", "events", "checkpoints",
                "policies", "execution_reservations",
            ):
                db.execute(f"SELECT * FROM {table} LIMIT 0")

    def projects(self) -> list[dict]:
        with self.store._transaction() as db:
            return [dict(row) for row in db.execute("SELECT * FROM projects ORDER BY project_id")]

    def require_project(self, project_id: str) -> None:
        with self.store._transaction() as db:
            if db.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone() is None:
                raise KeyError("unknown project")

    def entity(self, entity: Entity, entity_id: str, project_id: str | None) -> dict:
        table, column, json_fields = entity.value
        scope = " AND project_id = ?" if project_id is not None else ""
        params = (entity_id, project_id) if project_id is not None else (entity_id,)
        with self.store._transaction() as db:
            records = db.execute(f"SELECT * FROM {table} WHERE {column} = ?" + scope, params)
            rows = {row["project_id"]: dict(row) for row in records}
            evidence = list(db.execute(
                f"SELECT * FROM events WHERE {column} = ?" + scope + " ORDER BY project_id, sequence",
                params,
            ))
            evidence = [row for row in evidence if row["schema_version"] != 1 or row["type"] in EventType]
            projects = rows.keys() | {row["project_id"] for row in evidence}
            if not projects:
                raise KeyError("unknown entity")
            if len(projects) > 1:
                raise AmbiguousEntity
            project = next(iter(projects))

            record = rows.get(project)
            if record is not None:
                for name in json_fields:
                    if record[name] is not None:
                        record[name] = json.loads(record[name])

            return {
                "project_id": project, column: entity_id, "record": record,
                "events": [self.store._decode_event(row) for row in evidence],
            }

    def budget(self, project_id: str, utc_day: str) -> dict:
        with self.store._transaction() as db:
            project = db.execute(
                """SELECT policies.limits, policies.consumption FROM projects
                   LEFT JOIN policies USING (policy_id) WHERE project_id = ?""",
                (project_id,),
            ).fetchone()
            if project is None:
                raise KeyError("unknown project")
            calls, active = db.execute(
                """SELECT COALESCE(SUM(CASE WHEN utc_day = ? THEN provider_calls ELSE 0 END), 0),
                          COALESCE(SUM(active), 0)
                   FROM execution_reservations WHERE project_id = ?""",
                (utc_day, project_id),
            ).fetchone()
            return {
                "project_id": project_id,
                "utc_day": utc_day,
                "provider_calls_reserved": calls,
                "active_runs": active,
                "limits": json.loads(project["limits"]) if project["limits"] is not None else None,
                "consumption": (
                    json.loads(project["consumption"]) if project["consumption"] is not None else None
                ),
            }
