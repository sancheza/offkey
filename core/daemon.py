"""offkeyd server: accepts one authenticated sender and injects its keys."""

import logging
import socket
import threading
from typing import Callable, Optional, Union

from core import protocol, secure_channel
from core.key_state import KeyTracker

LOG = logging.getLogger("offkeyd")


class Daemon:
    """Accepts connections and applies key events to a sink.

    The sink needs `key(code, down)`, `release(codes)` and `close()`.
    `psk` is the key bytes or a function that returns them; a function is
    called for every connection so a new key takes effect without a restart.
    Only one session is active; a newly authenticated connection replaces it
    after the old session's held keys are released.
    """

    def __init__(self, sink, psk: Union[bytes, Callable[[], bytes]],
                 timeout_s: float = 3.0) -> None:
        self._sink = sink
        self._psk = psk
        self._timeout_s = timeout_s
        self._tracker = KeyTracker()
        self._sink_lock = threading.Lock()
        self._lease_lock = threading.Lock()  # serializes takeovers
        self._state_lock = threading.Lock()  # guards _current only
        self._current: Optional[secure_channel.SecureChannel] = None
        self._current_thread: Optional[threading.Thread] = None
        self._server: Optional[socket.socket] = None
        self._stopping = threading.Event()

    @property
    def port(self) -> int:
        """The bound TCP port (after `listen`)."""
        return self._server.getsockname()[1]

    def listen(self, host: str, port: int) -> None:
        """Bind and listen. Raises OSError if the address is unavailable."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen(4)
        self._server = server
        LOG.info("listening on %s:%d", host, server.getsockname()[1])

    def serve_forever(self) -> None:
        """Accept connections until `stop` is called."""
        while not self._stopping.is_set():
            try:
                sock, addr = self._server.accept()
            except OSError:
                break
            thread = threading.Thread(
                target=self._handle, args=(sock, addr), daemon=True
            )
            thread.start()

    def stop(self) -> None:
        """Stop accepting, end the active session and release held keys."""
        self._stopping.set()
        if self._server is not None:
            self._server.close()
        with self._state_lock:
            current, thread = self._current, self._current_thread
        if current is not None:
            current.close()
            if thread is not None:
                thread.join(timeout=5)
        self._sweep("shutdown")

    def _sweep(self, reason: str) -> None:
        with self._sink_lock:
            codes = self._tracker.drain()
            if codes:
                self._sink.release(codes)
                LOG.info("released %d held key(s): %s", len(codes), reason)

    def _handle(self, sock: socket.socket, addr) -> None:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            psk = self._psk() if callable(self._psk) else self._psk
        except (OSError, ValueError) as error:
            LOG.warning("no usable key (%s); pair with `offkeyd.py --pair`", error)
            sock.close()
            return
        try:
            channel = secure_channel.accept_handshake(sock, psk)
        except (secure_channel.AuthenticationError, protocol.ProtocolError) as error:
            LOG.warning("auth failure from %s: %s", addr[0], error)
            sock.close()
            return
        except (secure_channel.ChannelClosed, socket.timeout) as error:
            # A network scan, or a client that hung up, ends here.
            LOG.info("handshake not completed from %s: %s", addr[0], error)
            sock.close()
            return

        me = threading.current_thread()
        with self._lease_lock:
            with self._state_lock:
                previous, previous_thread = self._current, self._current_thread
            if previous is not None:
                LOG.info("replacing existing session")
                previous.close()
                if previous_thread is not None:
                    previous_thread.join(timeout=5)
            with self._state_lock:
                self._current, self._current_thread = channel, me
        LOG.info("session started from %s", addr[0])
        reason = "session ended"
        try:
            reason = self._run_session(channel)
        finally:
            self._sweep(reason)
            with self._state_lock:
                if self._current is channel:
                    self._current = self._current_thread = None
            channel.close()
            LOG.info("session ended from %s: %s", addr[0], reason)

    def _run_session(self, channel: secure_channel.SecureChannel) -> str:
        """Process messages until the session ends. Returns the end reason."""
        channel.settimeout(self._timeout_s)
        last_seq = 0
        while True:
            try:
                message = channel.recv()
            except socket.timeout:
                return "heartbeat timeout"
            except secure_channel.ChannelClosed:
                return "connection closed"
            except secure_channel.AuthenticationError as error:
                return f"authentication failure: {error}"
            except protocol.ProtocolError as error:
                return f"protocol error: {error}"

            if message.type == protocol.BYE:
                return "client said goodbye"
            if message.seq <= last_seq:
                LOG.warning("dropped stale message seq=%d", message.seq)
                continue
            last_seq = message.seq

            if message.type == protocol.KEY:
                if self._apply_key(message) and channel.peer_flags & protocol.FLAG_KEY_ACKS:
                    try:
                        channel.send(message._replace(type=protocol.KEYACK))
                    except secure_channel.ChannelClosed:
                        return "connection closed"
            elif message.type == protocol.RELEASE_ALL:
                self._sweep("release-all requested")
            elif message.type == protocol.PING:
                try:
                    channel.send(message._replace(type=protocol.PONG))
                except secure_channel.ChannelClosed:
                    return "connection closed"

    def _apply_key(self, message: protocol.Message) -> bool:
        """Write the key. Returns False when it was ignored (already held or
        already released)."""
        down = message.state == protocol.DOWN
        with self._sink_lock:
            if down:
                if not self._tracker.press(message.code):
                    return False
            elif not self._tracker.release(message.code):
                return False
            self._sink.key(message.code, down)
        return True
