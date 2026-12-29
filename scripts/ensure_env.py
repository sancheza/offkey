#!/usr/bin/env python3
"""ensure_env.py

Creates the Python environment (.venv) that runs offkeyd, or rebuilds it when it
is broken, for example after a system update replaced the system Python.
Runs under the system Python with the standard library only, so it works when
the environment does not. A rebuild waits for the network and retries, so it is
safe to start at boot.

Usage:
    ensure_env.py --repo /opt/offkey
    ensure_env.py --repo /opt/offkey --check
    ensure_env.py --repo /opt/offkey --wait 120
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
import venv

VERSION = "0.1.0"
CHECK_CODE = "import core, cryptography, spake2"
MIN_PYTHON = (3, 11)
RETRY_SECONDS = 10
LOCK_STALE_SECONDS = 1800


def venv_python(repo: str) -> str:
    """Path of the environment's Python for this operating system."""
    sub = os.path.join("Scripts", "python.exe") if os.name == "nt" else os.path.join("bin", "python")
    return os.path.join(repo, ".venv", sub)


def env_works(repo: str) -> bool:
    """True when the environment imports the packages offkeyd needs."""
    python = venv_python(repo)
    if not os.path.exists(python):
        return False
    result = subprocess.run([python, "-c", CHECK_CODE], capture_output=True, check=False)
    return result.returncode == 0


def build_venv(repo: str) -> None:
    """Replace .venv with a new environment from the running Python."""
    path = os.path.join(repo, ".venv")
    shutil.rmtree(path, ignore_errors=True)
    venv.EnvBuilder(with_pip=True, clear=True).create(path)


def pip(repo: str, *args: str) -> bool:
    """Run pip in the environment. Returns True on success."""
    command = [venv_python(repo), "-m", "pip", "--disable-pip-version-check", "-q", *args]
    return subprocess.run(command, cwd=repo, check=False).returncode == 0


def install(repo: str, wait_s: float) -> bool:
    """Install the requirements and the repo, retrying until `wait_s` passes."""
    deadline = time.monotonic() + wait_s
    while True:
        if (pip(repo, "install", "-r", os.path.join(repo, "requirements.txt"))
                and pip(repo, "install", "--no-deps", "-e", repo)):
            return True
        if time.monotonic() >= deadline:
            return False
        print(f"install failed (network not ready?); retrying in {RETRY_SECONDS} s", flush=True)
        time.sleep(RETRY_SECONDS)


class Lock:
    """One rebuild at a time, through a lock directory."""

    def __init__(self, repo: str) -> None:
        self._path = os.path.join(repo, ".ensure_env.lock")

    def acquire(self, wait_s: float) -> bool:
        """Take the lock, waiting up to `wait_s`. A lock older than 30 minutes
        is treated as left behind and taken over."""
        deadline = time.monotonic() + wait_s
        while True:
            try:
                os.mkdir(self._path)
                return True
            except FileExistsError:
                if time.time() - os.path.getmtime(self._path) > LOCK_STALE_SECONDS:
                    shutil.rmtree(self._path, ignore_errors=True)
                    continue
                if time.monotonic() >= deadline:
                    return False
                time.sleep(2)

    def release(self) -> None:
        """Release the lock."""
        shutil.rmtree(self._path, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Check and repair the offkey Python environment.")
    parser.add_argument("-v", "--version", action="version", version=f"ensure_env {VERSION}")
    parser.add_argument("--repo", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        help="the offkey folder (default: the folder above this script)")
    parser.add_argument("--check", action="store_true",
                        help="only check; exit 1 when the environment is broken")
    parser.add_argument("--wait", type=float, default=600.0,
                        help="seconds to keep retrying the install while the network is "
                             "unavailable (default 600)")
    return parser


def main(argv=None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    repo = os.path.abspath(args.repo)
    if env_works(repo):
        print("environment ok", flush=True)
        return 0
    if args.check:
        print("environment broken", flush=True)
        return 1
    if sys.version_info < MIN_PYTHON:
        print(f"error: offkeyd needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or later; "
              f"this is {sys.version.split()[0]}. Install Raspberry Pi OS Bookworm or later.",
              file=sys.stderr)
        return 1

    fresh = not os.path.exists(os.path.join(repo, ".venv"))
    action = "creating .venv" if fresh else "environment broken; rebuilding"
    print(f"{action} with {sys.version.split()[0]} ({sys.executable})", flush=True)
    lock = Lock(repo)
    if not lock.acquire(args.wait):
        print("error: another rebuild is running", file=sys.stderr)
        return 1
    try:
        if env_works(repo):  # another process finished the rebuild while we waited
            print("environment ok", flush=True)
            return 0
        build_venv(repo)
        if not install(repo, args.wait):
            print("error: could not install the packages; check the network and run "
                  f"`{sys.executable} {os.path.abspath(__file__)} --repo {repo}`",
                  file=sys.stderr)
            return 1
        if not env_works(repo):
            print("error: the rebuilt environment still fails its check", file=sys.stderr)
            return 1
    finally:
        lock.release()
    print("environment created" if fresh else "environment rebuilt", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
