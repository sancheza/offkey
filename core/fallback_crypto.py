"""Pure Python ChaCha20-Poly1305 AEAD and HKDF-SHA256, standard library only.

Used only where the compiled `cryptography` package cannot be installed (for
example a cross-built interpreter with no OpenSSL or Rust toolchain for its
target). The Mac and Windows senders use the real `cryptography` package;
this module exists for daemons running on such targets.

Implements RFC 8439 (ChaCha20 and Poly1305, and their AEAD construction) and
RFC 5869 (HKDF). The API mirrors the subset of `cryptography` that
`core.secure_channel` uses: a `ChaCha20Poly1305` class with `encrypt` and
`decrypt`, an `InvalidTag` exception, and an `hkdf_sha256` function.

This is a reference implementation, not a hardened one: it does not run in
constant time. It is adequate for the low, human-paced traffic this project
sends (keystrokes and heartbeats), not for a high-throughput or
adversarial-timing setting.
"""

import hashlib
import hmac
import struct
from typing import Optional

_BLOCK_SIZE = 64
_MASK32 = 0xFFFFFFFF


class InvalidTag(Exception):
    """The authentication tag did not match."""


def _rotl32(value: int, bits: int) -> int:
    value &= _MASK32
    return ((value << bits) | (value >> (32 - bits))) & _MASK32


def _quarter_round(state: list, a: int, b: int, c: int, d: int) -> None:
    state[a] = (state[a] + state[b]) & _MASK32
    state[d] = _rotl32(state[d] ^ state[a], 16)
    state[c] = (state[c] + state[d]) & _MASK32
    state[b] = _rotl32(state[b] ^ state[c], 12)
    state[a] = (state[a] + state[b]) & _MASK32
    state[d] = _rotl32(state[d] ^ state[a], 8)
    state[c] = (state[c] + state[d]) & _MASK32
    state[b] = _rotl32(state[b] ^ state[c], 7)


def _chacha20_block(key: bytes, counter: int, nonce: bytes) -> bytes:
    """Return 64 bytes of ChaCha20 keystream for one block (RFC 8439 2.3)."""
    constants = (0x61707865, 0x3320646E, 0x79622D32, 0x6B206574)
    key_words = struct.unpack("<8I", key)
    nonce_words = struct.unpack("<3I", nonce)
    state = list(constants) + list(key_words) + [counter & _MASK32] + list(nonce_words)
    working = list(state)
    for _ in range(10):
        _quarter_round(working, 0, 4, 8, 12)
        _quarter_round(working, 1, 5, 9, 13)
        _quarter_round(working, 2, 6, 10, 14)
        _quarter_round(working, 3, 7, 11, 15)
        _quarter_round(working, 0, 5, 10, 15)
        _quarter_round(working, 1, 6, 11, 12)
        _quarter_round(working, 2, 7, 8, 13)
        _quarter_round(working, 3, 4, 9, 14)
    output = [(working[i] + state[i]) & _MASK32 for i in range(16)]
    return struct.pack("<16I", *output)


def _chacha20_xor(key: bytes, counter: int, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    offset = 0
    block_counter = counter
    while offset < len(data):
        keystream = _chacha20_block(key, block_counter, nonce)
        chunk = data[offset: offset + _BLOCK_SIZE]
        for i, byte in enumerate(chunk):
            out[offset + i] = byte ^ keystream[i]
        offset += len(chunk)
        block_counter += 1
    return bytes(out)


def _poly1305_mac(key: bytes, message: bytes) -> bytes:
    """Compute the Poly1305 tag for `message` under a one-time 32-byte key."""
    r = int.from_bytes(key[:16], "little")
    r &= 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:32], "little")
    p = (1 << 130) - 5
    accumulator = 0
    for offset in range(0, len(message), 16):
        chunk = message[offset: offset + 16]
        n = int.from_bytes(chunk, "little") + (1 << (8 * len(chunk)))
        accumulator = (accumulator + n) % p
        accumulator = (accumulator * r) % p
    tag = (accumulator + s) & ((1 << 128) - 1)
    return tag.to_bytes(16, "little")


def _pad16(data: bytes) -> bytes:
    remainder = len(data) % 16
    return b"\x00" * ((16 - remainder) % 16)


def _poly1305_key(key: bytes, nonce: bytes) -> bytes:
    return _chacha20_block(key, 0, nonce)[:32]


def _mac_data(aad: bytes, ciphertext: bytes) -> bytes:
    return (
        aad + _pad16(aad)
        + ciphertext + _pad16(ciphertext)
        + struct.pack("<Q", len(aad))
        + struct.pack("<Q", len(ciphertext))
    )


class ChaCha20Poly1305:
    """Matches the subset of cryptography's ChaCha20Poly1305 API this project uses."""

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("ChaCha20Poly1305 key must be 32 bytes")
        self._key = key

    def encrypt(self, nonce: bytes, data: bytes, associated_data: Optional[bytes]) -> bytes:
        """Encrypt `data` and append a 16-byte authentication tag."""
        if len(nonce) != 12:
            raise ValueError("nonce must be 12 bytes")
        aad = associated_data or b""
        ciphertext = _chacha20_xor(self._key, 1, nonce, data)
        otk = _poly1305_key(self._key, nonce)
        tag = _poly1305_mac(otk, _mac_data(aad, ciphertext))
        return ciphertext + tag

    def decrypt(self, nonce: bytes, data: bytes, associated_data: Optional[bytes]) -> bytes:
        """Verify the tag and return the plaintext.

        Raises:
            InvalidTag: If the tag does not match.
        """
        if len(nonce) != 12:
            raise ValueError("nonce must be 12 bytes")
        if len(data) < 16:
            raise InvalidTag("ciphertext shorter than tag")
        aad = associated_data or b""
        ciphertext, tag = data[:-16], data[-16:]
        otk = _poly1305_key(self._key, nonce)
        expected = _poly1305_mac(otk, _mac_data(aad, ciphertext))
        if not hmac.compare_digest(expected, tag):
            raise InvalidTag("tag mismatch")
        return _chacha20_xor(self._key, 1, nonce, ciphertext)


def hkdf_sha256(key_material: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """Derive `length` bytes from `key_material` (RFC 5869, SHA-256)."""
    prk = hmac.new(salt, key_material, hashlib.sha256).digest()
    output = b""
    block = b""
    counter = 1
    while len(output) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        output += block
        counter += 1
    return output[:length]
