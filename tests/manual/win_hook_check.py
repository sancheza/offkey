#!/usr/bin/env python3
"""win_hook_check.py

Manual check of the Windows keyboard hook. Installs the hook, injects a short
key sequence with SendInput, and prints the events the hook reported as JSON.
Every injected key is hidden from Windows, except F24 (unused), which is
sent twice to check that the hook can hide a key and can pass one through. Run it in an interactive desktop
session (an SSH session cannot see the keyboard).

Usage:
    win_hook_check.py
    win_hook_check.py --out result.json
"""

import argparse
import ctypes
import json
import sys
import time
from ctypes import wintypes

VERSION = "0.1.0"

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
INPUT_KEYBOARD = 1

# (scan code, extended) for each key, and the Linux code the hook should report.
F24_SCAN = 0x76
F24_VK = 0x87
F24_LINUX = 194

SEQUENCE = [
    ("a", 0x1E, False, 30),
    ("right alt", 0x38, True, 100),
    ("up arrow", 0x48, True, 103),
    ("right ctrl", 0x1D, True, 97),
    ("b held (auto-repeat)", 0x30, False, 48),
]


class KEYBDINPUT(ctypes.Structure):
    """Windows KEYBDINPUT."""
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    """Windows MOUSEINPUT (present so INPUT has the right size)."""
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    """Windows INPUT."""
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def send(scan: int, extended: bool, up: bool, strict: bool = True) -> int:
    """Inject one key transition by scan code; returns the number accepted."""
    flags = KEYEVENTF_SCANCODE
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    item = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, scan, flags, 0, 0))
    sent = ctypes.windll.user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT))
    if sent != 1 and strict:
        raise OSError(f"SendInput failed ({ctypes.get_last_error()})")
    return sent


def main(argv=None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(description="Check the Windows keyboard hook.")
    parser.add_argument("-v", "--version", action="version", version=f"win_hook_check {VERSION}")
    parser.add_argument("--out", help="write the JSON result to this file")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("error: this check runs on Windows", file=sys.stderr)
        return 1

    from core import capture_error, win_capture  # pylint: disable=import-outside-toplevel

    events = []
    suppress_f24 = {"value": True}

    def on_key(code, down):
        events.append([code, down])
        if code == F24_LINUX:
            return suppress_f24["value"]
        return True  # hide the injected key from Windows

    keys = win_capture.Capture(on_key, lambda code: False, ignore_injected=False)
    try:
        keys.start()
    except capture_error.CaptureError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    time.sleep(0.5)
    for _name, scan, extended, _linux in SEQUENCE[:-1]:
        send(scan, extended, up=False)
        send(scan, extended, up=True)
        time.sleep(0.05)
    _name, scan, extended, _linux = SEQUENCE[-1]
    send(scan, extended, up=False)   # held: three downs, as auto-repeat sends
    send(scan, extended, up=False)
    send(scan, extended, up=False)
    send(scan, extended, up=True)
    time.sleep(0.3)

    def held() -> bool:
        return bool(ctypes.windll.user32.GetAsyncKeyState(F24_VK) & 0x8000)

    # F24 while the hook hides it: Windows must not see it as pressed.
    sends = []
    sends.append(send(F24_SCAN, False, up=False, strict=False))
    time.sleep(0.2)
    hidden_pressed = held()
    sends.append(send(F24_SCAN, False, up=True, strict=False))
    time.sleep(0.2)
    # F24 while the hook passes it through: Windows must see it as pressed.
    suppress_f24["value"] = False
    sends.append(send(F24_SCAN, False, up=False, strict=False))
    time.sleep(0.2)
    passed_pressed = held()
    sends.append(send(F24_SCAN, False, up=True, strict=False))
    time.sleep(0.5)
    keys.stop()

    expected = []
    for _name, _scan, _ext, linux in SEQUENCE:
        expected += [[linux, True], [linux, False]]
    expected += [[F24_LINUX, True], [F24_LINUX, False]] * 2
    result = {"ok": events == expected and not hidden_pressed and passed_pressed,
              "hidden_key_seen_by_windows": hidden_pressed,
              "passed_key_seen_by_windows": passed_pressed,
              "f24_sendinput_results": sends,
              "expected": expected, "events": events}
    text = json.dumps(result)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
