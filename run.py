"""One command to run everything. Needs only Python 3.10+.

    python run.py          # set up .venv (first run only), then serve on http://127.0.0.1:8000
    python run.py test     # same setup, then run the test suite
    python run.py e2e      # also install Playwright + Chromium, then run the browser test

It creates a local virtualenv in .venv and installs the project into it from
pyproject.toml (`pip install -e ".[test]"`), reinstalling only when that file changes.
"""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYPROJECT = ROOT / "pyproject.toml"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def has_pip() -> bool:
    """True if .venv exists and its pip works."""
    return (
        PY.exists()
        and subprocess.call(
            [str(PY), "-m", "pip", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        == 0
    )


def ensure_env(extras: str) -> None:
    """Install the project with `extras` into .venv unless its hash stamp is current."""
    if not has_pip():
        # Also rebuilds a .venv left half-made by an interrupted first run.
        print("Creating .venv ...", flush=True)
        try:
            venv.create(VENV, with_pip=True, clear=True)
        except (subprocess.CalledProcessError, ImportError):
            sys.exit("Could not create .venv with pip. Try installing python3-venv, then rerun.")
    stamp = VENV / f".install-{extras.replace(',', '-')}.sha256"
    digest = hashlib.sha256(PYPROJECT.read_bytes()).hexdigest()
    if stamp.exists() and stamp.read_text() == digest:
        return
    print(f"Installing .[{extras}] ...", flush=True)
    subprocess.check_call(
        [
            str(PY),
            "-m",
            "pip",
            "install",
            "-q",
            "--disable-pip-version-check",
            "-e",
            f"{ROOT}[{extras}]",
        ]
    )
    stamp.write_text(digest)


def main() -> int:
    """Run the command named on the command line."""
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required.")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    ensure_env("test,e2e" if command == "e2e" else "test")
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
