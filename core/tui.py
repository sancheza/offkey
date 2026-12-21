"""Terminal interface for the sender.

`build_lines` turns a snapshot of the sender's state into styled lines (pure
and tested); `run` draws them with `curses`.
"""

import collections
import contextlib
import curses
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional, Tuple

from core import log_format

Line = List[Tuple[str, str]]  # (text, style)

STATE_TEXT = {
    "disarmed": ("DISARMED", "dim", "keys stay on this computer"),
    "armed": ("ARMED", "info", "keys go to the Pi"),
    "paused": ("PAUSED", "warning", "keys stay on this computer; tap the latch key to send to the Pi"),
}


@dataclass
class Snapshot:
    """Everything the screen shows."""

    version: str
    host: str
    port: int
    connected: bool
    state: str
    latch_name: str
    toggle_text: str
    panic_text: str
    stats: Dict[str, float] = field(default_factory=dict)
    key_stats: Dict[str, float] = field(default_factory=dict)
    key_last_ms: float = 0.0
    logs: List[Tuple[str, str, str]] = field(default_factory=list)  # time, level, text


class LogBuffer(logging.Handler):
    """Keeps the most recent log records for the screen."""

    def __init__(self, size: int = 200) -> None:
        super().__init__()
        self._records: Deque[Tuple[str, str, str]] = collections.deque(maxlen=size)

    def emit(self, record: logging.LogRecord) -> None:
        text = log_format.clean(record.getMessage())
        stamp = time.strftime("%H:%M:%S", time.localtime(record.created))
        self._records.append((stamp, record.levelname, text))

    def recent(self, count: int) -> List[Tuple[str, str, str]]:
        """The last `count` records, oldest first."""
        return list(self._records)[-count:]


def build_lines(snap: Snapshot, height: int) -> List[Line]:
    """Styled lines for a screen `height` rows tall."""
    word, style, meaning = STATE_TEXT.get(snap.state, STATE_TEXT["disarmed"])
    link_style, link_text = ("info", "connected") if snap.connected else ("error", "not connected")
    lines: List[Line] = [
        [(f"offkey {snap.version}", "bold")],
        [],
        [("Pi        ", "label"), (f"{snap.host}:{snap.port}  ", "plain"), (link_text, link_style)],
        [("State     ", "label"), (word, style), (f"  {meaning}", "plain")],
    ]
    if snap.stats:
        s = snap.stats
        lines.append([("Latency   ", "label"), (
            f"p50 {s['p50_ms']:.1f} ms   p95 {s['p95_ms']:.1f} ms   "
            f"p99 {s['p99_ms']:.1f} ms   ({int(s['count'])} samples)", "plain")])
    else:
        lines.append([("Latency   ", "label"), ("waiting for samples", "dim")])
    if snap.key_stats:
        k = snap.key_stats
        lines.append([("Keystroke ", "label"), (
            f"last {snap.key_last_ms:.1f} ms   p50 {k['p50_ms']:.1f} ms   "
            f"p95 {k['p95_ms']:.1f} ms   p99 {k['p99_ms']:.1f} ms   "
            f"(last {int(k['count'])} keys)", "plain")])
    else:
        lines.append([("Keystroke ", "label"), ("send a key to measure; needs an updated target", "dim")])
    lines += [
        [],
        [("Keys", "bold")],
        [(f"  {snap.toggle_text:<34}", "plain"), ("arm or disarm", "plain")],
        [(f"  {snap.panic_text:<34}", "plain"), ("disarm and release every key on the Pi", "plain")],
    ]
    if snap.latch_name:
        lines.append([(f"  Tap {snap.latch_name:<30}", "plain"),
                      ("switch between the Pi and this computer while armed", "plain")])
    lines += [
        [("  q or Control+C", "plain"), ("                     quit (works while disarmed or paused)", "plain")],
        [],
        [("Log", "bold")],
    ]
    room = max(0, height - len(lines))
    for stamp, level, text in snap.logs[-room:] if room else []:
        style_name = level.lower() if level.lower() in ("info", "warning", "error", "debug") else "plain"
        lines.append([(f"{stamp} ", "dim"), (log_format.label(level), style_name), (text, "plain")])
    return lines


def _init_styles() -> Dict[str, int]:
    styles = {"plain": 0, "bold": curses.A_BOLD, "dim": curses.A_DIM, "label": curses.A_DIM,
              "info": 0, "warning": 0, "error": 0, "debug": 0}
    import os  # pylint: disable=import-outside-toplevel

    if os.environ.get("NO_COLOR") or not curses.has_colors():
        styles["warning"] = curses.A_BOLD
        styles["error"] = curses.A_BOLD | curses.A_REVERSE
        return styles
    curses.start_color()
    curses.use_default_colors()
    amber = 214 if curses.COLORS >= 256 else curses.COLOR_YELLOW
    for index, (name, color) in enumerate(
            (("info", curses.COLOR_GREEN), ("warning", amber),
             ("error", curses.COLOR_RED), ("debug", curses.COLOR_CYAN)), start=1):
        curses.init_pair(index, color, -1)
        styles[name] = curses.color_pair(index)
    return styles


def _draw(screen, styles: Dict[str, int], lines: List[Line]) -> None:
    height, width = screen.getmaxyx()
    screen.erase()
    for row, line in enumerate(lines[:height]):
        col = 0
        for text, style in line:
            if col >= width - 1:
                break
            try:
                screen.addnstr(row, col, text, width - 1 - col, styles.get(style, 0))
            except curses.error:
                # A write into the last cell of a small terminal raises; ignore it.
                pass
            col += len(text)
    screen.refresh()


def run(snapshot: Callable[[], Snapshot], should_quit: Callable[[], bool]) -> None:
    """Draw the screen until the user quits (`q` or Control+C) or `should_quit()`."""
    def loop(screen) -> None:
        curses.curs_set(0)
        screen.timeout(200)
        styles = _init_styles()
        while not should_quit():
            height, _ = screen.getmaxyx()
            _draw(screen, styles, build_lines(snapshot(), height))
            key = screen.getch()
            if key in (ord("q"), ord("Q"), 3):
                return

    with contextlib.suppress(KeyboardInterrupt):
        curses.wrapper(loop)


def chord_text(names: List[str]) -> str:
    """`ctrl+alt+meta+k` as `Control+Option+Command+K` (macOS wording)."""
    words = {"ctrl": "Control", "alt": "Option", "meta": "Command", "shift": "Shift",
             "esc": "Esc"}
    return "+".join(words.get(n.lower(), n.upper() if len(n) == 1 else n.capitalize())
                    for n in names)


def key_text(name: Optional[str]) -> str:
    """Readable name for a latch key such as `rightalt`."""
    names = {"rightalt": "Right Option", "rightmeta": "Right Command",
             "rightctrl": "Right Control", "capslock": "Caps Lock"}
    if not name or name.lower() == "none":
        return ""
    return names.get(name.lower(), name)
