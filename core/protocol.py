"""Wire messages exchanged between offkey and offkeyd.

Every message is a fixed 16-byte little-endian record carried inside one
encrypted frame (see core.secure_channel).

Layout: type (u8), sequence (u32), Linux KEY_* code (u16), state (u8),
client monotonic timestamp in microseconds (u64).
"""

import struct
from typing import NamedTuple

PROTOCOL_VERSION = 1
MAGIC = b"OFK1"

# Message types.
HELLO = 0
KEY = 1
PING = 2
PONG = 3
RELEASE_ALL = 4
BYE = 5
KEYACK = 6  # target to sender: a KEY was written; echoes the KEY's fields

# Bit flags in the `state` field of HELLO.
FLAG_KEY_ACKS = 1  # the sender wants a KEYACK for every key written

# Key states.
UP = 0
DOWN = 1

# Linux keyboard keys: KEY_ESC (1) through KEY_MICMUTE (248). Codes above
# this range are buttons (mouse, gamepad) and are never accepted.
MIN_KEY_CODE = 1
MAX_KEY_CODE = 248

_STRUCT = struct.Struct("<BIHBQ")
MESSAGE_SIZE = _STRUCT.size


class Message(NamedTuple):
    """One protocol message."""

    type: int
    seq: int
    code: int
    state: int
    ts_us: int


class ProtocolError(Exception):
    """Raised for a malformed or out-of-contract message."""


def pack(message: Message) -> bytes:
    """Serialize a message to its 16-byte wire form."""
    return _STRUCT.pack(*message)


def unpack(data: bytes) -> Message:
    """Parse and validate a 16-byte message.

    Raises:
        ProtocolError: If the size, type, state or key code is invalid.
    """
    if len(data) != MESSAGE_SIZE:
        raise ProtocolError(f"message size {len(data)}, expected {MESSAGE_SIZE}")
    message = Message(*_STRUCT.unpack(data))
    if message.type not in (HELLO, KEY, PING, PONG, RELEASE_ALL, BYE, KEYACK):
        raise ProtocolError(f"unknown message type {message.type}")
    if message.type == KEY:
        if message.state not in (UP, DOWN):
            raise ProtocolError(f"invalid key state {message.state}")
        if not MIN_KEY_CODE <= message.code <= MAX_KEY_CODE:
            raise ProtocolError(f"key code {message.code} out of range")
    return message
