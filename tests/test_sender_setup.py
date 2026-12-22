"""Interactive setup flows with scripted answers (no terminal, no network)."""

import argparse
import threading

import pytest

from core import config, scan, secure_channel, sender_setup
from core.daemon import Daemon
from tests.fakes import FakeSink

PSK = secure_channel.hashlib.sha256(b"setup").digest()


def args_for(tmp_path, **extra):
    base = dict(host=None, port=None, config=str(tmp_path / "offkey.toml"),
                psk_file=str(tmp_path / "psk"), pair_port=7879, scan_network=None)
    base.update(extra)
    return argparse.Namespace(**base)


def answers(monkeypatch, *values):
    queue = list(values)
    monkeypatch.setattr("builtins.input", lambda prompt="": queue.pop(0))
    return queue


@pytest.fixture
def daemon():
    d = Daemon(FakeSink(), PSK, timeout_s=1.0)
    d.listen("127.0.0.1", 0)
    threading.Thread(target=d.serve_forever, daemon=True).start()
    yield d
    d.stop()


FOUND = [scan.Found("192.168.0.10", "batocera.home"), scan.Found("192.168.0.20", "")]


def test_pick_by_number(monkeypatch):
    answers(monkeypatch, "2")
    assert sender_setup.pick_from_list(FOUND) == "192.168.0.20"


def test_pick_retries_a_bad_number_then_cancels(monkeypatch, capsys):
    answers(monkeypatch, "9", "abc", "")
    assert sender_setup.pick_from_list(FOUND) is None
    assert capsys.readouterr().out.count("Enter a number from 0 to 2") == 2


def test_pick_can_type_an_address(monkeypatch):
    answers(monkeypatch, "0", "my-pi.local")
    assert sender_setup.pick_from_list(FOUND) == "my-pi.local"


def test_scan_range_order_flag_then_config_then_detected(tmp_path, monkeypatch):
    toml = tmp_path / "offkey.toml"
    toml.write_text('[scan]\nnetwork = "10.1.2.0/24"\n', encoding="utf-8")
    assert str(sender_setup.scan_range(args_for(tmp_path))) == "10.1.2.0/24"
    assert str(sender_setup.scan_range(args_for(tmp_path, scan_network="172.16.0.0/24"))) == "172.16.0.0/24"
    toml.unlink()
    import ipaddress
    monkeypatch.setattr(scan, "detect_network", lambda: ipaddress.ip_network("192.168.7.0/24"))
    assert str(sender_setup.scan_range(args_for(tmp_path))) == "192.168.7.0/24"
    monkeypatch.setattr(scan, "detect_network", lambda: None)
    with pytest.raises(ValueError):
        sender_setup.scan_range(args_for(tmp_path))
    with pytest.raises(ValueError):
        sender_setup.scan_range(args_for(tmp_path, scan_network="10.0.0.0/16"))


def test_adopt_a_paired_target_saves_it_after_asking(tmp_path, monkeypatch, daemon):
    args = args_for(tmp_path, port=daemon.port)
    (tmp_path / "psk").write_text(PSK.hex() + "\n", encoding="ascii")
    (tmp_path / "psk").chmod(0o600)
    (tmp_path / "offkey.toml").write_text('[target]\nhost = "old"\n', encoding="utf-8")
    # The key is the sha256 of the raw bytes, so write raw bytes that hash to PSK's input.
    raw = b"\x11" * 32
    (tmp_path / "psk").write_text(raw.hex() + "\n", encoding="ascii")
    (tmp_path / "psk").chmod(0o600)
    d2 = Daemon(FakeSink(), secure_channel.hashlib.sha256(raw).digest(), 1.0)
    d2.listen("127.0.0.1", 0)
    threading.Thread(target=d2.serve_forever, daemon=True).start()
    try:
        args.port = d2.port
        answers(monkeypatch, "y")
        assert sender_setup.adopt_target(args, "127.0.0.1") == 0
        assert config.load(args.config)["target"]["host"] == "127.0.0.1"
    finally:
        d2.stop()


def test_adopt_declining_the_save_leaves_the_config(tmp_path, monkeypatch):
    raw = b"\x22" * 32
    (tmp_path / "psk").write_text(raw.hex() + "\n", encoding="ascii")
    (tmp_path / "psk").chmod(0o600)
    d = Daemon(FakeSink(), secure_channel.hashlib.sha256(raw).digest(), 1.0)
    d.listen("127.0.0.1", 0)
    threading.Thread(target=d.serve_forever, daemon=True).start()
    (tmp_path / "offkey.toml").write_text('[target]\nhost = "old"\n', encoding="utf-8")
    try:
        answers(monkeypatch, "n")
        assert sender_setup.adopt_target(args_for(tmp_path, port=d.port), "127.0.0.1") == 0
        assert config.load(str(tmp_path / "offkey.toml"))["target"]["host"] == "old"
    finally:
        d.stop()


def test_adopt_an_unpaired_target_can_be_declined(tmp_path, monkeypatch, daemon, capsys):
    (tmp_path / "psk").write_text(("33" * 32) + "\n", encoding="ascii")
    (tmp_path / "psk").chmod(0o600)
    answers(monkeypatch, "n")
    assert sender_setup.adopt_target(args_for(tmp_path, port=daemon.port), "127.0.0.1") == 0
    out = capsys.readouterr().out
    assert "not paired" in out and "stops working" in out
    assert not (tmp_path / "offkey.toml").exists()


def test_first_run_scans_picks_and_pairs(tmp_path, monkeypatch):
    monkeypatch.setattr(sender_setup.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sender_setup.paths, "default_config_file", lambda: str(tmp_path / "none.toml"))
    monkeypatch.setattr(sender_setup, "run_scan", lambda args: FOUND)
    seen = {}
    monkeypatch.setattr(sender_setup, "adopt_target", lambda args, host: seen.setdefault("host", host) and 0)
    answers(monkeypatch, "y", "1")
    assert sender_setup.first_run(args_for(tmp_path, config=None)) == 0
    assert seen["host"] == "192.168.0.10"


def test_first_run_with_nothing_found_asks_for_an_address(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sender_setup.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(sender_setup.paths, "default_config_file", lambda: str(tmp_path / "none.toml"))
    monkeypatch.setattr(sender_setup, "run_scan", lambda args: [])
    seen = {}
    monkeypatch.setattr(sender_setup, "adopt_target", lambda args, host: seen.setdefault("host", host) and 0)
    answers(monkeypatch, "y", "typed.local")
    assert sender_setup.first_run(args_for(tmp_path, config=None)) == 0
    assert seen["host"] == "typed.local"
    assert "No targets found" in capsys.readouterr().out


def test_scan_command_reports_nothing_found(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sender_setup, "run_scan", lambda args: [])
    assert sender_setup.scan_command(args_for(tmp_path)) == 1
    assert "No offkeyd targets found" in capsys.readouterr().out


def test_scan_command_prints_a_plain_list_without_a_terminal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sender_setup, "run_scan", lambda args: FOUND)
    monkeypatch.setattr(sender_setup.sys.stdin, "isatty", lambda: False, raising=False)
    assert sender_setup.scan_command(args_for(tmp_path)) == 0
    assert "192.168.0.10\tbatocera.home" in capsys.readouterr().out
