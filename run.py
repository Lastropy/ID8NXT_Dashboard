"""One command to run everything. Needs only Python 3.10+.

    python run.py          # set up .venv (first run only), then serve on http://127.0.0.1:8000
    python run.py test     # same setup, then run the test suite
    python run.py e2e      # also install Playwright + Chromium, then run the browser test

It creates a local virtualenv in .venv and installs requirements.txt into it,
reinstalling only when a requirements file changes.
"""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQS = ROOT / "requirements.txt"
REQS_E2E = ROOT / "requirements-e2e.txt"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_env(reqs: Path) -> None:
    """Install `reqs` into .venv unless its hash stamp is current."""
    if not PY.exists():
        print("Creating .venv ...", flush=True)
        venv.create(VENV, with_pip=True)
    stamp = VENV / f".{reqs.stem}.sha256"
    digest = hashlib.sha256(reqs.read_bytes()).hexdigest()
    if stamp.exists() and stamp.read_text() == digest:
        return
    print(f"Installing {reqs.name} ...", flush=True)
    subprocess.check_call([str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(reqs)])
    stamp.write_text(digest)


def main() -> int:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required.")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    ensure_env(REQS_E2E if command == "e2e" else REQS)
    os.chdir(ROOT)
    if command == "test":
        return subprocess.call([str(PY), "-m", "pytest", "-q", *sys.argv[2:]])
    if command == "e2e":
        subprocess.check_call([str(PY), "-m", "playwright", "install", "chromium"])
        return subprocess.call([str(PY), "-m", "pytest", "-q", "tests/e2e", *sys.argv[2:]])
    port = os.environ.get("PORT", "8000")
    print(f"Dashboard: http://127.0.0.1:{port}", flush=True)
    return subprocess.call([str(PY), "-m", "uvicorn", "app.main:app", "--port", port])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
