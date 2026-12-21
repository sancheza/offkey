"""Platform-neutral keyboard capture interface.

A capture object has `start()` and `stop()`. `start()` begins capturing on a
background thread and raises CaptureError when the operating system refuses.
The callback `on_key(linux_code, down)` returns True to hide the event from the
local system; `is_forwarding(linux_code)` tells the capture whether a held
key is being sent to the Pi (so its auto-repeat is hidden too).
"""

import sys
from typing import Callable

from core.capture_error import CaptureError


def create(on_key: Callable[[int, bool], bool],
           is_forwarding: Callable[[int], bool]):
    """Return the capture implementation for this operating system.

    Raises:
        CaptureError: On an unsupported operating system.
    """
    if sys.platform == "darwin":
        from core import mac_capture  # pylint: disable=import-outside-toplevel
        return mac_capture.Capture(on_key, is_forwarding)
    if sys.platform == "win32":
        from core import win_capture  # pylint: disable=import-outside-toplevel
        return win_capture.Capture(on_key, is_forwarding)
    raise CaptureError(f"keyboard capture is not supported on {sys.platform}; "
                       "offkey runs on macOS and Windows")
