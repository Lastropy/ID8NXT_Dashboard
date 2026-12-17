"""One command to run everything. Needs only Python 3.10+.

    python run.py          # set up .venv (first run only), then serve on http://127.0.0.1:8000
    python run.py test     # same setup, then run the test suite

It creates a local virtualenv in .venv and installs requirements.txt into it,
reinstalling only when requirements.txt changes.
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
STAMP = VENV / ".requirements.sha256"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_env() -> None:
    if not PY.exists():
        print("Creating .venv ...", flush=True)
        venv.create(VENV, with_pip=True)
    digest = hashlib.sha256(REQS.read_bytes()).hexdigest()
    if not STAMP.exists() or STAMP.read_text() != digest:
        print("Installing requirements ...", flush=True)
        subprocess.check_call([str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(REQS)])
        STAMP.write_text(digest)


def main() -> int:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required.")
    ensure_env()
    os.chdir(ROOT)
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        return subprocess.call([str(PY), "-m", "pytest", "-q", *sys.argv[2:]])
    port = os.environ.get("PORT", "8000")
    print(f"Dashboard: http://127.0.0.1:{port}", flush=True)
    return subprocess.call([str(PY), "-m", "uvicorn", "app.main:app", "--port", port])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
