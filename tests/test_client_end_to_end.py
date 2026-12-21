import threading
import time

from core import secure_channel
from core.client import Client
from core.daemon import Daemon
from tests.fakes import FakeSink

PSK = secure_channel.hashlib.sha256(b"e2e").digest()


def wait_for(predicate, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_client_to_daemon_with_latency_and_clean_stop():
    sink = FakeSink()
    daemon = Daemon(sink, PSK, timeout_s=1.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    lost = []
    client = Client("127.0.0.1", daemon.port, PSK, heartbeat_s=0.05,
                    on_lost=lambda: lost.append(1))
    client.start()
    assert client.wait_connected(3)
    client.key(30, True)
    assert wait_for(lambda: sink.events == [("down", 30)])
    assert wait_for(lambda: client.stats.summary().get("count", 0) >= 3)
    client.stop()
    assert wait_for(lambda: ("up", 30) in sink.events)
    assert lost == []
    daemon.stop()


def test_client_reports_loss_and_reconnects():
    sink = FakeSink()
    daemon = Daemon(sink, PSK, timeout_s=1.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    lost = []
    client = Client("127.0.0.1", daemon.port, PSK, heartbeat_s=0.05,
                    on_lost=lambda: lost.append(1))
    client.start()
    assert client.wait_connected(3)
    daemon._current.close()  # server drops the session
    assert wait_for(lambda: lost)
    assert wait_for(client.is_connected, timeout=5)
    client.stop()
    daemon.stop()


def test_key_round_trip_is_measured():
    sink = FakeSink()
    daemon = Daemon(sink, PSK, timeout_s=1.0)
    daemon.listen("127.0.0.1", 0)
    threading.Thread(target=daemon.serve_forever, daemon=True).start()
    client = Client("127.0.0.1", daemon.port, PSK, heartbeat_s=0.5)
    client.start()
    assert client.wait_connected(3)
    for _ in range(5):
        client.key(30, True)
        client.key(30, False)
    assert wait_for(lambda: client.key_stats.summary().get("count", 0) == 10)
    summary = client.key_stats.summary()
    assert 0 < summary["p50_ms"] < 500
    assert client.key_stats.last_us > 0
    client.stop()
    daemon.stop()
