"""The Chromecast target, with the Android TV library replaced by a fake."""

import argparse
import datetime
import sys
import types

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from core import chromecast, config, keymap, scan, sender_setup, tui

K = keymap.LINUX


class FakeRemote:
    """Records what would be sent to the device."""

    instances = []

    def __init__(self, name, certfile, keyfile, host):
        self.sent = []
        self.host = host
        self.available = None
        FakeRemote.instances.append(self)

    def add_is_available_updated_callback(self, callback):
        self.available = callback

    async def async_connect(self):
        pass

    def keep_reconnecting(self, invalid_auth_callback=None):
        pass

    def disconnect(self):
        pass

    def send_key_command(self, name, direction):
        self.sent.append((name, direction))

    def send_text(self, text):
        self.sent.append(("text", text))


@pytest.fixture
def library(monkeypatch):
    module = types.ModuleType("androidtvremote2")
    module.AndroidTVRemote = FakeRemote
    for name in ("InvalidAuth", "CannotConnect", "ConnectionClosed"):
        setattr(module, name, type(name, (Exception,), {}))
    FakeRemote.instances = []
    monkeypatch.setitem(sys.modules, "androidtvremote2", module)
    return module


def typed(library, *events):
    """Feed (key name, down) events to a connected link; return what was sent."""
    link = chromecast.ChromecastLink("tv")
    link.start()
    assert link.wait_connected(2)
    for name, down in events:
        link.key(K[name], down)
    link.stop()
    return FakeRemote.instances[-1].sent


def tap(name):
    return [(name, True), (name, False)]


def test_characters_go_as_text_with_shift_applied(library):
    events = [*tap("a"), ("leftshift", True), *tap("b"), *tap("1"),
              ("leftshift", False), *tap("space"), *tap("slash")]
    assert typed(library, *events) == [("text", t) for t in ("a", "B", "!", " ", "/")]


def test_control_keys_are_held_while_the_key_is_down(library):
    assert typed(library, *tap("backspace"), *tap("esc")) == [
        ("DEL", "START_LONG"), ("DEL", "END_LONG"),
        ("BACK", "START_LONG"), ("BACK", "END_LONG")]


def test_a_held_key_is_released_on_stop(library):
    assert typed(library, ("down", True)) == [
        ("DPAD_DOWN", "START_LONG"), ("DPAD_DOWN", "END_LONG")]


def test_shortcuts_with_command_modifiers_type_nothing(library):
    for modifier in ("leftctrl", "leftalt", "leftmeta"):
        assert typed(library, (modifier, True), *tap("c"), (modifier, False)) == []


def test_every_mapped_key_has_a_linux_code():
    assert chromecast.CHARACTERS[K["a"]] == ("a", "A")
    assert not set(chromecast.CHARACTERS) & set(chromecast.ANDROID_KEYS)


def certificate(common_name):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, common_name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1).not_valid_before(now)
            .not_valid_after(now + datetime.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


def test_only_an_android_tv_certificate_names_a_model():
    ours = certificate("atvremote/build/board/Chromecast/00:11:22:33:44:55")
    assert scan.model_in_certificate(ours) == "Chromecast"
    assert scan.model_in_certificate(certificate("printer.local")) is None
    assert scan.model_in_certificate(b"junk") is None


def test_target_kind_order(monkeypatch):
    monkeypatch.setattr(scan, "android_tv_model", lambda host: "Chromecast" if host == "tv" else None)
    cfg = {"target": {"host": "saved", "type": "chromecast"}}
    args = argparse.Namespace(type=None)
    assert sender_setup.target_kind(args, cfg, "saved") == "chromecast"
    assert sender_setup.target_kind(args, cfg, "tv") == "chromecast"
    assert sender_setup.target_kind(args, cfg, "pi") == "offkeyd"
    assert sender_setup.target_kind(argparse.Namespace(type="offkeyd"), cfg, "tv") == "offkeyd"
    with pytest.raises(ValueError):
        sender_setup.target_kind(args, {"target": {"host": "x", "type": "tv"}}, "x")


def test_pairing_saves_a_chromecast_config(tmp_path, monkeypatch):
    paired = []
    monkeypatch.setattr(chromecast, "pair", lambda host, ask: paired.append(host))
    path = tmp_path / "offkey.toml"
    args = argparse.Namespace(host="tv", type="chromecast", config=str(path), port=None,
                              psk_file=None, pair_port=7879, scan_network=None)
    assert sender_setup.pair(args) == 0
    assert paired == ["tv"]
    assert config.load(str(path))["target"] == {"host": "tv", "type": "chromecast"}


def test_switching_the_saved_target_changes_its_type(tmp_path):
    path = tmp_path / "offkey.toml"
    path.write_text('[target]\nhost = "pi"\nport = 7878\n', encoding="utf-8")
    config.set_target_host(str(path), "tv", "chromecast")
    assert config.load(str(path))["target"] == {"host": "tv", "type": "chromecast", "port": 7878}
    config.set_target_host(str(path), "pi", "offkeyd")
    assert config.load(str(path))["target"]["type"] == "offkeyd"


def test_the_screen_names_the_chromecast_and_shows_no_latency():
    snap = tui.Snapshot(version="0", host="tv", port=6466, connected=True, state="armed",
                        latch_name="", toggle_text="t", panic_text="p", kind="chromecast")
    text = "\n".join("".join(part for part, _ in line) for line in tui.build_lines(snap, 30))
    assert "Chromecast" in text and "Latency" not in text and "Pi" not in text
