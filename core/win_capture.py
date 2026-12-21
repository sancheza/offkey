"""System-wide keyboard capture on Windows through a low-level keyboard hook.

Uses only `ctypes`. The hook runs on a background thread that owns a message
loop, as Windows requires. Windows removes a hook whose callback is slow, so
the callback only maps the key and calls `on_key`.
"""

# The Windows API names exist only on Windows, so pylint on other systems
# cannot see them.
# pylint: disable=no-member,invalid-name,too-few-public-methods

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable, Optional

from core import capture_error, keymap

LOG = logging.getLogger("offkey")

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10
VK_LCONTROL = 0xA2
# AltGr layouts make Windows add a Left Control event with this scan-code bit
# set before the Right Alt event; it is not a physical key press.
FAKE_CONTROL_SCAN_BIT = 0x200

_LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    """Windows KBDLLHOOKSTRUCT."""

    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_HOOKPROC = None


def _hookproc_type():
    global _HOOKPROC  # pylint: disable=global-statement
    if _HOOKPROC is None:
        _HOOKPROC = ctypes.WINFUNCTYPE(
            _LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    return _HOOKPROC


class Capture:
    """Runs a low-level keyboard hook on a background thread."""

    def __init__(self, on_key: Callable[[int, bool], bool],
                 is_forwarding: Callable[[int], bool],
                 ignore_injected: bool = True) -> None:
        """Args:
            on_key: called per transition; returns True to suppress it.
            is_forwarding: returns True while a key is being sent to the Pi.
            ignore_injected: pass events that other software injected through
                unchanged. Tests turn this off to capture injected keys.
        """
        self._ignore_injected = ignore_injected
        self._on_key = on_key
        self._is_forwarding = is_forwarding
        self._down = set()
        self._hook = None
        self._proc = None
        self._user32 = None
        self._thread_id = 0
        self._stopping = threading.Event()
        self._ready = threading.Event()
        self._error: Optional[Exception] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Install the hook on a new thread.

        Raises:
            CaptureError: If the hook cannot be installed.
        """
        self._thread = threading.Thread(target=self._thread_main, daemon=True)
        self._thread.start()
        self._ready.wait(10)
        if self._error is not None:
            raise self._error

    def stop(self) -> None:
        """Remove the hook and end the thread."""
        self._stopping.set()
        if self._user32 is not None and self._thread_id:
            self._user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _thread_main(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, _hookproc_type(), wintypes.HINSTANCE, wintypes.DWORD]
        user32.CallNextHookEx.restype = _LRESULT
        user32.CallNextHookEx.argtypes = [
            wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.PostThreadMessageW.argtypes = [
            wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        self._user32 = user32
        self._thread_id = kernel32.GetCurrentThreadId()

        self._proc = _hookproc_type()(self._callback)
        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            self._error = capture_error.CaptureError(
                "Windows refused the keyboard hook "
                f"(error {ctypes.get_last_error()}). Start offkey again from a "
                "normal desktop terminal.")
            self._ready.set()
            return
        self._ready.set()

        # Windows calls the hook while this thread waits for messages.
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(self._hook)

    def _callback(self, n_code, w_param, l_param):
        user32 = self._user32
        if n_code >= 0:
            try:
                if self._handle(w_param, ctypes.cast(
                        l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents):
                    return 1
            except Exception:  # pylint: disable=broad-exception-caught
                # Isolation point: an error here must not break typing.
                LOG.exception("keyboard hook error; key passed through")
        return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

    def _handle(self, w_param, event) -> bool:
        """Returns True to suppress the event."""
        if self._ignore_injected and event.flags & LLKHF_INJECTED:
            return False
        if event.vkCode == VK_LCONTROL and event.scanCode & FAKE_CONTROL_SCAN_BIT:
            return False
        down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
        if not down and w_param not in (WM_KEYUP, WM_SYSKEYUP):
            return False
        code = keymap.windows_to_linux(
            event.scanCode, bool(event.flags & LLKHF_EXTENDED), event.vkCode)
        if code is None:
            return False
        if down:
            if code in self._down:
                # Auto-repeat: hidden only while the key goes to the Pi.
                return self._is_forwarding(code)
            self._down.add(code)
        else:
            self._down.discard(code)
        return self._on_key(code, down)
