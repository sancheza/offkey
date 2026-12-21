import pytest

from core import keymap, protocol
from core.latency import LatencyStats


def test_round_trip():
    msg = protocol.Message(protocol.KEY, 7, 30, protocol.DOWN, 123456789)
    assert protocol.unpack(protocol.pack(msg)) == msg
    assert protocol.MESSAGE_SIZE == 16


@pytest.mark.parametrize("code", [0, 249, 272, 65535])
def test_rejects_non_keyboard_codes(code):
    data = protocol.pack(protocol.Message(protocol.KEY, 1, code, protocol.DOWN, 0))
    with pytest.raises(protocol.ProtocolError):
        protocol.unpack(data)


def test_rejects_bad_state_type_and_size():
    with pytest.raises(protocol.ProtocolError):
        protocol.unpack(protocol.pack(protocol.Message(protocol.KEY, 1, 30, 2, 0)))
    with pytest.raises(protocol.ProtocolError):
        protocol.unpack(protocol.pack(protocol.Message(99, 1, 30, 0, 0)))
    with pytest.raises(protocol.ProtocolError):
        protocol.unpack(b"short")


def test_every_mapped_code_is_a_valid_unique_key():
    codes = list(keymap.MAC_TO_LINUX.values())
    assert all(protocol.MIN_KEY_CODE <= c <= protocol.MAX_KEY_CODE for c in codes)
    assert len(codes) == len(set(codes))


@pytest.mark.parametrize("mac,linux", [
    (0, 30), (36, 28), (49, 57), (51, 14), (117, 111), (55, 125), (58, 56),
    (59, 29), (56, 42), (122, 59), (111, 88), (126, 103), (53, 1),
])
def test_known_mappings(mac, linux):
    assert keymap.mac_to_linux(mac) == linux


def test_iso_and_ansi_top_left_and_102nd():
    assert keymap.mac_to_linux(50, 40) == keymap.LINUX["grave"]
    assert keymap.mac_to_linux(10, 40) is None
    assert keymap.mac_to_linux(10, 41) == keymap.LINUX["grave"]
    assert keymap.mac_to_linux(50, 41) == keymap.LINUX["102nd"]


def test_unmapped_returns_none():
    assert keymap.mac_to_linux(63) is None


def test_resolve_chord():
    groups = keymap.resolve_chord(["ctrl", "k"])
    assert groups == [(29, 97), (37,)]
    with pytest.raises(ValueError):
        keymap.resolve_chord(["nonsense"])


def test_latency_percentiles():
    stats = LatencyStats()
    assert stats.summary() == {}
    for value in range(1, 101):
        stats.record(value * 1000)
    summary = stats.summary()
    assert summary["count"] == 100
    assert summary["p50_ms"] == pytest.approx(50, abs=1)
    assert summary["max_ms"] == 100


@pytest.mark.parametrize("scan,ext,vk,linux", [
    (0x1E, False, 0x41, 30),    # A
    (0x39, False, 0x20, 57),    # Space
    (0x1C, False, 0x0D, 28),    # Enter
    (0x1C, True, 0x0D, 96),     # keypad Enter
    (0x1D, False, 0xA2, 29),    # Left Control
    (0x1D, True, 0xA3, 97),     # Right Control
    (0x38, True, 0xA5, 100),    # Right Alt
    (0x5B, True, 0x5B, 125),    # Left Windows
    (0x48, True, 0x26, 103),    # Up arrow
    (0x48, False, 0x68, 72),    # keypad 8
    (0x53, True, 0x2E, 111),    # Delete
    (0x58, False, 0x7B, 88),    # F12
    (0x56, False, 0xE2, 86),    # ISO key left of Z
    (0x64, False, 0x7C, 183),   # F13 (by virtual key)
    (0x45, True, 0x90, 69),     # Num Lock
    (0x46, False, 0x91, 70),    # Scroll Lock
    (0x1D, False, 0x13, 119),   # Pause (by virtual key)
])
def test_windows_mapping(scan, ext, vk, linux):
    assert keymap.windows_to_linux(scan, ext, vk) == linux


def test_windows_unmapped_returns_none():
    assert keymap.windows_to_linux(0x7E, False, 0) is None
    assert keymap.windows_to_linux(0x70, True, 0) is None


def test_windows_plain_codes_are_all_valid_keys():
    for scan in range(1, 0x5A):
        code = keymap.windows_to_linux(scan, False, 0)
        if code is not None:
            assert protocol.MIN_KEY_CODE <= code <= protocol.MAX_KEY_CODE


def test_sender_config_round_trips_windows_paths(tmp_path):
    from core import config
    path = str(tmp_path / "offkey.toml")
    key = r"C:\Users\aaron\offkey\psk"
    assert config.write_sender_config(path, "pi.local", 7878, key) is True
    loaded = config.load(path)
    assert loaded["security"]["psk_file"] == key
    assert loaded["target"]["host"] == "pi.local"
    assert config.write_sender_config(path, "other", 1, key) is False


def test_key_file_mode_is_checked_except_on_windows(tmp_path, monkeypatch):
    from core import secure_channel
    path = tmp_path / "psk"
    path.write_text("ab" * 32 + "\n", encoding="ascii")
    path.chmod(0o644)
    monkeypatch.setattr(secure_channel, "_enforces_file_modes", lambda: True)
    with pytest.raises(ValueError):
        secure_channel.load_psk_file(str(path))
    monkeypatch.setattr(secure_channel, "_enforces_file_modes", lambda: False)
    assert len(secure_channel.load_psk_file(str(path))) == 32


def test_key_ack_message_round_trips():
    msg = protocol.Message(protocol.KEYACK, 3, 30, protocol.DOWN, 99)
    assert protocol.unpack(protocol.pack(msg)) == msg
