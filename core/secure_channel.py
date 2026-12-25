"""Encrypted, authenticated message channel over a TCP socket.

Handshake (plaintext, 20 bytes each way):
    client -> server: MAGIC + client nonce (16 bytes)
    server -> client: server nonce (16 bytes)

Both sides derive two ChaCha20-Poly1305 keys from the pre-shared key and the
two nonces (HKDF-SHA256). The client then sends an encrypted HELLO and the
server answers with an encrypted HELLO. A wrong pre-shared key fails
authentication on the first frame. Each direction uses a frame counter as the
AEAD nonce, so reordered, replayed or dropped frames fail authentication.

Frame: length (u16, little-endian) + ciphertext. A frame carries one 16-byte
message (core.protocol).
"""

import hashlib
import os
import socket
import struct
import sys
import threading

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    def _derive_bytes(psk: bytes, salt: bytes, info: bytes, length: int) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(psk)
except ImportError:
    from core.fallback_crypto import ChaCha20Poly1305, InvalidTag, hkdf_sha256

    def _derive_bytes(psk: bytes, salt: bytes, info: bytes, length: int) -> bytes:
        return hkdf_sha256(psk, salt, info, length)

from core import protocol

NONCE_SIZE = 16
KEY_SIZE = 32
TAG_SIZE = 16
MAX_FRAME = protocol.MESSAGE_SIZE + TAG_SIZE
HANDSHAKE_TIMEOUT_S = 5.0


class ChannelClosed(Exception):
    """The peer closed the connection or the socket failed."""


class AuthenticationError(Exception):
    """The peer failed the handshake or a frame failed authentication."""


def load_psk(path: str) -> bytes:
    """Read a pre-shared key file (hex text) and return 32 key bytes.

    Raises:
        ValueError: If the file does not hold at least 32 bytes of hex.
        OSError: If the file cannot be read.
    """
    with open(path, "r", encoding="ascii") as handle:
        raw = bytes.fromhex(handle.read().strip())
    if len(raw) < KEY_SIZE:
        raise ValueError(f"{path}: key must be at least {KEY_SIZE} bytes of hex")
    return hashlib.sha256(raw).digest()


def _enforces_file_modes() -> bool:
    """Windows reports every file as readable by others, so the mode check
    applies to other systems only; Windows relies on the profile folder."""
    return sys.platform != "win32"


def load_psk_file(path: str) -> bytes:
    """Read a pre-shared key file after checking it is private to its owner.

    Raises:
        ValueError: If the file is readable by group or others, or the key is
            too short.
        OSError: If the file cannot be read.
    """
    if _enforces_file_modes() and os.stat(path).st_mode & 0o077:
        raise ValueError(f"{path} is readable by others; run: chmod 600 {path}")
    return load_psk(path)


def generate_psk() -> str:
    """Return a new random pre-shared key as 64 hex characters."""
    return os.urandom(KEY_SIZE).hex()


