"""Build on the target OS with Python 3.12 and Node.js 24."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Node.js and npm are required to build the UI")
    for args in (["ci"], ["run", "build"]):
        subprocess.run([npm, *args], cwd=ROOT / "frontend", check=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
        "--onefile", "--windowed", "--name", "AIDevColony", "--specpath", "build",
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'frontend/dist'}{os.pathsep}frontend/dist",
        "--add-data", f"{ROOT / 'backend/fixture_checks.py'}{os.pathsep}backend",
        "--add-data", f"{ROOT / 'backend/schema.sql'}{os.pathsep}backend",
        "--add-data", f"{ROOT / 'backend/policy.toml'}{os.pathsep}backend",
        "--add-data", f"{ROOT / 'fixtures/demo-repo'}{os.pathsep}fixtures/demo-repo",
        "backend/desktop.py",
    ], check=True, cwd=ROOT)


if __name__ == "__main__":
    build()
