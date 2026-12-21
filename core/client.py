"""Connection manager for the macOS sender."""

import logging
import queue
import socket
import threading
import time
from typing import Callable, Optional

from core import protocol, secure_channel
from core.latency import LatencyStats

LOG = logging.getLogger("offkey")
_STOP = object()


def now_us() -> int:
    """High-resolution monotonic clock in microseconds.

    `time.perf_counter_ns` is used because `time.monotonic` ticks only every
    15.6 ms on Windows, which would make round-trip times read 0 or 16 ms.
    """
    return time.perf_counter_ns() // 1000


class Client:
    """Maintains an authenticated connection to offkeyd and reconnects on loss."""

    def __init__(self, host: str, port: int, psk: bytes,
                 heartbeat_s: float = 1.0,
                 on_lost: Optional[Callable[[], None]] = None) -> None:
        self._host = host
        self._port = port
        self._psk = psk
        self._heartbeat_s = heartbeat_s
        self._on_lost = on_lost or (lambda: None)
        self.stats = LatencyStats()
        self.key_stats = LatencyStats(limit=200)  # round trip of real key presses
        self._queue: "queue.Queue" = queue.Queue()
        self._connected = threading.Event()
        self._stopping = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._channel: Optional[secure_channel.SecureChannel] = None

    def start(self) -> None:
        """Start the connection thread."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Say goodbye (releasing keys on the Pi) and stop."""
        self._stopping.set()
        if self._connected.is_set():
            self._queue.put(protocol.Message(protocol.BYE, 0, 0, 0, 0))
        self._queue.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout=3)
        channel = self._channel
        if channel is not None:
            channel.close()

    def is_connected(self) -> bool:
        """True while an authenticated session is up."""
        return self._connected.is_set()

    def wait_connected(self, timeout: float) -> bool:
        """Block until connected or the timeout elapses."""
        return self._connected.wait(timeout)

    def key(self, code: int, down: bool) -> None:
        """Queue a key transition (dropped when disconnected)."""
        if self._connected.is_set():
            self._queue.put(protocol.Message(
                protocol.KEY, 0, code,
                protocol.DOWN if down else protocol.UP, now_us()))

    def release_all(self) -> None:
        """Ask the Pi to release every held key."""
        if self._connected.is_set():
            self._queue.put(protocol.Message(protocol.RELEASE_ALL, 0, 0, 0, now_us()))

    def _run(self) -> None:
        delay = 0.5
        while not self._stopping.is_set():
            try:
                sock = socket.create_connection((self._host, self._port), timeout=5)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                channel = secure_channel.connect_handshake(
                    sock, self._psk, want_key_acks=True)
            except (OSError, secure_channel.ChannelClosed,
                    secure_channel.AuthenticationError, socket.timeout,
                    protocol.ProtocolError) as error:
                LOG.warning("connect to %s:%d failed: %s", self._host, self._port, error)
                self._stopping.wait(delay)
                delay = min(delay * 2, 5.0)
                continue
            delay = 0.5
            self._session(channel)
            if not self._stopping.is_set():
                self._stopping.wait(delay)

    def _session(self, channel: secure_channel.SecureChannel) -> None:
        self._channel = channel
        self._queue = queue.Queue()
        done = threading.Event()
        writer = threading.Thread(target=self._write_loop, args=(channel, done), daemon=True)
        beat = threading.Thread(target=self._heartbeat_loop, args=(done,), daemon=True)
        writer.start()
        beat.start()
        self._connected.set()
        LOG.info("connected to %s:%d", self._host, self._port)
        channel.settimeout(self._heartbeat_s * 5)
        reason = "connection closed"
        try:
            while not self._stopping.is_set():
                message = channel.recv()
                if message.type == protocol.PONG:
                    self.stats.record(now_us() - message.ts_us)
                elif message.type == protocol.KEYACK:
                    self.key_stats.record(now_us() - message.ts_us)
        except socket.timeout:
            reason = "no reply from the Pi"
        except (secure_channel.ChannelClosed, secure_channel.AuthenticationError,
                protocol.ProtocolError) as error:
            reason = str(error)
        finally:
            self._connected.clear()
            done.set()
            self._queue.put(_STOP)
            channel.close()
            if not self._stopping.is_set():
                LOG.warning("disconnected: %s", reason)
                self._on_lost()

    def _write_loop(self, channel, done: threading.Event) -> None:
        seq = 0
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            seq += 1
            try:
                channel.send(item._replace(seq=seq))
            except secure_channel.ChannelClosed:
                done.set()
                return

    def _heartbeat_loop(self, done: threading.Event) -> None:
        while not done.wait(self._heartbeat_s):
            self._queue.put(protocol.Message(protocol.PING, 0, 0, 0, now_us()))
