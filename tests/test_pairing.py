"""Pairing over loopback: right code, wrong code, attempt limit, key file."""

import os
import socket
import stat
import threading

import pytest

from core import pairing


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def start_server(tmp_path, code="123456", **kwargs):
    port = free_port()
    psk_file = str(tmp_path / "psk")
    result = {}
    messages = []

    def run():
        result["ok"] = pairing.serve("127.0.0.1", port, code, psk_file,
                                     say=messages.append, **kwargs)

    thread = threading.Thread(target=run)
    thread.start()
    # Wait until the listener accepts.
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.05).close()
            break
        except OSError:
            threading.Event().wait(0.02)
    return port, psk_file, thread, result, messages


def test_correct_code_pairs_and_writes_same_key(tmp_path):
    port, psk_file, thread, result, _ = start_server(tmp_path, attempts=5)
    psk = pairing.pair_with("127.0.0.1", port, "123456")
    thread.join(5)
    assert result["ok"] is True
    with open(psk_file, encoding="ascii") as handle:
        assert bytes.fromhex(handle.read().strip()) == psk
    assert len(psk) == 32


def test_key_file_is_private(tmp_path):
    port, psk_file, thread, _, _ = start_server(tmp_path, attempts=5)
    pairing.pair_with("127.0.0.1", port, "123456")
    thread.join(5)
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(psk_file).st_mode) == 0o600


def test_wrong_code_fails_and_writes_nothing(tmp_path):
    port, psk_file, thread, result, messages = start_server(tmp_path, attempts=2)
    with pytest.raises(pairing.PairingError):
        pairing.pair_with("127.0.0.1", port, "000000")
    # A correct attempt still works within the allowed attempts.
    psk = pairing.pair_with("127.0.0.1", port, "123456")
    thread.join(5)
    assert result["ok"] is True and len(psk) == 32
    assert any("wrong code" in m for m in messages)


def test_window_closes_after_too_many_wrong_codes(tmp_path):
    port, psk_file, thread, result, messages = start_server(tmp_path, attempts=2)
    for _ in range(2):
        with pytest.raises(pairing.PairingError):
            pairing.pair_with("127.0.0.1", port, "999999")
    thread.join(5)
    assert result["ok"] is False
    assert not os.path.exists(psk_file)
    assert any("too many" in m for m in messages)


def test_window_expires(tmp_path):
    _port, psk_file, thread, result, messages = start_server(tmp_path, window_s=0.3)
    thread.join(5)
    assert result["ok"] is False
    assert not os.path.exists(psk_file)
    assert any("closed" in m for m in messages)


def test_junk_connection_does_not_use_an_attempt(tmp_path):
    port, _psk_file, thread, result, _ = start_server(tmp_path, attempts=1)
    junk = socket.create_connection(("127.0.0.1", port))
    junk.sendall(b"GET / HTTP/1.1\r\n\r\n" + b"x" * 40)
    junk.close()
    psk = pairing.pair_with("127.0.0.1", port, "123456")
    thread.join(5)
    assert result["ok"] is True and len(psk) == 32


def test_client_rejects_bad_code_format_and_unreachable_pi():
    with pytest.raises(pairing.PairingError):
        pairing.pair_with("127.0.0.1", 1, "12ab56")
    with pytest.raises(pairing.PairingError):
        pairing.pair_with("127.0.0.1", free_port(), "123456")


def test_generated_codes_are_six_digits():
    for _ in range(50):
        assert pairing.valid_code(pairing.generate_code())
