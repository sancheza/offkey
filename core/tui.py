"""Terminal interface for the sender.

`build_lines` turns a snapshot of the sender's state into styled lines (pure
and tested); `run` draws them with `curses`.
"""

import collections
import contextlib
import curses
import logging
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from core import help_screen, log_format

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
    kind: str = "offkeyd"
    device: str = ""  # name of the connected saved device
    devices: List[Tuple[str, str, str]] = field(default_factory=list)  # name, type, host
    selected: int = -1  # row the arrows are on, shown while disarmed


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


def _latency_lines(snap: Snapshot) -> List[Line]:
    """The heartbeat and keystroke round-trip rows."""
    lines: List[Line] = []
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
    return lines


def _device_lines(snap: Snapshot) -> List[Line]:
    """One numbered row for each saved device, the current one marked."""
    width = max(len(name) for name, _, _ in snap.devices)
    lines: List[Line] = []
    for number, (name, kind, host) in enumerate(snap.devices, start=1):
        current = name == snap.device
        marked = snap.state == "disarmed" and number - 1 == snap.selected
        key = str(number) if number <= 9 else " "
        kind_text = "Chromecast" if kind == "chromecast" else "offkeyd"
        lines.append([(f"{'>' if marked else ' '} {key}  {name:<{width}}  {kind_text:<10}  {host}"
                       + ("   (current)" if current else ""), "bold" if marked else "info" if current else "plain")])
    return lines


def build_lines(snap: Snapshot, height: int) -> List[Line]:
    """Styled lines for a screen `height` rows tall."""
    word, style, meaning = STATE_TEXT.get(snap.state, STATE_TEXT["disarmed"])
    cast = snap.kind == "chromecast"
    target = "Chromecast" if cast else "Pi"
    meaning = meaning.replace("the Pi", f"the {target}")
    link_style, link_text = ("info", "connected") if snap.connected else ("error", "not connected")
    lines: List[Line] = [
        [(f"offkey {snap.version}", "bold"), ("    ? help", "dim")],
        [],
        [("Target    " if cast else "Pi        ", "label"), (f"{snap.host}:{snap.port}  ", "plain"), (link_text, link_style)],
        [("State     ", "label"), (word, style), (f"  {meaning}", "plain")],
    ]
    if not cast:  # the Chromecast protocol reports no round trips
        lines += _latency_lines(snap)
    if snap.devices:
        lines += [[], [("Devices", "bold"), ("  ↑↓ then Enter, or a number, to switch", "dim")]]
        lines += _device_lines(snap)
    lines += [
        [],
        [("Keys", "bold")],
        [(f"  {snap.toggle_text:<34}", "plain"), ("arm or disarm", "plain")],
        [(f"  {snap.panic_text:<34}", "plain"), (f"disarm and release every key on the {target}", "plain")],
    ]
    if snap.latch_name:
        lines.append([(f"  Tap {snap.latch_name:<30}", "plain"),
                      (f"switch between the {target} and this computer while armed", "plain")])
    lines += [
        [("  s", "plain"), ("                                 scan the network for targets and pick one", "plain")],
        [("  q or Control+C", "plain"), ("                     quit", "plain")],
        [("  s, q and the numbers reach this screen only while disarmed or paused", "dim")],
        [],
        [("Log", "bold")],
    ]
    room = max(0, height - len(lines))
    for stamp, level, text in snap.logs[-room:] if room else []:
        style_name = level.lower() if level.lower() in ("info", "warning", "error", "debug") else "plain"
        lines.append([(f"{stamp} ", "dim"), (log_format.label(level), style_name), (text, "plain")])
    return lines


def build_scan_lines(label: str, done: int, total: int) -> List[Line]:
    """The screen shown while a scan runs."""
    progress = f"{done} of {total} addresses" if total else "starting"
    return [[("Scan for targets", "bold")], [],
            [(f"Scanning {label} ... {progress}", "plain")], [],
            [("Esc cancels", "dim")]]


def build_picklist(label: str, found: List[Tuple[str, str]], selected: int,
                   message: str = "") -> List[Line]:
    """The pick list: one row per target, the selected row marked."""
    lines: List[Line] = [[("Scan for targets", "bold")], []]
    if message:
        lines += [[(message, "error")], []]
    if not found:
        lines += [[(f"No offkeyd targets found on {label}.", "warning")],
                  [("Check that the service is running and the port is open, or set "
                    "`[scan] network` in offkey.toml.", "dim")]]
    else:
        lines.append([(f"{len(found)} found on {label}:", "plain")])
        for index, (host, name) in enumerate(found):
            marker = ">" if index == selected else " "
            style = "info" if index == selected else "plain"
            lines.append([(f"  {marker} {host:<16} {name}", style)])
    lines += [[], [("Up/Down choose   Enter pick   r scan again   Esc cancel", "dim")]]
    return lines


def _scan_and_pick(screen, styles: Dict[str, int],
                   scan_fn: Callable) -> Optional[str]:
    """Run a scan with progress, then let the user pick. Returns the address,
    or None when cancelled."""
    while True:
        state: Dict[str, Any] = {"done": 0, "total": 0, "error": ""}
        results: list = []

        def work() -> None:
            try:
                results.append(scan_fn(lambda d, t: state.update(done=d, total=t)))
            except (ValueError, OSError) as error:
                state["error"] = str(error)

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        label = "the network"
        while worker.is_alive():
            _draw(screen, styles, build_scan_lines(label, int(state["done"]), int(state["total"])))
            if screen.getch() in (27, ord("q")):
                return None
        if state["error"]:
            _draw(screen, styles, build_picklist("", [], 0, str(state["error"])))
            screen.timeout(-1)
            screen.getch()
            screen.timeout(200)
            return None
        label, found = results[0]
        outcome = _pick(screen, styles, label, [(f.host, f.name) for f in found])
        if outcome != "rescan":
            return outcome


