import asyncio
from unittest.mock import Mock

import pytest
import uvicorn
from fastapi.testclient import TestClient

from backend import api, desktop


def test_data_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "名前 空白"))
    assert desktop.data_directory() == tmp_path / "名前 空白" / "AIDevColony"
    monkeypatch.delenv("LOCALAPPDATA")
    with pytest.raises(RuntimeError):
        desktop.data_directory()
    monkeypatch.setenv("LOCALAPPDATA", "relative")
    with pytest.raises(RuntimeError):
        desktop.data_directory()


def test_start_and_reopen(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = desktop.data_directory()
    browser = Mock()
    monkeypatch.setattr(desktop.webbrowser, "open", browser)
    server = Mock()
    factory = Mock(return_value=server)
    monkeypatch.setattr(desktop, "make_server", factory)

    def serve(*, sockets):
        host, port = sockets[0].getsockname()
        assert host == "127.0.0.1"
        factory.assert_called_once_with(root / "colony.db", port)
        desktop.run()
        browser.assert_called_once_with(f"http://127.0.0.1:{port}/")

    server.run.side_effect = serve
    desktop.run()
    server.run.assert_called_once()
    assert not (root / "desktop.port").exists()
    assert all((root / d).is_dir() for d in ("settings", "evidence"))


def test_busy_during_startup(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "exclusive", Mock(side_effect=BlockingIOError))
    message = Mock()
    monkeypatch.setattr(desktop, "notify", message)
    desktop.run()
    message.assert_called_once()


def test_desktop_lifecycle(monkeypatch, tmp_path):
    dist = tmp_path / "frontend/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<head></head>")
    monkeypatch.setattr(api, "__file__", str(tmp_path / "backend/api.py"))
    browser = Mock()
    monkeypatch.setattr(desktop.webbrowser, "open", browser)
    server = desktop.make_server(tmp_path / "local.db", 12345)

    async def startup(self, sockets):
        browser.assert_not_called()
        self.started = True

    monkeypatch.setattr(uvicorn.Server, "startup", startup)
    asyncio.run(server.startup())
    browser.assert_called_once_with("http://127.0.0.1:12345/")
    assert not server.config.proxy_headers
    with TestClient(server.config.app, base_url="http://127.0.0.1:12345",
                    client=("127.0.0.1", 1234)) as client:
        assert "adc-desktop" in client.get("/").text
        projects = client.get("/api/projects").json()
        assert [project["project_id"] for project in projects] == ["local-demo"]
        snapshot = client.get("/api/projects/local-demo/snapshot/ui").json()
        assert snapshot["mode"]["value"] == "demo"
        assert len(snapshot["agents"]) == 3
        assert client.post("/api/desktop/settings", json={}).json() == {"reviewer": None}
        for action in ("detect", "practice"):
            assert client.post("/api/desktop/" + action, json={},
                               headers={"Origin": "https://example.org"}).status_code == 403
        url = "/api/desktop/exit"
        assert client.post(url, json={}, headers={"Origin": "https://example.org"}).status_code == 403
        assert client.post(url, content="").status_code == 415
        assert not server.should_exit
        assert client.post(url, json={}).json() == {"stopping": True}
        assert server.should_exit
    with TestClient(api.create_app(tmp_path / "other.db")) as client:
        assert "adc-desktop" not in client.get("/").text
        assert client.post(url, json={}).status_code == 404
