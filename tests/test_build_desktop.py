from pathlib import PurePosixPath, PureWindowsPath
from unittest.mock import Mock

import pytest

from scripts import build_desktop


@pytest.mark.parametrize(("root", "separator"), [
    (PureWindowsPath(r"C:\作業 dir\ADC"), ";"),
    (PurePosixPath("/work dir/ADC"), ":"),
])
def test_pyinstaller_data_arguments(monkeypatch, root, separator):
    run = Mock()
    monkeypatch.setattr(build_desktop, "ROOT", root)
    monkeypatch.setattr(build_desktop.os, "pathsep", separator)
    monkeypatch.setattr(build_desktop.shutil, "which", lambda name: name)
    monkeypatch.setattr(build_desktop.subprocess, "run", run)

    build_desktop.build()

    args = run.call_args.args[0]
    assert [args[i + 1] for i, arg in enumerate(args) if arg == "--add-data"] == [
        f"{root / 'frontend/dist'}{separator}frontend/dist",
        f"{root / 'backend/fixture_checks.py'}{separator}backend",
        f"{root / 'backend/schema.sql'}{separator}backend",
        f"{root / 'backend/policy.toml'}{separator}backend",
        f"{root / 'fixtures/demo-repo'}{separator}fixtures/demo-repo",
    ]
