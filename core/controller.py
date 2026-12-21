"""Arm/disarm logic for the macOS sender. Pure logic; no OS calls.

`handle` receives every physical key transition (already mapped to Linux
codes) and returns True when the event must be hidden from the Mac.
"""

import logging
from typing import Callable, Sequence, Set, Tuple

from core.key_state import KeyTracker

LOG = logging.getLogger("offkey")

Chord = Sequence[Tuple[int, ...]]


def _log_notify(message: str) -> None:
    LOG.info("%s", message)


def _chord_hit(chord: Chord, code: int, physical: KeyTracker) -> bool:
    """True when `code` completes the chord: it belongs to the chord and every
    group has a held key."""
    if not any(code in group for group in chord):
        return False
    return all(any(physical.is_held(c) for c in group) for group in chord)


class Controller:
    """Decides which key events go to the Pi and which stay on the Mac."""

    def __init__(self, sender, toggle: Chord, panic: Chord,
                 notify: Callable[[str], None] = _log_notify) -> None:
        """Args:
            sender: object with `key(code, down)`, `release_all()` and
                `is_connected()`.
            toggle: chord that arms or disarms forwarding.
            panic: chord that disarms and releases every key on the Pi.
            notify: called with a status line on every state change.
        """
        self._sender = sender
        self._toggle = toggle
        self._panic = panic
        self._notify = notify
        self._physical = KeyTracker()
        self._forwarded = KeyTracker()
        self._local_held: Set[int] = set()
        self._consumed: Set[int] = set()
        self.armed = False

    def handle(self, code: int, down: bool) -> bool:
        """Process one key transition. Returns True to suppress it locally."""
        if down:
            self._physical.press(code)
        else:
            self._physical.release(code)

        if down and _chord_hit(self._panic, code, self._physical):
            self._consumed.add(code)
            self.disarm("panic chord")
            return True
        if down and _chord_hit(self._toggle, code, self._physical):
            self._consumed.add(code)
            if self.armed:
                self.disarm("toggle chord")
            else:
                self.arm(exclude=code)
            return True
        if not down and code in self._consumed:
            self._consumed.discard(code)
            return True

        if not self.armed:
            return False

        if code in self._local_held:
            if not down:
                self._local_held.discard(code)
            return False

        if down:
            if self._forwarded.press(code):
                self._sender.key(code, True)
        elif self._forwarded.release(code):
            self._sender.key(code, False)
        return True

    def is_forwarding(self, code: int) -> bool:
        """True while `code` is held and being sent to the Pi."""
        return self.armed and self._forwarded.is_held(code)

    def arm(self, exclude: int = -1) -> bool:
        """Start forwarding. Returns False if the Pi is not connected."""
        if self.armed:
            return True
        if not self._sender.is_connected():
            self._notify("not connected; cannot arm")
            return False
        self._local_held = set(self._physical.held()) - {exclude}
        self.armed = True
        self._notify("ARMED: keyboard forwarded to the Pi")
        return True

    def disarm(self, reason: str = "") -> None:
        """Stop forwarding and release every key held on the Pi."""
        if not self.armed and not self._forwarded.held():
            return
        self.armed = False
        self._local_held.clear()
        for code in self._forwarded.drain():
            self._sender.key(code, False)
        self._sender.release_all()
        suffix = f" ({reason})" if reason else ""
        self._notify(f"DISARMED: keyboard is local{suffix}")

    def connection_lost(self) -> None:
        """Called when the link drops: return the keyboard to the Mac."""
        self.armed = False
        self._local_held.clear()
        self._forwarded.drain()
        self._notify("DISARMED: connection lost")
