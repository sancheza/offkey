"""ensure_env: check, rebuild and retry logic (no network, no real rebuild)."""

import ast
import importlib.util
import os
import sys

import pytest

SPEC = importlib.util.spec_from_file_location(
    "ensure_env", os.path.join(os.path.dirname(__file__), "..", "scripts", "ensure_env.py"))
ensure_env = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ensure_env)


def repo_with_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text("cryptography\n", encoding="utf-8")
    return str(tmp_path)


def test_working_environment_is_left_alone(tmp_path, monkeypatch, capsys):
    repo = repo_with_requirements(tmp_path)
    monkeypatch.setattr(ensure_env, "env_works", lambda r: True)
    monkeypatch.setattr(ensure_env, "build_venv", lambda r: pytest.fail("rebuilt"))
    assert ensure_env.main(["--repo", repo]) == 0
    assert "environment ok" in capsys.readouterr().out


def test_check_only_reports_without_rebuilding(tmp_path, monkeypatch):
    repo = repo_with_requirements(tmp_path)
    monkeypatch.setattr(ensure_env, "env_works", lambda r: False)
    monkeypatch.setattr(ensure_env, "build_venv", lambda r: pytest.fail("rebuilt"))
    assert ensure_env.main(["--repo", repo, "--check"]) == 1


def test_broken_environment_is_rebuilt(tmp_path, monkeypatch, capsys):
    repo = repo_with_requirements(tmp_path)
    state = {"built": False}
    monkeypatch.setattr(ensure_env, "env_works", lambda r: state["built"])
    monkeypatch.setattr(ensure_env, "build_venv", lambda r: state.update(built=True))
    monkeypatch.setattr(ensure_env, "pip", lambda r, *a: True)
    assert ensure_env.main(["--repo", repo]) == 0
    assert "environment created" in capsys.readouterr().out
    assert not os.path.exists(os.path.join(repo, ".ensure_env.lock"))


def test_install_retries_until_the_network_is_back(tmp_path, monkeypatch):
    repo = repo_with_requirements(tmp_path)
    calls = {"n": 0}

    def flaky_pip(_repo, *_args):
        calls["n"] += 1
        return calls["n"] > 4  # first two attempts (two pip calls each) fail

    monkeypatch.setattr(ensure_env, "pip", flaky_pip)
    monkeypatch.setattr(ensure_env.time, "sleep", lambda s: None)
    assert ensure_env.install(repo, wait_s=600) is True


def test_install_gives_up_after_the_wait(tmp_path, monkeypatch, capsys):
    repo = repo_with_requirements(tmp_path)
    monkeypatch.setattr(ensure_env, "env_works", lambda r: False)
    monkeypatch.setattr(ensure_env, "build_venv", lambda r: None)
    monkeypatch.setattr(ensure_env, "pip", lambda r, *a: False)
    monkeypatch.setattr(ensure_env.time, "sleep", lambda s: None)
    assert ensure_env.main(["--repo", repo, "--wait", "0"]) == 1
    assert "could not install" in capsys.readouterr().err
    assert not os.path.exists(os.path.join(repo, ".ensure_env.lock"))


def test_a_second_rebuild_waits_then_gives_up(tmp_path, monkeypatch):
    repo = repo_with_requirements(tmp_path)
    os.mkdir(os.path.join(repo, ".ensure_env.lock"))
    monkeypatch.setattr(ensure_env, "env_works", lambda r: False)
    monkeypatch.setattr(ensure_env.time, "sleep", lambda s: None)
    assert ensure_env.main(["--repo", repo, "--wait", "0"]) == 1


def test_a_stale_lock_is_taken_over(tmp_path, monkeypatch):
    repo = repo_with_requirements(tmp_path)
    lock_path = os.path.join(repo, ".ensure_env.lock")
    os.mkdir(lock_path)
    old = 0
    os.utime(lock_path, (old, old))
    assert ensure_env.Lock(repo).acquire(0) is True


def test_environment_check_uses_the_environment_python(tmp_path):
    assert ensure_env.env_works(str(tmp_path)) is False  # no .venv at all
    assert ensure_env.venv_python("/r").endswith(
        os.path.join("bin", "python") if os.name != "nt" else "python.exe")


def test_a_real_working_environment_passes_the_check():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.exists(ensure_env.venv_python(repo)):
        pytest.skip("no .venv in this checkout (CI installs into the system Python)")
    assert ensure_env.env_works(repo) is True
    assert sys.version_info >= (3, 11)


def test_an_old_python_is_named_and_nothing_is_rebuilt(tmp_path, monkeypatch, capsys):
    repo = repo_with_requirements(tmp_path)
    monkeypatch.setattr(ensure_env, "MIN_PYTHON", (99, 0))
    monkeypatch.setattr(ensure_env, "env_works", lambda r: False)
    monkeypatch.setattr(ensure_env, "build_venv", lambda r: pytest.fail("rebuilt"))
    assert ensure_env.main(["--repo", repo]) == 1
    assert "needs Python 99.0 or later" in capsys.readouterr().err


def test_the_script_parses_on_the_old_python_it_has_to_refuse():
    with open(ensure_env.__file__, encoding="utf-8") as handle:
        ast.parse(handle.read(), feature_version=(3, 7))
