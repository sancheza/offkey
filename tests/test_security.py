"""Attacks on the encrypted channel: eavesdropping, tampering, replay, reflection.

Each test plays the attacker against a running Daemon over loopback and checks
that nothing reaches the virtual keyboard and held keys are released.
"""

import socket
import struct
import threading
import time

import pytest

from core import protocol, secure_channel
from core.daemon import Daemon
from tests.fakes import FakeSink

PSK = secure_channel.hashlib.sha256(b"security").digest()


class Recorder:
    """Socket wrapper that records the bytes sent and received."""

    def __init__(self, sock):
        self._sock = sock
        self.sent = bytearray()
        self.received = bytearray()

    def sendall(self, data):
        self.sent += data
        self._sock.sendall(data)

    def recv(self, size):
        data = self._sock.recv(size)
        self.received += data
        return data

    def __getattr__(self, name):
        return getattr(self._sock, name)


@pytest.fixture
def server():
    sink = FakeSink()
    daemon = Daemon(sink, PSK, timeout_s=1.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    yield daemon, sink
    daemon.stop()


def connect(daemon, psk=PSK):
    raw = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    recorder = Recorder(raw)
    return secure_channel.connect_handshake(recorder, psk), recorder, raw


def key(seq, code, down):
    return protocol.Message(protocol.KEY, seq, code,
                            protocol.DOWN if down else protocol.UP, 0)


def wait_for(predicate, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def session_closed(raw):
    raw.settimeout(2)
    try:
        while raw.recv(4096):
            pass  # the server may send its nonce before it closes
        return True
    except ConnectionResetError:
        return True  # the server closed with unread data from us pending
    except (socket.timeout, OSError):
        return False


HANDSHAKE_SENT = len(protocol.MAGIC) + secure_channel.NONCE_SIZE


def test_traffic_hides_key_codes_and_does_not_repeat(server):
    daemon, _sink = server
    channel, recorder, _raw = connect(daemon)
    message = key(1, 30, True)
    channel.send(message)
    channel.send(key(2, 30, True))
    time.sleep(0.2)
    stream = bytes(recorder.sent)
    assert protocol.pack(message) not in stream
    frames = stream[HANDSHAKE_SENT:]
    size = 2 + secure_channel.MAX_FRAME
    chunks = [frames[i:i + size] for i in range(0, len(frames), size)]
    assert len(chunks) == len(set(chunks)) >= 3  # hello + two keys, all different


def test_every_frame_has_the_same_length(server):
    daemon, _sink = server
    channel, recorder, _raw = connect(daemon)
    channel.send(key(1, 30, True))
    channel.send(protocol.Message(protocol.PING, 2, 0, 0, 5))
    time.sleep(0.2)
    frames = bytes(recorder.sent)[HANDSHAKE_SENT:]
    assert len(frames) % (2 + secure_channel.MAX_FRAME) == 0


def test_tampered_frame_is_rejected_and_keys_released(server):
    daemon, sink = server
    channel, _recorder, raw = connect(daemon)
    channel.send(key(1, 29, True))
    assert wait_for(lambda: sink.events == [("down", 29)])
    # Encrypt the next message exactly as the channel would, flip one bit of
    # the ciphertext, and send it.
    counter = channel._send_counter  # pylint: disable=protected-access
    nonce = channel._nonce(counter)  # pylint: disable=protected-access
    ciphertext = bytearray(channel._send_aead.encrypt(  # pylint: disable=protected-access
        nonce, protocol.pack(key(2, 30, True)), None))
    ciphertext[3] ^= 0x01
    raw.sendall(struct.pack("<H", len(ciphertext)) + bytes(ciphertext))
    assert wait_for(lambda: ("up", 29) in sink.events)
    assert ("down", 30) not in sink.events
    assert session_closed(raw)


def test_replayed_frame_in_the_same_session_is_rejected(server):
    daemon, sink = server
    channel, recorder, raw = connect(daemon)
    before = len(recorder.sent)
    channel.send(key(1, 30, True))
    frame = bytes(recorder.sent[before:])
    assert wait_for(lambda: sink.events == [("down", 30)])
    raw.sendall(frame)  # same bytes again
    assert wait_for(lambda: ("up", 30) in sink.events)
    assert sink.events == [("down", 30), ("up", 30)]
    assert session_closed(raw)


def test_dropped_frame_breaks_the_session(server):
    daemon, sink = server
    channel, recorder, raw = connect(daemon)
    before = len(recorder.sent)
    channel.send(key(1, 30, True))          # sent but we pretend it was lost:
    lost = bytes(recorder.sent[before:])
    assert lost
    channel.send(key(2, 31, True))          # the server sees both, in order
    assert wait_for(lambda: len(sink.events) == 2)
    # Now skip a counter value: encrypt a frame, discard it, send the next.
    channel._send_counter += 1  # pylint: disable=protected-access
    channel.send(key(3, 32, True))
    assert wait_for(lambda: ("up", 30) in sink.events and ("up", 31) in sink.events)
    assert ("down", 32) not in sink.events


def test_recorded_session_cannot_be_replayed_on_a_new_connection(server):
    daemon, sink = server
    channel, recorder, _raw = connect(daemon)
    channel.send(key(1, 30, True))
    channel.send(key(2, 30, False))
    assert wait_for(lambda: len(sink.events) == 2)
    recorded = bytes(recorder.sent)
    sink.events.clear()
    attacker = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    attacker.sendall(recorded)
    assert session_closed(attacker)
    time.sleep(0.2)
    assert sink.events == []


def test_wrong_key_is_rejected_without_reaching_the_keyboard(server):
    daemon, sink = server
    with pytest.raises((secure_channel.ChannelClosed, secure_channel.AuthenticationError)):
        connect(daemon, psk=b"\x07" * 32)
    assert sink.events == []


def test_server_frames_cannot_be_reflected_back(server):
    daemon, sink = server
    channel, recorder, raw = connect(daemon)
    channel.send(protocol.Message(protocol.PING, 1, 0, 0, 9))
    channel.recv()
    reply = bytes(recorder.received)[secure_channel.NONCE_SIZE:]  # after the server nonce
    assert reply
    raw.sendall(reply)  # the server's own frames, sent back to it
    assert session_closed(raw)
    assert sink.events == []


def test_garbage_before_the_handshake_is_ignored(server):
    daemon, sink = server
    junk = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    junk.sendall(b"\x00" * 64)
    assert session_closed(junk)
    junk2 = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    junk2.sendall(protocol.MAGIC + b"\x01" * 16 + struct.pack("<H", 32) + b"\x00" * 32)
    assert session_closed(junk2)
    assert sink.events == []


def test_two_sessions_use_different_keys(server):
    daemon, _sink = server
    first, rec1, _ = connect(daemon)
    first.send(key(1, 30, True))
    second, rec2, _ = connect(daemon)
    second.send(key(1, 30, True))
    time.sleep(0.2)
    frames1 = bytes(rec1.sent)[HANDSHAKE_SENT:]
    frames2 = bytes(rec2.sent)[HANDSHAKE_SENT:]
    assert frames1[:34] != frames2[:34]
