"""Virtual keyboard backed by /dev/uinput (Linux only), standard library only.

ioctl numbers use the generic Linux encoding (direction, size, type, number),
which applies to x86 and ARM. Structures follow linux/uinput.h and
linux/input.h: `struct uinput_setup` and `struct input_event`.

Kernels older than 4.5 (for example a 3.x vendor kernel) have no
`UI_DEV_SETUP` ioctl; the device is configured instead by writing a
`struct uinput_user_dev` to the file descriptor before `UI_DEV_CREATE`.
`UInputSink` tries the modern ioctl first and falls back to that legacy
write on `EINVAL` or `ENOTTY`.

Kernels older than 3.11 (commit cbf0541374e2, "uinput: Support injecting
multiple events in one write() call") process only one `input_event` per
`write()` syscall; anything else in the same call is not reliably
delivered. Each event (a key event, then its `SYN_REPORT`) is written in
its own `write()` call for that reason, never concatenated.
"""

import errno
import os
import struct
from typing import Iterable

from core import protocol

try:
    import fcntl
except ImportError:  # not Linux; the sink is only created on Linux
    fcntl = None  # pylint: disable=invalid-name

EV_SYN = 0x00
EV_KEY = 0x01
EV_REP = 0x14
SYN_REPORT = 0
BUS_USB = 0x03

_IOC_WRITE = 1
_UINPUT_IOCTL_BASE = ord("U")
_NAME_SIZE = 80

# struct uinput_setup: struct input_id {u16 bustype, vendor, product, version},
# char name[80], u32 ff_effects_max.
_SETUP = struct.Struct("<HHHH80sI")
# struct input_event: timeval (two native longs), u16 type, u16 code, s32 value.
_EVENT = struct.Struct("@llHHi")
# Legacy struct uinput_user_dev (pre-4.5 kernels): char name[80],
# struct input_id {u16 bustype, vendor, product, version}, u32 ff_effects_max,
# then four s32[ABS_CNT] arrays (absmax, absmin, absfuzz, absflat), ABS_CNT=64,
# all left zeroed since this project uses only EV_KEY.
_ABS_CNT = 64
_USER_DEV = struct.Struct("<80sHHHHI" + f"{_ABS_CNT * 4}i")


def _ioc(direction: int, number: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (_UINPUT_IOCTL_BASE << 8) | number


UI_DEV_CREATE = _ioc(0, 1, 0)
UI_DEV_DESTROY = _ioc(0, 2, 0)
UI_DEV_SETUP = _ioc(_IOC_WRITE, 3, _SETUP.size)
UI_SET_EVBIT = _ioc(_IOC_WRITE, 100, struct.calcsize("i"))
UI_SET_KEYBIT = _ioc(_IOC_WRITE, 101, struct.calcsize("i"))


class UInputSink:
    """Writes key events to a virtual keyboard and flushes each with SYN_REPORT."""

    def __init__(self, name: str = "offkeyd virtual keyboard",
                 devnode: str = "/dev/uinput") -> None:
        """Create the virtual keyboard.

        Raises:
            OSError: If /dev/uinput cannot be opened or configured.
            ValueError: If the name is longer than 79 bytes.
        """
        encoded = name.encode("utf-8")
        if len(encoded) >= _NAME_SIZE:
            raise ValueError(f"device name longer than {_NAME_SIZE - 1} bytes")
        self._fd = os.open(devnode, os.O_WRONLY | getattr(os, "O_NONBLOCK", 0))
        try:
            fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_KEY)
            # EV_REP enables kernel auto-repeat for held keys.
            fcntl.ioctl(self._fd, UI_SET_EVBIT, EV_REP)
            for code in range(protocol.MIN_KEY_CODE, protocol.MAX_KEY_CODE + 1):
                fcntl.ioctl(self._fd, UI_SET_KEYBIT, code)
            try:
                setup = _SETUP.pack(BUS_USB, 0x0001, 0x0001, 0x0001, encoded, 0)
                fcntl.ioctl(self._fd, UI_DEV_SETUP, setup)
            except OSError as error:
                if error.errno not in (errno.EINVAL, errno.ENOTTY):
                    raise
                # Pre-4.5 kernel: no UI_DEV_SETUP ioctl, use the legacy
                # write-based uinput_user_dev setup instead.
                user_dev = _USER_DEV.pack(
                    encoded, BUS_USB, 0x0001, 0x0001, 0x0001, 0,
                    *([0] * (_ABS_CNT * 4)),
                )
                os.write(self._fd, user_dev)
            fcntl.ioctl(self._fd, UI_DEV_CREATE)
        except OSError:
            os.close(self._fd)
            raise

    @staticmethod
    def _event(etype: int, code: int, value: int) -> bytes:
        return _EVENT.pack(0, 0, etype, code, value)

    def key(self, code: int, down: bool) -> None:
        """Write one key press or release, then SYN_REPORT, each in its own
        write() call (see module docstring)."""
        os.write(self._fd, self._event(EV_KEY, code, 1 if down else 0))
        os.write(self._fd, self._event(EV_SYN, SYN_REPORT, 0))

    def release(self, codes: Iterable[int]) -> None:
        """Write a release for every code, then one SYN_REPORT, each in its
        own write() call (see module docstring)."""
        codes = list(codes)
        if not codes:
            return
        for code in codes:
            os.write(self._fd, self._event(EV_KEY, code, 0))
        os.write(self._fd, self._event(EV_SYN, SYN_REPORT, 0))

    def close(self) -> None:
        """Destroy the virtual keyboard."""
        try:
            fcntl.ioctl(self._fd, UI_DEV_DESTROY)
        finally:
            os.close(self._fd)
