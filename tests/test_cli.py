"""The command-line scripts: flags, errors, key creation and the sender wiring."""

import importlib.util
import os
import signal
import stat
import subprocess
import sys
import threading
import time

import pytest

from core import capture, keymap, secure_channel
from core.daemon import Daemon
from tests.fakes import FakeSink

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    spec = importlib.util.spec_from_file_location(
        f"offkey_script_{name}", os.path.join(ROOT, "scripts", f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


offkey = load("offkey")
offkeyd = load("offkeyd")


@pytest.mark.parametrize("name", ["offkey", "offkeyd", "ensure_env"])
@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_every_script_answers_version_and_help(tmp_path, name, flag):
    script = os.path.join(ROOT, "scripts", f"{name}.py")
    out = subprocess.run([sys.executable, script, flag], capture_output=True,
                         text=True, check=True, cwd=str(tmp_path)).stdout
    assert name in out


def test_init_key_dry_run_writes_nothing(tmp_path, capsys):
    path = tmp_path / "psk"
    assert offkey.main(["--init-key", str(path), "--dry-run"]) == 0
    assert not path.exists()
    assert "dry run" in capsys.readouterr().out


def test_init_key_writes_a_private_key_and_never_overwrites(tmp_path, capsys):
    path = tmp_path / "keys" / "psk"
    assert offkey.main(["--init-key", str(path)]) == 0
    assert secure_channel.load_psk_file(str(path))
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    first = path.read_text(encoding="ascii")
    assert offkey.main(["--init-key", str(path)]) == 1
    assert path.read_text(encoding="ascii") == first
    assert "not overwriting" in capsys.readouterr().err


def test_sender_without_a_target_says_what_to_run(capsys):
    assert offkey.main([]) == 1
    assert "no target address" in capsys.readouterr().err


def test_daemon_without_a_key_file_setting_fails(capsys):
    assert offkeyd.main([]) == 1
    assert "pre-shared key file is required" in capsys.readouterr().err


def test_daemon_exits_when_the_virtual_keyboard_cannot_open(tmp_path, monkeypatch):
    monkeypatch.setattr(offkeyd, "open_sink", lambda name: None)
    monkeypatch.setattr("core.log_format.setup", lambda level: None)
    assert offkeyd.main(["--psk-file", str(tmp_path / "psk")]) == 1


def test_sender_forwards_captured_keys_to_the_target(tmp_path, monkeypatch):
    """offkey.py end to end, with the operating system's capture replaced."""
    path = tmp_path / "psk"
    assert offkey.main(["--init-key", str(path)]) == 0
    sink = FakeSink()
    daemon = Daemon(sink, secure_channel.load_psk_file(str(path)), timeout_s=2.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    handlers = {}
    monkeypatch.setattr(offkey.signal, "signal", handlers.__setitem__)
    monkeypatch.setattr("core.log_format.setup", lambda level: None)
    stopped = []

    class FakeCapture:
        def __init__(self, on_key, _is_forwarding):
            self.on_key = on_key

        def start(self):
            threading.Thread(target=self.type_keys, daemon=True).start()

        def type_keys(self):
            chord = [keymap.resolve_key(n)
                     for n in ("leftctrl", "leftalt", "leftmeta", "k")]
            deadline = time.monotonic() + 5
            # Press the toggle chord until the link is up and it arms.
            while time.monotonic() < deadline and not sink.events:
                for code in chord:
                    self.on_key(code, True)
                for code in reversed(chord):
                    self.on_key(code, False)
                self.on_key(keymap.resolve_key("a"), True)
                self.on_key(keymap.resolve_key("a"), False)
                time.sleep(0.1)
            handlers[signal.SIGTERM](signal.SIGTERM, None)

        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(capture, "create", FakeCapture)
    try:
        status = offkey.main(["--host", "127.0.0.1", "--port", str(daemon.port),
                              "--psk-file", str(path), "--plain",
                              "--stats-interval", "0"])
    finally:
        daemon.stop()
    assert status == 0
    assert ("down", keymap.resolve_key("a")) in sink.events
    assert stopped == [True]
