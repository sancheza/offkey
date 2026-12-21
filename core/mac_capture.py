"""System-wide keyboard capture on macOS through a CGEventTap."""

# pyobjc creates the Quartz attributes at import time, so pylint cannot see them.
# pylint: disable=no-member

import logging
import threading
from typing import Callable, Optional

import Quartz

from core import capture_error, keymap

LOG = logging.getLogger("offkey")

# Modifier keycode -> (device-specific flag bit, generic flag mask).
# Device bits distinguish left from right (IOLLEvent.h NX_DEVICE*KEYMASK).
_MODIFIERS = {
    55: (0x00000008, Quartz.kCGEventFlagMaskCommand),    # left command
    54: (0x00000010, Quartz.kCGEventFlagMaskCommand),    # right command
    56: (0x00000002, Quartz.kCGEventFlagMaskShift),      # left shift
    60: (0x00000004, Quartz.kCGEventFlagMaskShift),      # right shift
    58: (0x00000020, Quartz.kCGEventFlagMaskAlternate),  # left option
    61: (0x00000040, Quartz.kCGEventFlagMaskAlternate),  # right option
    59: (0x00000001, Quartz.kCGEventFlagMaskControl),    # left control
    62: (0x00002000, Quartz.kCGEventFlagMaskControl),    # right control
}
_CAPS_LOCK = 57
_DEVICE_BITS = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x40 | 0x2000


class CapturePermissionError(capture_error.CaptureError):
    """Input Monitoring or Accessibility access is missing."""


class Capture:
    """Runs a CGEventTap on a background thread and reports key transitions.

    `on_key(linux_code, down)` returns True to suppress the event.
    macOS auto-repeat events are dropped for keys being forwarded.
    """

    def __init__(self, on_key: Callable[[int, bool], bool],
                 is_forwarding: Callable[[int], bool]) -> None:
        """Args:
            on_key: called per transition; returns True to suppress it.
            is_forwarding: returns True while a key is being sent to the Pi.
        """
        self._on_key = on_key
        self._is_forwarding = is_forwarding
        self._tap = None
        self._source = None
        self._stopping = threading.Event()
        self._ready = threading.Event()
        self._error: Optional[Exception] = None
        self._thread: Optional[threading.Thread] = None
        self._unknown_seen = set()

    def start(self) -> None:
        """Create the tap and start the capture thread.

        Raises:
            CapturePermissionError: If macOS refuses the tap.
        """
        self._thread = threading.Thread(target=self._thread_main, daemon=True)
        self._thread.start()
        self._ready.wait(10)
        if self._error is not None:
            raise self._error

    def stop(self) -> None:
        """Stop the capture thread."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _thread_main(self) -> None:
        try:
            self._create_tap()
        except CapturePermissionError as error:
            self._error = error
            self._ready.set()
            return
        self._ready.set()
        # Return to Python every 0.2 s so `stop` takes effect.
        while not self._stopping.is_set():
            Quartz.CFRunLoopRunInMode(Quartz.kCFRunLoopDefaultMode, 0.2, False)

    def _create_tap(self) -> None:
        if not Quartz.CGPreflightListenEventAccess():
            Quartz.CGRequestListenEventAccess()
        mask = (Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
                | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
                | Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged))
        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionDefault, mask, self._callback, None)
        if self._tap is None:
            raise CapturePermissionError(
                "Cannot create the keyboard event tap. Grant this terminal (or the "
                "app running offkey) access in System Settings > Privacy & Security "
                "> Input Monitoring and > Accessibility, then start offkey again.")
        self._source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        Quartz.CFRunLoopAddSource(
            Quartz.CFRunLoopGetCurrent(), self._source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self._tap, True)

    def _callback(self, _proxy, event_type, event, _refcon):
        try:
            return self._handle_event(event_type, event)
        except Exception:  # pylint: disable=broad-exception-caught
            # Isolation point: an error here would end the capture thread and
            # the keyboard would stop working. Log it and let the key through.
            LOG.exception("keyboard event error; key passed through")
            return event

    def _handle_event(self, event_type, event):
        if event_type in (Quartz.kCGEventTapDisabledByTimeout,
                          Quartz.kCGEventTapDisabledByUserInput):
            LOG.warning("event tap was disabled by macOS; re-enabling")
            Quartz.CGEventTapEnable(self._tap, True)
            return event

        mac_code = Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGKeyboardEventKeycode)
        keyboard_type = Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGKeyboardEventKeyboardType)
        code = keymap.mac_to_linux(mac_code, keyboard_type)

        if event_type == Quartz.kCGEventFlagsChanged:
            return self._modifier(event, mac_code, code)

        if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat):
            # The Pi's kernel generates repeats for held keys.
            if code is not None and self._is_forwarding(code):
                return None
            return event
        if code is None:
            return event
        down = event_type == Quartz.kCGEventKeyDown
        return None if self._on_key(code, down) else event

    def _modifier(self, event, mac_code: int, code: Optional[int]):
        if code is None:
            return event
        if mac_code != _CAPS_LOCK and mac_code not in _MODIFIERS:
            # A modifier-change event for a key that is not a modifier (macOS
            # has sent one with keycode 0). Pass it through, and say so once.
            if mac_code not in self._unknown_seen:
                self._unknown_seen.add(mac_code)
                LOG.warning("ignored a modifier-change event with keycode %d", mac_code)
            return event
        flags = Quartz.CGEventGetFlags(event)
        if mac_code == _CAPS_LOCK:
            # Caps Lock reports one event per toggle: send a press and release.
            suppress = self._on_key(code, True)
            self._on_key(code, False)
            return None if suppress else event
        bit, generic = _MODIFIERS[mac_code]
        if flags & _DEVICE_BITS:
            down = bool(flags & bit)
        else:
            down = bool(flags & generic)
        return None if self._on_key(code, down) else event