def recv_exact(sock: socket.socket, size: int) -> bytes:
    """Read exactly `size` bytes.

    Raises:
        socket.timeout: If the socket timeout elapses.
        ChannelClosed: If the peer closes or the socket fails.
    """
    chunks = []
    remaining = size
    while remaining:
        try:
            chunk = sock.recv(remaining)
        except socket.timeout:
            raise
        except OSError as error:
            raise ChannelClosed(str(error)) from error
        if not chunk:
            raise ChannelClosed("connection closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _derive(psk: bytes, client_nonce: bytes, server_nonce: bytes, info: bytes) -> bytes:
    return _derive_bytes(psk, client_nonce + server_nonce, info, KEY_SIZE)


class SecureChannel:
    """One side of an established encrypted channel."""

    def __init__(self, sock: socket.socket, send_key: bytes, recv_key: bytes):
        self._sock = sock
        self._send_aead = ChaCha20Poly1305(send_key)
        self._recv_aead = ChaCha20Poly1305(recv_key)
        self._send_counter = 0
        self._recv_counter = 0
        self._send_lock = threading.Lock()
        self.peer_flags = 0  # flags the peer sent in its HELLO

    @staticmethod
    def _nonce(counter: int) -> bytes:
        return b"\x00\x00\x00\x00" + counter.to_bytes(8, "little")

    def send(self, message: protocol.Message) -> None:
        """Encrypt and send one message.

        Raises:
            ChannelClosed: If the socket fails.
        """
        with self._send_lock:
            ciphertext = self._send_aead.encrypt(
                self._nonce(self._send_counter), protocol.pack(message), None
            )
            self._send_counter += 1
            frame = struct.pack("<H", len(ciphertext)) + ciphertext
            try:
                self._sock.sendall(frame)
            except OSError as error:
                raise ChannelClosed(str(error)) from error

    def recv(self) -> protocol.Message:
        """Receive and decrypt one message.

        Raises:
            socket.timeout: If the socket timeout elapses with no data.
            ChannelClosed: If the peer closes or the socket fails.
            AuthenticationError: If the frame length or tag is invalid.
            protocol.ProtocolError: If the message content is invalid.
        """
        (length,) = struct.unpack("<H", recv_exact(self._sock, 2))
        if length != MAX_FRAME:
            raise AuthenticationError(f"unexpected frame length {length}")
        ciphertext = recv_exact(self._sock, length)
        try:
            plaintext = self._recv_aead.decrypt(
                self._nonce(self._recv_counter), ciphertext, None
            )
        except InvalidTag as error:
            raise AuthenticationError("frame failed authentication") from error
        self._recv_counter += 1
        return protocol.unpack(plaintext)

    def settimeout(self, seconds) -> None:
        """Set the receive timeout in seconds (None blocks)."""
        self._sock.settimeout(seconds)

    def close(self) -> None:
        """Shut down and close the socket."""
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()


def _hello(flags: int = 0) -> protocol.Message:
    return protocol.Message(protocol.HELLO, 0, protocol.PROTOCOL_VERSION, flags, 0)


def accept_handshake(sock: socket.socket, psk: bytes) -> SecureChannel:
    """Server side of the handshake.

    Raises:
        AuthenticationError: On bad magic, wrong key or wrong protocol version.
        ChannelClosed: If the socket fails.
        socket.timeout: If the client is too slow.
    """
    sock.settimeout(HANDSHAKE_TIMEOUT_S)
    hello = recv_exact(sock, len(protocol.MAGIC) + NONCE_SIZE)
    if hello[: len(protocol.MAGIC)] != protocol.MAGIC:
        raise AuthenticationError("bad handshake magic")
    client_nonce = hello[len(protocol.MAGIC):]
    server_nonce = os.urandom(NONCE_SIZE)
    try:
        sock.sendall(server_nonce)
    except OSError as error:
        raise ChannelClosed(str(error)) from error
    channel = SecureChannel(
        sock,
        send_key=_derive(psk, client_nonce, server_nonce, b"offkey s2c"),
        recv_key=_derive(psk, client_nonce, server_nonce, b"offkey c2s"),
    )
    first = channel.recv()
    if first.type != protocol.HELLO or first.code != protocol.PROTOCOL_VERSION:
        raise AuthenticationError("bad hello")
    channel.peer_flags = first.state
    channel.send(_hello())
    return channel


def connect_handshake(sock: socket.socket, psk: bytes,
                      want_key_acks: bool = False) -> SecureChannel:
    """Client side of the handshake.

    Args:
        sock: Connected socket.
        psk: Pre-shared key.
        want_key_acks: Ask the server for a KEYACK after every key it writes.

    Raises:
        AuthenticationError: If the server does not prove knowledge of the key.
        ChannelClosed: If the socket fails or the server rejects the key.
        socket.timeout: If the server is too slow.
    """
    sock.settimeout(HANDSHAKE_TIMEOUT_S)
    client_nonce = os.urandom(NONCE_SIZE)
    try:
        sock.sendall(protocol.MAGIC + client_nonce)
    except OSError as error:
        raise ChannelClosed(str(error)) from error
    server_nonce = recv_exact(sock, NONCE_SIZE)
    channel = SecureChannel(
        sock,
        send_key=_derive(psk, client_nonce, server_nonce, b"offkey c2s"),
        recv_key=_derive(psk, client_nonce, server_nonce, b"offkey s2c"),
    )
    channel.send(_hello(protocol.FLAG_KEY_ACKS if want_key_acks else 0))
    reply = channel.recv()
    if reply.type != protocol.HELLO:
        raise AuthenticationError("bad hello reply")
    return channel
