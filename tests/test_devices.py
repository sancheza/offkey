"""The saved device list and how the sender uses it."""

import os
import threading

import pytest

from core import devices, paths, secure_channel, sender_setup, tui
from core.client import Client
from core.daemon import Daemon
from tests.fakes import FakeSink
from tests.test_cli import offkey


def parse(*argv):
    return offkey.build_parser().parse_args(list(argv))


def saved(name, host):
    key = devices.key_file(name)
    os.makedirs(os.path.dirname(key), exist_ok=True)
    assert offkey.init_key(key, False) == 0
    devices.save(devices.Device(name, host, psk_file=key))
    return key


def test_save_load_default_and_remove():
    first = saved("one", "one.local")
    second = saved("two", "two.local")
    default, found = devices.load()
    assert (default, list(found)) == ("one", ["one", "two"])
    devices.set_default("two")
    devices.remove("two")
    assert devices.load()[0] == "one"
    assert os.path.exists(first) and not os.path.exists(second)
    with pytest.raises(ValueError, match="no device called two"):
        devices.get("two")


@pytest.mark.parametrize("name", ["", "Kitchen", "a b", "a.b", "-x", "x" * 33, "a\n"])
def test_bad_names_are_refused(name):
    with pytest.raises(ValueError):
        devices.check_name(name)


def test_names_made_from_hosts_are_unique(monkeypatch):
    def no_name(_address):
        raise OSError("no name")

    monkeypatch.setattr(devices.socket, "gethostbyaddr", no_name)
    assert devices.name_for("Kitchen.home.lan", ()) == "kitchen"
    assert devices.name_for("kitchen", {"kitchen"}) == "kitchen-2"
    assert devices.name_for("192.168.0.9", ()) == "device"


def test_an_address_is_named_after_its_hostname(monkeypatch):
    monkeypatch.setattr(devices.socket, "gethostbyaddr",
                        lambda address: ("batocera.home.lan", [], [address]))
    assert devices.name_for("192.168.0.9", ()) == "batocera"


def test_an_existing_config_is_imported_with_its_key():
    os.makedirs(paths.config_dir(), exist_ok=True)
    with open(paths.default_config_file(), "w", encoding="utf-8") as handle:
        handle.write('[target]\nhost = "pi.local"\n')
    devices.import_config_target()
    assert devices.get("pi") == devices.Device("pi", "pi.local", psk_file=paths.default_psk_file())


def test_a_name_selects_that_device_and_its_key():
    saved("one", "one.local")
    two = saved("two", "two.local")
    assert offkey.load_settings(parse())["host"] == "one.local"
    settings = offkey.load_settings(parse("two"))
    assert settings["host"] == "two.local"
    assert settings["psk"] == secure_channel.load_psk_file(two)


def test_pairing_a_second_device_keeps_the_first_key(monkeypatch):
    keys = iter(["11" * 32, "22" * 32])

    def fake_pair(args, host, psk_file):
        os.makedirs(os.path.dirname(psk_file), exist_ok=True)
        with open(psk_file, "w", encoding="ascii") as handle:
            handle.write(next(keys))
        return 0

    monkeypatch.setattr(sender_setup, "_pair_offkeyd", fake_pair)
    monkeypatch.setattr(sender_setup.scan, "android_tv_model", lambda host: None)
    for name in ("one", "two"):
        assert sender_setup.pair(parse("--pair", "--host", f"{name}.local", "--name", name)) == 0
    one, two = devices.get("one"), devices.get("two")
    assert one.psk_file != two.psk_file
    with open(one.psk_file, encoding="ascii") as handle:
        assert handle.read() == "11" * 32


def test_switching_clears_options_meant_for_the_old_target():
    saved("two", "two.local")
    args = parse("--host", "one.local", "--port", "9000")
    assert offkey.switch_target(args, "@two") == 0
    assert (args.device, args.host, args.port) == ("two", None, None)


def test_scan_pick_of_a_saved_device_asks_nothing():
    saved("two", "two.local")
    args = parse()
    assert offkey.switch_target(args, "two.local") == 0
    assert args.device == "two"


