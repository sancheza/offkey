"""Pairing: agree on a pre-shared key from a 6-digit code shown on the Pi.

Uses SPAKE2, a password-authenticated key exchange. An eavesdropper learns
nothing it can test offline, so each wrong guess costs one attempt against the
Pi, and the Pi allows only a few attempts inside a short window.

Wire format (plain TCP, fixed sizes):
    client -> Pi:  MAGIC + SPAKE2 message (33 bytes)
    Pi -> client:  SPAKE2 message (33 bytes)
    client -> Pi:  client confirmation (32 bytes, HMAC)
    Pi -> client:  Pi confirmation (32 bytes, HMAC)    [sent only if correct]
A wrong code makes the Pi close the connection without a reply.
Both sides derive the pre-shared key from the SPAKE2 key with HKDF-SHA256.
"""

import hashlib
import hmac
import os
import secrets
import socket
import time
from typing import Callable

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from spake2 import SPAKE2_A, SPAKE2_B

from core import secure_channel

MAGIC = b"OFKP"
MESSAGE_SIZE = 33
CONFIRM_SIZE = 32
DEFAULT_PORT = 7879
DEFAULT_WINDOW_S = 120.0
DEFAULT_ATTEMPTS = 3
CODE_DIGITS = 6
_IO_TIMEOUT_S = 5.0
_ID_CLIENT = b"offkey-client"
_ID_DAEMON = b"offkey-daemon"


class PairingError(Exception):
    """Pairing failed; the message says why."""


def generate_code() -> str:
    """Return a random 6-digit code."""
    return f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"


def valid_code(code: str) -> bool:
    """True for exactly six digits."""
    return len(code) == CODE_DIGITS and code.isdigit()


def _confirm(key: bytes, label: bytes, msg_a: bytes, msg_b: bytes) -> bytes:
    return hmac.new(key, label + msg_a + msg_b, hashlib.sha256).digest()


def _derive_psk(key: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"offkey pairing psk").derive(key)


def write_psk_file(path: str, psk: bytes) -> None:
    """Write the key as hex with mode 600, replacing any existing file.

    Raises:
        OSError: If the file cannot be written.
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temp = f"{path}.{secrets.token_hex(4)}.tmp"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(psk.hex() + "\n")
    os.replace(temp, path)


def serve(host: str, port: int, code: str, psk_file: str,  # pylint: disable=too-many-arguments,too-many-positional-arguments
          window_s: float = DEFAULT_WINDOW_S, attempts: int = DEFAULT_ATTEMPTS,
          say: Callable[[str], None] = print) -> bool:
    """Accept one pairing on the Pi and write the key file.

    Args:
        host: Address to listen on.
        port: TCP port.
        code: The 6-digit code the user types on the other machine.
        psk_file: Where to write the key.
        window_s: Seconds the window stays open.
        attempts: Wrong codes allowed before the window closes.
        say: Receives status lines.

    Returns:
        True if a client paired; False if the window closed first.

    Raises:
        OSError: If the port cannot be opened or the key file written.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((host, port))
    listener.listen(2)
    deadline = time.monotonic() + window_s
    wrong = 0
    try:
        while wrong < attempts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                say("pairing window closed")
                return False
            listener.settimeout(remaining)
            try:
                sock, addr = listener.accept()
            except socket.timeout:
                say("pairing window closed")
                return False
            with sock:
                outcome = _serve_one(sock, code)
            if outcome is None:
                continue
            if outcome:
                write_psk_file(psk_file, outcome)
                say(f"paired with {addr[0]}; key written to {psk_file}")
                return True
            wrong += 1
            say(f"wrong code from {addr[0]} ({wrong} of {attempts})")
        say("too many wrong codes; pairing closed")
        return False
    finally:
        listener.close()


def _serve_one(sock: socket.socket, code: str):
    """Run one exchange. Returns the key on success, False on a wrong code,
    None when the peer was not a pairing client (no attempt is counted)."""
    sock.settimeout(_IO_TIMEOUT_S)
    try:
        hello = secure_channel.recv_exact(sock, len(MAGIC) + MESSAGE_SIZE)
        if hello[:len(MAGIC)] != MAGIC:
            return None
        msg_a = hello[len(MAGIC):]
        spake = SPAKE2_B(code.encode("ascii"), idA=_ID_CLIENT, idB=_ID_DAEMON)
        msg_b = spake.start()
        sock.sendall(msg_b)
        key = spake.finish(msg_a)
        theirs = secure_channel.recv_exact(sock, CONFIRM_SIZE)
    except (socket.timeout, secure_channel.ChannelClosed, OSError):
        return None
    except Exception:  # pylint: disable=broad-exception-caught
        # SPAKE2 raises library-specific errors on a malformed message.
        return None
    if not hmac.compare_digest(theirs, _confirm(key, b"client", msg_a, msg_b)):
        return False
    try:
        sock.sendall(_confirm(key, b"daemon", msg_a, msg_b))
    except OSError:
        return None
    return _derive_psk(key)


def pair_with(host: str, port: int, code: str) -> bytes:
    """Pair with the Pi and return the key.

    Raises:
        PairingError: On a wrong code, a closed window or an unreachable Pi.
    """
    if not valid_code(code):
        raise PairingError("the code is six digits")
    try:
        sock = socket.create_connection((host, port), timeout=_IO_TIMEOUT_S)
    except OSError as error:
        raise PairingError(
            f"cannot reach {host}:{port} ({error}); start the pairing command on the "
            "target first") from error
    with sock:
        sock.settimeout(_IO_TIMEOUT_S)
        spake = SPAKE2_A(code.encode("ascii"), idA=_ID_CLIENT, idB=_ID_DAEMON)
        msg_a = spake.start()
        try:
            sock.sendall(MAGIC + msg_a)
            msg_b = secure_channel.recv_exact(sock, MESSAGE_SIZE)
            key = spake.finish(msg_b)
            sock.sendall(_confirm(key, b"client", msg_a, msg_b))
            reply = secure_channel.recv_exact(sock, CONFIRM_SIZE)
        except (socket.timeout, secure_channel.ChannelClosed, OSError) as error:
            raise PairingError(
                "the code was wrong or the pairing window has closed") from error
    if not hmac.compare_digest(reply, _confirm(key, b"daemon", msg_a, msg_b)):
        raise PairingError("the Pi did not prove it knows the code")
    return _derive_psk(key)
