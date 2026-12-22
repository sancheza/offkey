"""The ./offkey and ./offkeyd launchers (Bash; skipped on Windows)."""

import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Bash launchers")


def make_repo(tmp_path, name):
    """A folder shaped like the repo, with a stub script that echoes its arguments."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, repo / ".venv" / "bin" / "python")
    shutil.copy(os.path.join(ROOT, name), repo / name)
    (repo / "scripts" / f"{name}.py").write_text(
        "import sys\nprint('args:' + '|'.join(sys.argv[1:]))\n", encoding="utf-8")
    return repo


@pytest.mark.parametrize("name", ["offkey", "offkeyd"])
def test_launcher_runs_the_script_with_the_arguments(tmp_path, name):
    repo = make_repo(tmp_path, name)
    out = subprocess.run([str(repo / name), "--pair", "--host", "a b"], capture_output=True,
                         text=True, check=True, cwd=str(tmp_path)).stdout
    assert out.strip() == "args:--pair|--host|a b"


def test_launcher_works_through_a_symbolic_link(tmp_path):
    repo = make_repo(tmp_path, "offkey")
    elsewhere = tmp_path / "bin"
    elsewhere.mkdir()
    os.symlink(repo / "offkey", elsewhere / "offkey")
    out = subprocess.run([str(elsewhere / "offkey"), "-v"], capture_output=True, text=True,
                         check=True, cwd="/").stdout
    assert out.strip() == "args:-v"


def test_launcher_explains_a_missing_environment(tmp_path):
    repo = make_repo(tmp_path, "offkey")
    os.remove(repo / ".venv" / "bin" / "python")
    result = subprocess.run([str(repo / "offkey")], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "no Python environment" in result.stderr and "python3 -m venv .venv" in result.stderr


def test_launchers_are_executable_and_have_the_standard_header():
    for name in ("offkey", "offkeyd"):
        path = os.path.join(ROOT, name)
        assert os.access(path, os.X_OK)
        assert open(path, encoding="utf-8").readline() == "#!/bin/bash\n"
