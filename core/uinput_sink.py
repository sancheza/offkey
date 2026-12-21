"""Virtual keyboard backed by /dev/uinput (Linux only)."""

from typing import Iterable

from core import protocol


class UInputSink:
    """Writes key events to a virtual keyboard and flushes each with SYN_REPORT."""

    def __init__(self, name: str = "offkeyd virtual keyboard",
                 devnode: str = "/dev/uinput") -> None:
        """Create the virtual keyboard.

        Raises:
            ImportError: If python-evdev is missing.
            OSError: If /dev/uinput cannot be opened.
        """
        from evdev import UInput, ecodes  # pylint: disable=import-outside-toplevel,import-error

        self._ecodes = ecodes
        keys = list(range(protocol.MIN_KEY_CODE, protocol.MAX_KEY_CODE + 1))
        # EV_REP with no codes enables kernel auto-repeat for held keys.
        self._uinput = UInput(
            events={ecodes.EV_KEY: keys, ecodes.EV_REP: []},
            name=name,
            devnode=devnode,
        )

    def key(self, code: int, down: bool) -> None:
        """Write one key press or release followed by SYN_REPORT."""
        self._uinput.write(self._ecodes.EV_KEY, code, 1 if down else 0)
        self._uinput.syn()

    def release(self, codes: Iterable[int]) -> None:
        """Write a release for every code, then one SYN_REPORT."""
        wrote = False
        for code in codes:
            self._uinput.write(self._ecodes.EV_KEY, code, 0)
            wrote = True
        if wrote:
            self._uinput.syn()

    def close(self) -> None:
        """Destroy the virtual keyboard."""
        self._uinput.close()
