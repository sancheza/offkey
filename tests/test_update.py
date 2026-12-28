"""Tests for core/update.py. No SSH connection is made."""

import shutil
import subprocess
import sys

import pytest

from core import devices, update


@pytest.fixture(name="runs")
def fixture_runs(monkeypatch):
    calls = []

    def run(command, **_kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(update.subprocess, "run", run)
    return calls


def test_logs_in_as_root_and_leaves_the_key_to_ssh(runs):
    devices.save(devices.Device("bato", "bato.local"))
    assert update.update("bato") == 0
    assert runs[0][:-1] == ["ssh", "-l", "root", "-t", "--", "bato.local"]


def test_user_and_key_can_be_named(runs):
    devices.save(devices.Device("pi", "pi.local"))
    assert update.update("pi", user="me", key="/k", terminal=False) == 0
    assert runs[0][:-1] == ["ssh", "-l", "me", "-i", "/k", "-o", "IdentitiesOnly=yes",
                            "--", "pi.local"]


def test_dry_run_connects_to_nothing(runs, capsys):
    devices.save(devices.Device("pi", "pi.local"))
    assert update.update("pi", dry_run=True) == 0
    assert not runs
    assert "batocera-services" in capsys.readouterr().out


def test_a_chromecast_is_refused(runs):
    devices.save(devices.Device("tv", "tv.local", "chromecast"))
    with pytest.raises(ValueError):
        update.update("tv")
    assert not runs


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_the_remote_script_is_valid_bash():
    subprocess.run(["bash", "-n", "-c", update.REMOTE_SCRIPT], check=True)
