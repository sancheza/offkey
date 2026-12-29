"""Tests for core/install.py. No SSH connection is made."""

import os
import shutil
import socket
import subprocess
import sys
import threading

import pytest

from core import devices, install, pairing, secure_channel

needs_bash = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"),
                                reason="needs bash")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def fake_ssh(monkeypatch, code, scripts=None):
    """Replace the ssh command with one that runs `code` locally."""
    def command(*args):
        if scripts is not None:
            scripts.append(args[-1])
        return [sys.executable, "-c", code]

    monkeypatch.setattr(install.update, "ssh_command", command)


def test_pairs_with_the_code_the_target_prints_and_saves_it(tmp_path, monkeypatch):
    port = free_port()
    target_key = tmp_path / "target.psk"
    server = threading.Thread(
        target=pairing.serve, args=("127.0.0.1", port, "123456", str(target_key)),
        kwargs={"window_s": 10, "say": lambda line: None}, daemon=True)
    server.start()
    fake_ssh(monkeypatch, "print('Installing'); print('Pairing code: 123456')")
    monkeypatch.setattr(install.scan, "key_works", lambda *a: True)
    assert install.install("127.0.0.1", name="pi", pair_port=port) == 0
    server.join(5)
    saved = devices.get("pi")
    assert saved.host == "127.0.0.1"
    assert secure_channel.load_psk_file(saved.psk_file) == secure_channel.load_psk_file(
        str(target_key))


def test_a_service_that_does_not_answer_is_not_reported_as_installed(monkeypatch, capsys):
    path = devices.key_file("pi")
    pairing.write_psk_file(path, b"k" * 32)
    devices.save(devices.Device("pi", "pi.invalid", psk_file=path))
    answers = iter([True])  # paired before the install, silent after it
    monkeypatch.setattr(install.scan, "key_works", lambda *a: next(answers, False))
    monkeypatch.setattr(install, "CHECK_TRIES", 1)
    fake_ssh(monkeypatch, "pass")
    assert install.install("pi.invalid") == 1
    out = capsys.readouterr().out
    assert "does not answer" in out
    assert "Installed and paired" not in out


def test_a_failed_install_saves_nothing(monkeypatch, capsys):
    fake_ssh(monkeypatch, "raise SystemExit(1)")
    assert install.install("pi.invalid", name="pi") == 1
    assert "did not finish" in capsys.readouterr().out
    assert not devices.load()[1]


def test_a_working_pairing_is_kept(monkeypatch):
    path = devices.key_file("pi")
    pairing.write_psk_file(path, b"k" * 32)
    devices.save(devices.Device("pi", "pi.invalid", psk_file=path))
    scripts = []
    monkeypatch.setattr(install.scan, "key_works", lambda *a: True)
    fake_ssh(monkeypatch, "pass", scripts)
    assert install.install("pi.invalid") == 0
    assert scripts[0].startswith("pair_port=\n")


def test_dry_run_connects_to_nothing(monkeypatch, capsys):
    monkeypatch.setattr(install.subprocess, "Popen", lambda *a, **k: pytest.fail("connected"))
    assert install.install("pi.invalid", dry_run=True) == 0
    assert "would pair and save" in capsys.readouterr().out
    assert not devices.load()[1]


def test_a_name_used_by_another_target_is_refused():
    devices.save(devices.Device("pi", "one.invalid"))
    with pytest.raises(ValueError):
        install.install("two.invalid", name="pi")


@needs_bash
def test_the_remote_script_is_valid_bash():
    subprocess.run(["bash", "-n", "-c", install.remote_script(7879)], check=True)


@needs_bash
def test_an_old_python_stops_the_install_before_any_change(tmp_path):
    changed = tmp_path / "changed"
    stubs = {"systemctl": f"touch {changed}", "apt-get": f"touch {changed}",
             "sudo": f"touch {changed}",
             "python3": '[ "$1" = --version ] && echo "Python 3.7.3" && exit 0; exit 1'}
    for name, body in stubs.items():
        path = tmp_path / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)
    result = subprocess.run(
        [shutil.which("bash"), "-c", install.remote_script(7879)], capture_output=True,
        text=True, check=False, env={"PATH": f"{tmp_path}{os.pathsep}/usr/bin{os.pathsep}/bin"})
    assert result.returncode == 1
    assert "this target has: Python 3.7.3" in result.stderr
    assert not changed.exists()
