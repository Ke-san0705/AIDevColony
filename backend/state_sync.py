"""Persist a tick's SQLite snapshot on the adc-state Git branch."""

import os
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

STATE_REF = "refs/heads/adc-state"
STATE_DB = "state.sqlite3"


class StateConflict(RuntimeError):
    """A concurrent writer won the push. Run a fresh tick to reconcile."""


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

    def _fetch(self) -> str | None:
        branch = self._git("ls-remote", "--exit-code", "--refs", "--", self.remote, STATE_REF, check=False)
        if branch.returncode == 2:
            return None
        branch.check_returncode()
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
                source.backup(target)

        yield db

        with closing(sqlite3.connect(db)) as connection:
            if connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
                raise RuntimeError("could not checkpoint the state database")

        if base is not None:
            self._git("read-tree", base)
        blob = self._git("hash-object", "-w", "--no-filters", "--", str(db)).stdout.decode().strip()
        self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{STATE_DB}")
        tree = self._git("write-tree").stdout.decode().strip()
        if base is not None and tree == self._git("rev-parse", f"{base}^{{tree}}").stdout.decode().strip():
            return

        parents = ["-p", base] if base is not None else []
        commit = self._git("commit-tree", tree, *parents, "-m", "Save ADC tick state").stdout.decode().strip()
        # The new commit is always a direct child of the expected tip (or a root
        # commit for an absent branch). The lease rejects any other remote tip.
        push = self._git(
            "push", f"--force-with-lease={STATE_REF}:{base or ''}", "--", self.remote, f"{commit}:{STATE_REF}",
            check=False,
        )
        if push.returncode:
            latest = self._fetch()
            if latest == commit:
                # The remote accepted the commit before the transport failed.
                return
            if latest is not None and latest != base:
                self._restore(latest, self.repository.parent / "latest.sqlite3")
                raise StateConflict
            push.check_returncode()


@contextmanager
def synced_database(remote: str, seed: Path | None) -> Iterator[Path]:
    """Give one tick an isolated database and publish only on normal completion."""
    with TemporaryDirectory(prefix="adc-state-") as directory:
        sync = _StateSync(remote, Path(directory) / "git")
        with sync.database(seed) as db:
            yield db
