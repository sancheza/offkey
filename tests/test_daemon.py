import socket
import time

import pytest

from core import protocol, secure_channel
from core.daemon import Daemon
from tests.fakes import FakeSink

PSK = secure_channel.hashlib.sha256(b"test").digest()


@pytest.fixture
def running():
    sink = FakeSink()
    daemon = Daemon(sink, PSK, timeout_s=0.6)
    daemon.listen("127.0.0.1", 0)
    import threading
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    yield daemon, sink
    daemon.stop()


def connect(daemon, psk=PSK):
    sock = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return secure_channel.connect_handshake(sock, psk)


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


def test_key_events_reach_sink(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 30, True))
    ch.send(key(2, 30, False))
    assert wait_for(lambda: len(sink.events) == 2)
    assert sink.events == [("down", 30), ("up", 30)]
    ch.close()


def test_wrong_psk_is_rejected(running):
    daemon, sink = running
    with pytest.raises((secure_channel.ChannelClosed, secure_channel.AuthenticationError)):
        connect(daemon, psk=b"\x01" * 32)
    assert sink.events == []


def test_abrupt_disconnect_releases_keys(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 29, True))
    ch.send(key(2, 30, True))
    assert wait_for(lambda: len(sink.events) == 2)
    ch._sock.close()  # no goodbye: simulates SIGKILL of the sender
    assert wait_for(lambda: ("up", 29) in sink.events and ("up", 30) in sink.events)


def test_heartbeat_timeout_releases_keys(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 42, True))
    assert wait_for(lambda: sink.events == [("down", 42)])
    # Socket stays open but silent.
    assert wait_for(lambda: ("up", 42) in sink.events, timeout=3)
    ch.close()


def test_ping_gets_pong_and_keeps_session(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 30, True))
    for i in range(2, 8):
        ch.send(protocol.Message(protocol.PING, i, 0, 0, i))
        reply = ch.recv()
        assert reply.type == protocol.PONG and reply.ts_us == i
        time.sleep(0.2)
    assert ("up", 30) not in sink.events  # 1.2 s elapsed, > timeout, still alive
    ch.close()


def test_new_session_replaces_old_and_releases_its_keys(running):
    daemon, sink = running
    first = connect(daemon)
    first.send(key(1, 29, True))
    assert wait_for(lambda: sink.events == [("down", 29)])
    second = connect(daemon)
    assert wait_for(lambda: ("up", 29) in sink.events)
    second.send(key(1, 30, True))
    assert wait_for(lambda: ("down", 30) in sink.events)
    second.close()


def test_stale_sequence_is_ignored(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(5, 30, True))
    ch.send(key(3, 31, True))
    ch.send(key(6, 30, False))
    assert wait_for(lambda: len(sink.events) == 2)
    assert sink.events == [("down", 30), ("up", 30)]
    ch.close()


def test_release_all_message(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 29, True))
    ch.send(protocol.Message(protocol.RELEASE_ALL, 2, 0, 0, 0))
    assert wait_for(lambda: ("up", 29) in sink.events)
    ch.close()


def test_invalid_code_ends_session_and_releases(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 29, True))
    assert wait_for(lambda: sink.events == [("down", 29)])
    ch.send(protocol.Message(protocol.KEY, 2, 300, protocol.DOWN, 0))
    assert wait_for(lambda: ("up", 29) in sink.events)
    ch._sock.close()


def test_bye_releases_keys(running):
    daemon, sink = running
    ch = connect(daemon)
    ch.send(key(1, 29, True))
    ch.send(protocol.Message(protocol.BYE, 2, 0, 0, 0))
    assert wait_for(lambda: ("up", 29) in sink.events)


def test_psk_function_is_read_for_every_connection():
    sink = FakeSink()
    keys = {"current": PSK}
    daemon = Daemon(sink, lambda: keys["current"], timeout_s=0.6)
    daemon.listen("127.0.0.1", 0)
    import threading
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    try:
        first = connect(daemon, psk=PSK)
        first.close()
        keys["current"] = b"\x02" * 32
        with pytest.raises((secure_channel.ChannelClosed, secure_channel.AuthenticationError)):
            connect(daemon, psk=PSK)
        second = connect(daemon, psk=b"\x02" * 32)
        second.close()
    finally:
        daemon.stop()


def test_missing_key_rejects_without_crashing():
    def no_key():
        raise OSError("no such file")
    sink = FakeSink()
    daemon = Daemon(sink, no_key, timeout_s=0.6)
    daemon.listen("127.0.0.1", 0)
    import threading
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    try:
        with pytest.raises((secure_channel.ChannelClosed, secure_channel.AuthenticationError)):
            connect(daemon)
    finally:
        daemon.stop()


def test_key_ack_is_sent_only_when_requested(running):
    daemon, sink = running
    plain = connect(daemon)
    plain.send(key(1, 30, True))
    assert wait_for(lambda: sink.events == [("down", 30)])
    plain.settimeout(0.4)
    with pytest.raises(socket.timeout):
        plain.recv()  # no acknowledgement for a sender that did not ask
    plain.close()

    sock = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    asking = secure_channel.connect_handshake(sock, PSK, want_key_acks=True)
    asking.send(protocol.Message(protocol.KEY, 1, 31, protocol.DOWN, 12345))
    reply = asking.recv()
    assert reply.type == protocol.KEYACK
    assert (reply.seq, reply.code, reply.ts_us) == (1, 31, 12345)
    asking.close()


def test_ignored_key_is_not_acknowledged(running):
    daemon, sink = running
    sock = socket.create_connection(("127.0.0.1", daemon.port), timeout=3)
    asking = secure_channel.connect_handshake(sock, PSK, want_key_acks=True)
    asking.send(protocol.Message(protocol.KEY, 1, 31, protocol.UP, 9))  # not held: ignored
    asking.send(protocol.Message(protocol.PING, 2, 0, 0, 7))
    reply = asking.recv()
    assert reply.type == protocol.PONG  # the first reply is the pong, so no ack came before it
    asking.close()