def test_number_keys_pick_another_saved_device():
    snap = tui.Snapshot(version="0", host="h", port=1, connected=True, state="disarmed",
                        latch_name="", toggle_text="t", panic_text="p",
                        device="one", devices=[("one", "offkeyd", "a"), ("two", "chromecast", "b")])
    assert tui.device_for_key(snap, ord("2")) == "two"
    assert tui.device_for_key(snap, ord("1")) == ""
    assert tui.device_for_key(snap, ord("3")) == ""


def test_list_and_remove_from_the_command_line(capsys):
    saved("one", "one.local")
    assert offkey.main(["--list"]) == 0
    assert "* 1  one" in capsys.readouterr().out
    assert offkey.main(["--remove", "one", "--dry-run"]) == 0
    assert devices.get("one")
    assert offkey.main(["--remove", "one"]) == 0
    assert devices.load() == ("", {})
    assert offkey.main(["one"]) == 1


def test_sender_connects_to_a_named_device(monkeypatch):
    key = saved("one", "127.0.0.1")
    daemon = Daemon(FakeSink(), secure_channel.load_psk_file(key), timeout_s=2.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    port = daemon.port
    devices.save(devices.get("one")._replace(port=port))
    seen = {}
    monkeypatch.setattr(offkey, "run_sender", lambda args, settings: (0, seen.update(settings)))
    try:
        assert offkey.main(["one"]) == 0
    finally:
        daemon.stop()
    assert (seen["device"], seen["port"]) == ("one", port)


def test_the_screen_lists_saved_devices():
    saved("one", "one.local")
    saved("two", "two.local")
    settings = offkey.load_settings(parse("two"))
    link = Client(settings["host"], settings["port"], settings["psk"])
    ctl = type("Ctl", (), {"state": "disarmed"})()
    snap = offkey.make_snapshot(settings, link, ctl)([])
    text = "\n".join("".join(part for part, _ in line) for line in tui.build_lines(snap, 30))
    assert "1  one  offkeyd     one.local" in text
    assert "2  two  offkeyd     two.local   (current)" in text


def test_a_scanned_address_finds_the_device_saved_by_name(monkeypatch):
    table = {"tv": "10.0.0.5", "10.0.0.5": "10.0.0.5", "10.0.0.6": "10.0.0.6"}

    def resolve(host, *_):
        if host not in table:
            raise OSError("unknown")
        return [(None, None, None, "", (table[host], 0))]

    monkeypatch.setattr(devices.socket, "getaddrinfo", resolve)
    devices.save(devices.Device("gone", "no-such-host", "chromecast"))
    devices.save(devices.Device("cast", "tv", "chromecast"))
    assert devices.find_host("10.0.0.5").name == "cast"
    assert devices.find_host("10.0.0.6") is None
    args = parse()
    assert offkey.switch_target(args, "10.0.0.5") == 0
    assert args.device == "cast"


def test_arrows_and_enter_choose_a_device_only_while_disarmed():
    snap = tui.Snapshot(version="0", host="h", port=1, connected=True, state="disarmed",
                        latch_name="", toggle_text="t", panic_text="p", device="one",
                        devices=[("one", "offkeyd", "a"), ("two", "chromecast", "b")])
    down, up, enter = tui.curses.KEY_DOWN, tui.curses.KEY_UP, 10
    assert tui.move_selection(snap, 0, down) == (1, "")
    assert tui.move_selection(snap, 0, up) == (1, "")  # wraps
    assert tui.move_selection(snap, 1, enter) == (1, "two")
    assert tui.move_selection(snap, 0, enter) == (0, "")  # already connected
    for state in ("armed", "paused"):
        other = tui.replace(snap, state=state)
        assert tui.move_selection(other, 1, enter) == (1, "")
    marked = tui.build_lines(tui.replace(snap, selected=1), 30)
    assert any(line and line[0][0].startswith("> 2  two") for line in marked)
