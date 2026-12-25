"""Arm/disarm and routing logic for the sender. Pure logic; no OS calls.

`handle` receives every physical key transition (already mapped to Linux
codes) and returns True when the event must be hidden from the sender.

States:
    Disarmed  every key stays on the sender.
    Armed     every key goes to the Pi, except the toggle chord, the panic
              chord and the latch key.
    Paused    armed, but keys stay on the sender. A tap of the latch key (press
              and release with no other key between) switches between Armed
              and Paused. Held with another key, the latch key is an ordinary
              modifier.
"""

import logging
from typing import Callable, Optional, Sequence, Set, Tuple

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
    """Decides which key events go to the Pi and which stay on the sender."""

    def __init__(self, sender, toggle: Chord, panic: Chord,
                 latch: Optional[int] = None,
                 notify: Callable[[str], None] = _log_notify,
                 target: str = "Pi",
                 on_armed: Callable[[bool], None] = lambda armed: None) -> None:
        """Args:
            sender: object with `key(code, down)`, `release_all()` and
                `is_connected()`.
            toggle: chord that arms or disarms forwarding.
            panic: chord that disarms and releases every key on the Pi.
            latch: Linux code of the key whose tap switches between Armed and
                Paused; None disables the feature.
            notify: called with a status line on every state change.
            target: what status lines call the target.
            on_armed: called with True on arming and False on disarming.
        """
        self._sender = sender
        self._toggle = toggle
        self._panic = panic
        self._latch = latch
        self._notify = notify
        self._target = target
        self._on_armed = on_armed
        self._physical = KeyTracker()
        self._forwarded = KeyTracker()
        self._local_held: Set[int] = set()
        self._consumed: Set[int] = set()
        self._latch_down = False
        self._latch_clean = False
        self._latch_sent = False
        self.armed = False
        self.paused = False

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

        if code == self._latch and (down or self._latch_down):
            return self._handle_latch(down)
        if down and self._latch_down and self._latch_clean:
            self._latch_used_as_modifier()
        return self._route(code, down)

    def _route(self, code: int, down: bool) -> bool:
        """Send or pass one ordinary key according to the current state."""
        if self.paused:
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

    def _handle_latch(self, down: bool) -> bool:
        """Latch key transition while armed or paused."""
        if down:
            if self._latch_down:
                return not self.paused  # key repeat
            self._latch_down = True
            self._latch_clean = True
            self._latch_sent = False
            # While armed the press is held back until it is known to be a
            # modifier; while paused it passes to the sender untouched.
            return not self.paused

        self._latch_down = False
        if self._latch_clean:
            was_paused = self.paused
            self._switch_routing()
            return not was_paused
        if self._latch_sent:
            self._latch_sent = False
            if self._forwarded.release(self._latch):
                self._sender.key(self._latch, False)
            return True
        return False

    def _latch_used_as_modifier(self) -> None:
        """Another key went down while the latch key is held."""
        self._latch_clean = False
        if not self.paused:
            self._latch_sent = True
            if self._forwarded.press(self._latch):
                self._sender.key(self._latch, True)

    def _switch_routing(self) -> None:
        if self.paused:
            self.paused = False
            self._local_held = set(self._physical.held()) - {self._latch}
            self._notify(f"ARMED: keyboard forwarded to the {self._target}")
        else:
            self.paused = True
            self._local_held.clear()
            self._release_forwarded()
            self._notify("PAUSED: keyboard is local; tap the latch key to send to the "
                         f"{self._target}")

    def _release_forwarded(self) -> None:
        for code in self._forwarded.drain():
            self._sender.key(code, False)
        self._sender.release_all()

    @property
    def state(self) -> str:
        """`disarmed`, `armed` or `paused`."""
        if not self.armed:
            return "disarmed"
        return "paused" if self.paused else "armed"

    def is_forwarding(self, code: int) -> bool:
        """True while `code` is held and being sent to the Pi."""
        return self.armed and not self.paused and self._forwarded.is_held(code)

    def arm(self, exclude: int = -1) -> bool:
        """Start forwarding. Returns False if the Pi is not connected."""
        if self.armed:
            return True
        if not self._sender.is_connected():
            self._notify("not connected; cannot arm")
            return False
        self._local_held = set(self._physical.held()) - {exclude}
        self._latch_down = False
        self.armed = True
        self.paused = False
        self._notify(f"ARMED: keyboard forwarded to the {self._target}")
        self._on_armed(True)
        return True

    def disarm(self, reason: str = "") -> None:
        """Stop forwarding and release every key held on the Pi."""
        if not self.armed and not self._forwarded.held():
            return
        was_armed = self.armed
        self.armed = False
        self.paused = False
        self._latch_down = False
        self._local_held.clear()
        self._release_forwarded()
        suffix = f" ({reason})" if reason else ""
        self._notify(f"DISARMED: keyboard is local{suffix}")
        if was_armed:
            self._on_armed(False)

    def connection_lost(self) -> None:
        """Called when the link drops: return the keyboard to the sender."""
        was_armed = self.armed
        self.armed = False
        self.paused = False
        self._latch_down = False
        self._local_held.clear()
        self._forwarded.drain()
        self._notify("DISARMED: connection lost")
        if was_armed:
            self._on_armed(False)
