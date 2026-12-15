"""Single-user desktop entry point. No worker or provider is started here."""

import os
import socket
import sys
import webbrowser
from pathlib import Path

import uvicorn

from backend.api import create_app
from backend.demo import IMPLEMENTER, PROJECT, seed_demo
from backend.db_version import NewerDatabase
from backend.event_store import EventStore
from backend.file_lock import exclusive
from backend.policy import load_policy
from backend.tick import reduce_tick, tick


def data_directory() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base.is_absolute():
        raise RuntimeError("LOCALAPPDATA is unavailable")
    return base / "AIDevColony"


def notify(message: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "AI Dev Colony", 0x40)
    else:
        print(message, file=sys.stderr)


def open_ui(port: int) -> None:
    url = f"http://127.0.0.1:{port}/"
    if not webbrowser.open(url):
        notify(f"ブラウザーで {url} を開いてください。")


class DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            open_ui(self.config.port)


def make_server(database: Path, port: int) -> DesktopServer:
    store = EventStore(database, reduce_tick)
    with store._atomic_write() as db:
        if not db.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
            policy = load_policy()
            seed_demo(store, policy, "coverage")
            tick(store, PROJECT, IMPLEMENTER, policy)

    def stop() -> None:
        server.should_exit = True

    app = create_app(database, on_exit=stop)
    server = DesktopServer(uvicorn.Config(
        app, host="127.0.0.1", port=port, proxy_headers=False,
        log_config=None, access_log=False, timeout_graceful_shutdown=2,
    ))

    return server


def run() -> None:
    root = data_directory()
    root.mkdir(parents=True, exist_ok=True)
    marker = root / "desktop.port"
    with (root / "desktop.lock").open("a+b") as lock:
        try:
            exclusive(lock)
        except BlockingIOError:
            try:
                port = int(marker.read_text(encoding="ascii"))
                if not 1 <= port <= 65535:
                    raise ValueError
            except (OSError, ValueError):
                notify("既に起動中または終了処理中です。少し待ってから開いてください。")
            else:
                open_ui(port)
            return

        marker.unlink(missing_ok=True)
        for name in ("settings", "evidence"):
            (root / name).mkdir(exist_ok=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            server = make_server(root / "colony.db", port)
            try:
                listener.listen()
                marker.write_text(str(port), encoding="ascii")
                server.run(sockets=[listener])
            finally:
                marker.unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--check-example" and sys.argv[2] in ("0", "1"):
        from backend.wizard import check_example
        sys.exit(not check_example(int(sys.argv[2])))
    try:
        run()
    except NewerDatabase as error:
        notify(str(error))
        sys.exit(1)
    except Exception:
        notify("起動できませんでした。ローカルデータの保存先とアクセス権を確認してください。")
        sys.exit(1)
