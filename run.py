#!/usr/bin/env python3
"""Starts VTAB CA360 AI. This is the only command you need:

    python run.py            (on Windows you can also use: py run.py)

First start: creates a private Python environment, installs packages, writes .env with a
random secret, creates the database, loads demo data and opens the browser.

Options
    --port 8360       use another port
    --no-browser      do not open the browser
    --rebuild-ui      rebuild the screens from source (needs Node.js 20 or newer)
    --test            run the automated tests and stop
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND, WEB, VENV = ROOT / "backend", ROOT / "frontend", ROOT / "web", ROOT / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def say(text: str) -> None:
    print(f"  {text}", flush=True)


def stop(text: str) -> None:
    sys.exit(f"\n  Could not start: {text}\n")


def sh(cmd: list, cwd: Path = ROOT, env: dict | None = None, fail: str = "") -> None:
    if subprocess.run([str(c) for c in cmd], cwd=cwd, env=env).returncode:
        stop(fail or f"this step failed: {' '.join(map(str, cmd))}")


def packages(dev: bool) -> None:
    if not PY.exists():
        say("Creating a private Python environment...")
        sh([sys.executable, "-m", "venv", VENV], fail="Python could not create a virtual environment.")
    req = BACKEND / ("requirements-dev.txt" if dev else "requirements.txt")
    want = hashlib.sha256((BACKEND / "requirements.txt").read_bytes() + (BACKEND / "requirements-dev.txt").read_bytes() * dev).hexdigest()
    mark = VENV / (".installed-dev" if dev else ".installed")
    if not mark.exists() or mark.read_text() != want:
        say("Installing packages. The first time takes a minute or two and needs internet...")
        sh([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", req], fail="packages could not be installed. Check the internet connection and try again.")
        mark.write_text(want)


def env_file() -> None:
    f = ROOT / ".env"
    if not f.exists():
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        f.write_text(text.replace("SECRET_KEY=\n", f"SECRET_KEY={secrets.token_urlsafe(48)}\n", 1), encoding="utf-8")
        say("Created .env with a new random secret.")


def build_ui(force: bool) -> None:
    if (WEB / "index.html").exists() and not force:
        return
    npm = shutil.which("npm")
    if not npm:
        stop("the screens need to be built and Node.js was not found. Install Node.js 20 or newer from nodejs.org.")
    say("Building the screens...")
    if not (FRONTEND / "node_modules").exists():
        sh([npm, "ci"], FRONTEND, fail="the screen packages could not be installed.")
    sh([npm, "run", "build"], FRONTEND, fail="the screens could not be built.")
    new = ROOT / "web.new"
    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(FRONTEND / "out", new)
    shutil.rmtree(WEB, ignore_errors=True)
    new.rename(WEB)


def free_port(want: int) -> int:
    for p in range(want, want + 20):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    stop(f"ports {want} to {want + 19} are all in use. Try --port 9000.")
    return want


def open_when_ready(url: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(url + "/api/v1/health", timeout=2):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.5)


def main() -> None:
    ap = argparse.ArgumentParser(description="Start VTAB CA360 AI")
    ap.add_argument("--port", type=int, default=8360)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--rebuild-ui", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if sys.version_info < (3, 11):
        stop(f"Python 3.11 or newer is needed. This is {sys.version.split()[0]}.")
    sys.stdout.reconfigure(line_buffering=True)
    print("\n  VTAB CA360 AI\n")
    packages(dev=a.test)
    if a.test:
        sys.exit(subprocess.run([str(PY), "-m", "pytest", "-q", "-n", "4", "tests"], cwd=BACKEND).returncode)
    env_file()
    build_ui(a.rebuild_ui)
    env = os.environ | {"PYTHONUTF8": "1"}
    say("Preparing the database...")
    sh([PY, "-m", "alembic", "upgrade", "head"], BACKEND, env, "the database could not be prepared. Check DATABASE_URL in .env.")
    sh([PY, "-m", "app.seed"], BACKEND, env, "the starting data could not be loaded.")
    port = free_port(a.port)
    url = f"http://localhost:{port}"
    print(f"\n  Ready at {url}\n  Press Ctrl+C here to stop.\n")
    if "DEMO_MODE=true" in (ROOT / ".env").read_text(encoding="utf-8"):
        print("  Demo sign-in: owner@demo.ca360.test   Password: Demo@12345\n  Other demo people are listed on the sign-in page.\n")
    if not a.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    try:
        # Listens on this computer only. See README before putting it on a server.
        subprocess.run([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], cwd=BACKEND, env=env)
    except KeyboardInterrupt:
        pass
    print("\n  Stopped.")


if __name__ == "__main__":
    main()
