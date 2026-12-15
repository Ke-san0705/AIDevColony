"""Forward-only migrations of the local SQLite event store."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

VERSION = 1


class NewerDatabase(RuntimeError):
    def __init__(self):
        super().__init__("新しい版のADCで開いてください")


def check_version(db: sqlite3.Connection) -> int:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > VERSION:
        raise NewerDatabase()
    if version < 0:
        raise ValueError("invalid database version")
    return version


def read_uri(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def preflight(path: Path) -> None:
    if path.is_file():
        # Do not create WAL sidecars just to inspect a closed database.
        uri = read_uri(path)
        if not Path(str(path.resolve()) + "-wal").exists():
            uri += "&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            check_version(db)


def _backup(path: Path) -> None:
    # A separate reader includes committed WAL frames while the writer lock
    # prevents changes between the backup and the migration.
    with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".",
                            suffix=".bak", delete=False) as backup:
        name = backup.name
    with (closing(sqlite3.connect(read_uri(path), uri=True)) as source,
          closing(sqlite3.connect(name)) as target):
        source.backup(target)


def initialize(db: sqlite3.Connection, path: Path, existing: bool) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        version = check_version(db)
        if version == 0 and existing:
            _backup(path)
        # Preserve the idempotent creation of missing tables on reopen.
        # executescript would implicitly commit and release the writer lock.
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        statement = ""
        for line in schema.splitlines(True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""
        if statement.strip():
            raise RuntimeError("incomplete schema")
        if version == 0:
            db.execute("PRAGMA user_version = 1")
    if db.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
        raise RuntimeError("the event store requires a file-backed WAL database")
