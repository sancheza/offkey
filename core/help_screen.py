"""The `?` help screen of the terminal interface (dev ui-patterns section 42).

`build` returns styled lines, the same form the rest of the interface draws.
It fits 80 x 24.
"""

import os
from typing import List, Tuple

from core import devices

Line = List[Tuple[str, str]]  # (text, style)

WIDTH = 78
HEIGHT = 24  # rows the whole screen needs, footer included

BANNER = (
    "█▀▀█ █▀▀ █▀▀ █ ▄▀ █▀▀ █ █",
    "█  █ █▀▀ █▀▀ █▀▄  █▀▀ ▀▄▀",
    "▀▀▀▀ ▀   ▀   ▀  ▀ ▀▀▀  ▀ ",
)
TAGLINE = "super simple virtual keyboard"
WARNING = "⚠  While armed, all you type goes to the device, passwords included."

_SYMBOLS = (("Control+", "⌃"), ("Option+", "⌥"), ("Command+", "⌘"), ("Shift+", "⇧"),
            ("Windows+", "Win+"), ("Control", "Ctrl"))


def short_chord(text: str) -> str:
    """`Control+Option+Command+K` as `⌃⌥⌘K`; Windows names are shortened."""
    if "Windows" in text or "Alt" in text:
        return text.replace("Control", "Ctrl").replace("Windows", "Win")
    for word, symbol in _SYMBOLS[:4]:
        text = text.replace(word, symbol)
    return text


def key_rows(toggle: str, panic: str, latch: str) -> list:
    """The two key boxes: (heading, [(key, meaning)])."""
    keyboard = [(short_chord(toggle), "arm · disarm"),
                (short_chord(panic), "release and stop")]
    if latch:
        keyboard.append((f"tap {latch}", "pause · resume"))
    screen = [("↑↓ ⏎  1-9", "switch device"), ("s", "scan and pick"),
              ("↑↓ kj ⏎ r Esc", "in the scan list"), ("?", "this help"),
              ("q  Q  ⌃C", "quit")]
    return [("YOUR KEYBOARD", keyboard), ("THIS SCREEN", screen)]


def _file_name() -> str:
    path, home = devices.devices_file(), os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path


def how_rows() -> list:
    """(label, text) rows of the how-it-works box."""
    return [("1", "Arm to type on the device. Arm again to take your keyboard back."),
            ("2", "Disarmed, choose a device with ↑↓ ⏎ or press its number."),
            ("add", "./offkey --pair --host <address> --name <name>"),
            ("cast", "A Chromecast needs a standard text box; some apps ignore typing.")]


def edit_rows() -> list:
    """(label, text) rows about editing a saved device."""
    return [("file", f"{_file_name()}   (quit offkey first)"),
            ("address", 'change host = "..." under [devices.<name>]'),
            ("name", "rename [devices.<name>] (and default); keep psk_file")]


def _box(title: str, rows: list, width: int, key_width: int, height: int) -> List[Line]:
    """A rounded box of `height` content rows, `width` cells wide."""
    heading = f" {title} "
    lines: List[Line] = [[("╭─", "frame"), (heading, "head"),
                          ("─" * (width - 3 - len(heading)) + "╮", "frame")]]
    for index in range(height):
        key, meaning = rows[index] if index < len(rows) else ("", "")
        room = width - 4 - key_width - 1
        lines.append([("│ ", "frame"), (f"{key[:key_width]:<{key_width}} ", "key"),
                      (f"{meaning[:room]:<{room}}", "plain"), (" │", "frame")])
    lines.append([("╰" + "─" * (width - 2) + "╯", "frame")])
    return lines


def build(toggle: str, panic: str, latch: str, width: int, height: int) -> List[Line]:
    """The help screen for a terminal `width` by `height`."""
    margin = " " * max((width - WIDTH) // 2, 0)

    def centered(text: str, style: str) -> Line:
        return [(" " * max((WIDTH - len(text)) // 2, 0) + text, style)]

    lines = [centered(row, "key" if number == 1 else "accent")
             for number, row in enumerate(BANNER)]
    lines.append(centered(TAGLINE, "dim"))
    (left_title, left), (right_title, right) = key_rows(toggle, panic, latch)
    left_width = max([len(key) for key, _ in left])
    right_width = max([len(key) for key, _ in right])
    pairs = zip(_box(left_title, left, 39, left_width, 5),
                _box(right_title, right, 38, right_width, 5))
    lines += [first + [(" ", "plain")] + second for first, second in pairs]
    lines += _box("HOW IT WORKS", how_rows(), WIDTH, 4, 4)
    lines += _box("EDIT A SAVED DEVICE", edit_rows(), WIDTH, 7, 3)
    lines = lines[:max(height - 1, 0)]
    lines = [[(margin, "plain")] + line for line in lines]
    footer = (" press any key to go back" if width > WIDTH and height >= HEIGHT
              else " enlarge the window to see all of the help · any key goes back")
    if height >= HEIGHT:
        lines.append([(margin, "plain"), (WARNING, "key")])
    lines += [[] for _ in range(height - 1 - len(lines))]
    lines.append([(footer, "footer")])
    return lines
