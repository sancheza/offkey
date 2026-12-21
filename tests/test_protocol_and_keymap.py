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
