import json
import sqlite3
import tomllib
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.api import create_app
from backend.db_version import NewerDatabase
from backend.discovery import DiscoveryAdapters
from backend.event_archive import ArchiveError, export_events, import_events
from backend.event_store import EventStore
from backend.events import EventDraft
from backend.policy import DEFAULT_POLICY_PATH, load_policy
from backend.tick import reduce_tick
from backend.wizard import Wizard


def test_settings_migrate_once_and_keep_values(tmp_path, caplog):
    wizard = Wizard(tmp_path / "demo.db")
    wizard.path.parent.mkdir()
    raw = b'{"reviewer":"codex-cli","later":42}'
    wizard.path.write_bytes(raw)
    assert wizard.saved() == "codex-cli"
    assert wizard.saved() == "codex-cli"
    assert json.loads(wizard.path.read_bytes()) == {**json.loads(raw), "config_version": 1}
    backup, = wizard.path.parent.glob("wizard.json.*.bak")
    assert backup.read_bytes() == raw
    assert "未知" in caplog.text
    caplog.clear()
    path = tmp_path / "providers.toml"
    raw = b'config_version = 0\nreviewer = "codex-cli"\n[future]\na = 1\n'
    path.write_bytes(raw)
    config = DiscoveryAdapters.load(path, None, reviewer="claude-code-cli")
    assert config.reviewer == "claude-code-cli"
    assert config.planner == "gemini"
    assert DiscoveryAdapters.load(path, None).reviewer == "codex-cli"
    assert tomllib.loads(path.read_text()) == dict(config_version=1, reviewer="codex-cli", future={"a": 1})
    backup, = tmp_path.glob("providers.toml.*.bak")
    assert backup.read_bytes() == raw
    assert "未知" in caplog.text


def test_policy_still_rejects_unknown(tmp_path):
    path = tmp_path / "policy.toml"
    path.write_bytes(b"unknown = true\n" + DEFAULT_POLICY_PATH.read_bytes())
    with pytest.raises(ValidationError):
        load_policy(path)


@pytest.fixture
def history(tmp_path):
    store = EventStore(tmp_path / "demo.db", reduce_tick)
    store.create_project("p", repo_ref="demo", default_branch="main", goal="demo", state="STOPPED")
    store.append(EventDraft(schema_version=1, event_id="first", timestamp="2026-01-01T00:00:00Z",
                            project_id="p", type="task.proposed", task_id="t", source="demo",
                            mode="demo", payload={"future": {"nested": [1, "例"]}}))
    return store


def test_upgrade_preserves_wal_and_backup(history):
    path = history.path
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=0")
        db.execute("DROP TABLE task_fences")
        db.commit()
        upgraded = EventStore(path, reduce_tick)
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        db.execute("SELECT * FROM task_fences")
    EventStore(path, reduce_tick)
    backup, = path.parent.glob("demo.db.*.bak")
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='task_fences'").fetchall()
    assert EventStore(backup, reduce_tick, read_only=True).read("p") == upgraded.read("p")


def test_newer_untouched(tmp_path):
    path = tmp_path / "future.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=99")
        db.execute("CREATE TABLE future(id)")
    before = path.read_bytes()
    with pytest.raises(NewerDatabase, match="新しい版のADCで開いてください"):
        EventStore(path, reduce_tick)
    with pytest.raises(NewerDatabase):
        EventStore(path, reduce_tick, read_only=True).read("p")
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_unknown_event_between_known_events(history, tmp_path):
    with closing(sqlite3.connect(history.path)) as db, db:
        db.execute("""INSERT INTO events(project_id,sequence,event_id,schema_version,timestamp,
                      type,source,mode,payload,agent_id)
                      VALUES ('p',2,'unknown',1,'2026-01-01T00:00:00Z','later.event',
                              'test','demo','{}','ghost')""")
    event = history.append(EventDraft(schema_version=1, event_id="last", timestamp="2026-01-01T00:00:00Z",
                                      project_id="p", type="system.paused", source="demo",
                                      mode="demo", payload={"later": [1]}))
    assert history.read("p", after=1, limit=1) == [event]
    assert history.rebuild("p").sequence == 3
    with TestClient(create_app(history.path)) as client:
        view = client.get("/api/projects/p/snapshot/ui").json()
        assert view["last_sync_cursor"] == 3
        assert "ghost" not in view["agents"]
        assert view["organization_state"]["value"] == "PAUSED"
        assert client.get("/api/agents/ghost").status_code == 404
    path = tmp_path / "events.jsonl"
    with pytest.raises(ArchiveError, match="2 行目"):
        export_events(history, "p", path)
    assert not path.exists()


def test_archive_round_trip(history, tmp_path):
    path = tmp_path / "events.jsonl"
    assert export_events(history, "p", path) == 1
    target = EventStore(tmp_path / "copy.db", reduce_tick)
    assert import_events(target, "p", path) == 1
    assert target.read("p") == history.read("p")
    with pytest.raises(FileExistsError):
        import_events(target, "p", path)
    with pytest.raises(FileExistsError):
        export_events(history, "p", path)


@pytest.mark.parametrize("change", [None, {"type": "later.event"}, {"sequence": 4},
                                    {"payload": {"password": "blocked"}}, {"new": True},
                                    {"source": "Bearer blocked"}, {"event_id": "first"}])
def test_invalid_archive_rolls_back(history, tmp_path, change):
    path = tmp_path / "events.jsonl"
    export_events(history, "p", path)
    second = dict(json.loads(path.read_bytes()), sequence=2, event_id="second")
    with path.open("ab") as output:
        output.write(json.dumps({**second, **change}).encode() if change else b"{")
    target = EventStore(tmp_path / "copy.db", reduce_tick)
    with pytest.raises(ArchiveError, match="2 行目") as error:
        import_events(target, "p", path)
    assert "blocked" not in str(error.value)
    with pytest.raises(KeyError):
        target.rebuild("p")


@pytest.mark.parametrize("setting", ["config_version = 2", "config_version = true", 'api_key = "blocked"'])
def test_unsafe_or_future_settings_not_copied(tmp_path, setting):
    path = tmp_path / "providers.toml"
    path.write_text(setting)
    with pytest.raises(ValueError):
        DiscoveryAdapters.load(path, None)
    assert path.read_text() == setting
    assert list(tmp_path.iterdir()) == [path]


def test_newer_db_cli_guidance(tmp_path, monkeypatch, capsys):
    from backend.__main__ import main

    path = tmp_path / "future.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=2")
    before = path.read_bytes()
    monkeypatch.setattr("sys.argv", ["backend", "serve", "--db", str(path)])
    assert main() == 1
    assert "新しい版のADCで開いてください" in capsys.readouterr().err
    assert path.read_bytes() == before
