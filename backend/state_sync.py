"""Publish and restore SQLite snapshots on the adc-state Git branch."""

import os
import re
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.db_version import check_version

STATE_REF = "refs/heads/adc-state"
STATE_DB = "state.sqlite3"


class StateConflict(RuntimeError):
    """The remote state tip differs from the expected tip."""


class _StateSync:
    def __init__(self, remote: str, repository: Path) -> None:
        self.remote = remote
        self.repository = repository
        # A caller's Git directory, index or object store must not override ours.
        local_vars = subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True)
        local_config = {"GIT_CONFIG", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}
        repository_vars = set(local_vars.splitlines()) - local_config
        self.env = {key: value for key, value in os.environ.items() if key not in repository_vars}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self._git("init", "--bare")

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["git", "--git-dir", str(self.repository), *args],
            env=self.env, capture_output=True, check=check, timeout=60,
        )

    def remote_tip(self) -> str | None:
        branch = self._git("ls-remote", "--exit-code", "--refs", "--", self.remote, STATE_REF, check=False)
        if branch.returncode == 2:
            return None
        branch.check_returncode()
        return branch.stdout.decode().split()[0]

    def _fetch(self) -> str | None:
        if self.remote_tip() is None:
            return None
        self._git("fetch", "--no-tags", "--", self.remote, STATE_REF)
        return self._git("rev-parse", "FETCH_HEAD").stdout.decode().strip()

    def _restore(self, revision: str, db: Path) -> None:
        # Read only the database blob. Never check out files from the state branch.
        with db.open("wb") as snapshot:
            subprocess.run(
                ["git", "--git-dir", str(self.repository), "cat-file", "blob", f"{revision}:{STATE_DB}"],
                env=self.env, stdout=snapshot, stderr=subprocess.PIPE, check=True, timeout=60,
            )

    @contextmanager
    def database(self, seed: Path | None) -> Iterator[Path]:
        base = self._fetch()
        db = self.repository.parent / STATE_DB
        if base is not None:
            self._restore(base, db)
        else:
            if seed is None or not seed.is_file():
                raise FileNotFoundError("an initial database is required to create adc-state")
            # The seed may have committed data in its WAL.
            with (
                closing(sqlite3.connect(f"{seed.resolve().as_uri()}?mode=ro", uri=True)) as source,
                closing(sqlite3.connect(db)) as target,
            ):
                check_version(source)
                source.backup(target)

        yield db

        self.publish(db, base, "Save ADC tick state")

    def publish(self, db: Path, base: str | None, message: str) -> str:
        if base is not None:
            # Resolve the branch, then compare it with the caller's pinned tip.
            if self._fetch() != base:
                raise StateConflict
        elif self.remote_tip() is not None:
            raise StateConflict

        with TemporaryDirectory(dir=self.repository.parent) as directory:
            snapshot = Path(directory) / STATE_DB
            with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(snapshot)) as target:
                check_version(source)
                if source.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                    raise sqlite3.OperationalError("could not checkpoint the state database")
                source.backup(target)
            blob = self._git("hash-object", "-w", "--no-filters", "--", str(snapshot)).stdout.decode().strip()

        self._git("read-tree", "--empty")
        self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{STATE_DB}")
        tree = self._git("write-tree").stdout.decode().strip()
        if base is not None and tree == self._git("rev-parse", f"{base}^{{tree}}").stdout.decode().strip():
            if self.remote_tip() != base:
                raise StateConflict
            return base

        parents = ["-p", base] if base is not None else []
        commit = self._git("commit-tree", tree, *parents, "-m", message).stdout.decode().strip()
        # The new commit is always a direct child of the expected tip (or a root
        # commit for an absent branch). The lease rejects any other remote tip.
        push = self._git(
            "push", f"--force-with-lease={STATE_REF}:{base or ''}", "--", self.remote, f"{commit}:{STATE_REF}",
            check=False,
        )
        if push.returncode:
            latest = self.remote_tip()
            if latest == commit:
                # The remote accepted the commit before the transport failed.
                return commit
            if latest != base:
                raise StateConflict
            push.check_returncode()
        return commit


@contextmanager
def synced_database(remote: str, seed: Path | None) -> Iterator[Path]:
    """Give one tick an isolated database and publish only on normal completion."""
    with TemporaryDirectory(prefix="adc-state-") as directory:
        sync = _StateSync(remote, Path(directory) / "git")
        with sync.database(seed) as db:
            yield db


def restore_database(remote: str, destination: Path) -> str:
    """Install a validated snapshot at a fresh path and return its pinned tip."""
    destination = destination.expanduser().absolute()
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".adc-restore-", dir=destination.parent) as directory:
        staging = Path(directory)
        sync = _StateSync(remote, staging / "git")
        tip = sync._fetch()
        if tip is None:
            raise FileNotFoundError("adc-state does not exist")
        snapshot = staging / STATE_DB
        sync._restore(tip, snapshot)
        with closing(sqlite3.connect(f"{snapshot.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            check_version(db)
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("invalid state snapshot")
            db.execute("SELECT sequence, schema_version FROM events LIMIT 1")
        for suffix in ("-wal", "-shm", "-journal", ".adc-state-tip"):
            if destination.with_name(destination.name + suffix).exists():
                raise FileExistsError("destination has state sidecars")
        snapshot.chmod(0o600)
        # Atomic installation on the same filesystem, refusing an existing DB.
        os.link(snapshot, destination)
        return tip


class WorkerStateSync:
    """Keep the acknowledged remote tip alongside the worker's canonical DB."""

    def __init__(self, remote: str, db: Path, initial_tip: str | None, repository: Path) -> None:
        self.sync = _StateSync(remote, repository)
        self.db = db
        self.tip_path = db.with_name(f"{db.name}.adc-state-tip")
        if self.tip_path.exists():
            if initial_tip is not None:
                raise ValueError("state tip already configured")
            tip = self.tip_path.read_text(encoding="ascii").strip()
        elif initial_tip is not None:
            tip = initial_tip
        else:
            raise ValueError("an explicit initial state tip is required")
        if tip != "absent" and not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", tip):
            raise ValueError("invalid state tip")
        self.tip = None if tip == "absent" else tip

    def _save_tip(self, tip: str | None) -> None:
        with TemporaryDirectory(prefix=".adc-tip-", dir=self.tip_path.parent) as directory:
            pending = Path(directory) / "tip"
            with pending.open("w", encoding="ascii") as stream:
                stream.write(f"{tip or 'absent'}\n")
                stream.flush()
                os.fsync(stream.fileno())
            pending.replace(self.tip_path)
            if os.name == "nt":  # The CRT cannot open directories for fsync.
                return
            directory_fd = os.open(self.tip_path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

    def verify(self) -> None:
        if not self.tip_path.exists():
            self._save_tip(self.tip)
        if self.sync.remote_tip() != self.tip:
            raise StateConflict

    def publish(self) -> None:
        tip = self.sync.publish(self.db, self.tip, "Save ADC worker state")
        # Update memory first so a local I/O error cannot make a retry reuse the old lease.
        self.tip = tip
        self._save_tip(tip)