def _pick(screen, styles: Dict[str, int], label: str,
          found: List[Tuple[str, str]]) -> Optional[str]:
    """The pick list. Returns an address, "rescan", or None to cancel."""
    selected = 0
    screen.timeout(-1)
    try:
        while True:
            _draw(screen, styles, build_picklist(label, found, selected))
            key = screen.getch()
            if key in (curses.KEY_UP, ord("k")) and found:
                selected = (selected - 1) % len(found)
            elif key in (curses.KEY_DOWN, ord("j")) and found:
                selected = (selected + 1) % len(found)
            elif key in (10, 13, curses.KEY_ENTER) and found:
                return found[selected][0]
            elif key in (ord("r"), ord("R")):
                return "rescan"
            elif key in (27, ord("q")):
                return None
    finally:
        screen.timeout(200)


def _init_styles() -> Dict[str, int]:
    styles = {"plain": 0, "bold": curses.A_BOLD, "dim": curses.A_DIM, "label": curses.A_DIM,
              "info": 0, "warning": 0, "error": 0, "debug": 0}
    import os  # pylint: disable=import-outside-toplevel

    styles.update(accent=curses.A_BOLD, frame=0, head=curses.A_REVERSE | curses.A_BOLD,
                  key=curses.A_BOLD, footer=curses.A_REVERSE)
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
    styles.update(accent=styles["info"] | curses.A_BOLD, frame=styles["info"],
                  head=styles["info"] | curses.A_REVERSE | curses.A_BOLD,
                  key=styles["warning"] | curses.A_BOLD)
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


def device_for_key(snap: Snapshot, key: int) -> str:
    """The saved device a number key switches to, or "" for none."""
    index = key - ord("1")
    if 0 <= index < min(9, len(snap.devices)) and snap.devices[index][0] != snap.device:
        return snap.devices[index][0]
    return ""


def _show_help(screen, styles: Dict[str, int], snap: Snapshot,
               should_quit: Callable[[], bool]) -> None:
    """Show the help screen until a key is pressed; resizing redraws it."""
    while not should_quit():
        height, width = screen.getmaxyx()
        _draw(screen, styles, help_screen.build(
            snap.toggle_text, snap.panic_text, snap.latch_name, width, height))
        if screen.getch() not in (-1, curses.KEY_RESIZE):
            return


def move_selection(snap: Snapshot, selected: int, key: int) -> Tuple[int, str]:
    """Apply an arrow or Enter to the device list, only while disarmed.

    Returns (row now selected, name of the device to switch to or "").
    """
    count = len(snap.devices)
    if snap.state != "disarmed" or not count:
        return selected, ""
    if key in (curses.KEY_UP, ord("k")):
        return (selected - 1) % count, ""
    if key in (curses.KEY_DOWN, ord("j")):
        return (selected + 1) % count, ""
    if key in (10, 13, curses.KEY_ENTER) and 0 <= selected < count:
        name = snap.devices[selected][0]
        return selected, "" if name == snap.device else name
    return selected, ""


def run(snapshot: Callable[[], Snapshot], should_quit: Callable[[], bool],
        scan_fn: Optional[Callable] = None) -> Optional[str]:
    """Draw the screen until the user quits (`q` or Control+C) or `should_quit()`.

    `scan_fn(progress)` returns (range label, found targets); the `s` key runs
    it and shows a pick list. A number key picks a saved device. Returns the
    address picked, `@name` for a saved device, or None.
    """
    picked: List[Optional[str]] = [None]

    def loop(screen) -> None:
        curses.curs_set(0)
        screen.timeout(200)
        styles = _init_styles()
        selected = None
        while not should_quit():
            height, _ = screen.getmaxyx()
            snap = snapshot()
            if selected is None:  # start on the current device
                names = [name for name, _, _ in snap.devices]
                selected = names.index(snap.device) if snap.device in names else 0
            snap = replace(snap, selected=selected)
            _draw(screen, styles, build_lines(snap, height))
            key = screen.getch()
            selected, name = move_selection(snap, selected, key)
            name = name or device_for_key(snap, key)
            if name:
                picked[0] = f"@{name}"
                return
            if key in (ord("q"), ord("Q"), 3):
                return
            if key == ord("?"):
                _show_help(screen, styles, snap, should_quit)
            if key in (ord("s"), ord("S")) and scan_fn is not None:
                choice = _scan_and_pick(screen, styles, scan_fn)
                if choice:
                    picked[0] = choice
                    return

    with contextlib.suppress(KeyboardInterrupt):
        curses.wrapper(loop)
    return picked[0]


def chord_text(names: List[str]) -> str:
    """`ctrl+alt+meta+k` as `Control+Option+Command+K`.

    Windows names the same keys `Control+Alt+Windows+K`.
    """
    words = {"ctrl": "Control", "alt": "Option", "meta": "Command",
             "shift": "Shift", "esc": "Esc"}
    if sys.platform == "win32":
        words.update(alt="Alt", meta="Windows")
    return "+".join(words.get(n.lower(), n.upper() if len(n) == 1 else n.capitalize())
                    for n in names)


def key_text(name: Optional[str]) -> str:
    """Readable name for a latch key such as `rightalt`."""
    names = {"rightalt": "Right Option", "rightmeta": "Right Command",
             "rightctrl": "Right Control", "capslock": "Caps Lock"}
    if sys.platform == "win32":
        names.update(rightalt="Right Alt", rightmeta="Right Windows")
    if not name or name.lower() == "none":
        return ""
    return names.get(name.lower(), name)
