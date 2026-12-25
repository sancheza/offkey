"""The `?` help screen."""

import curses

import pytest

from core import help_screen, tui

CHORDS = ("Control+Option+Command+K", "Control+Option+Command+Esc", "Right Option")


def text(lines):
    return ["".join(part for part, _ in line) for line in lines]


def test_it_fits_80_by_24_with_every_key_and_the_edit_instructions():
    rows = text(help_screen.build(*CHORDS, 80, 24))
    assert len(rows) == 24 and max(len(row) for row in rows) <= 79
    screen = "\n".join(rows)
    for shown in ("⌃⌥⌘K", "⌃⌥⌘Esc", "tap Right Option", "↑↓ ⏎  1-9", "scan and pick",
                  "↑↓ kj ⏎ r Esc", "this help", "q  Q  ⌃C", "devices.toml", "psk_file",
                  "passwords included", "press any key to go back"):
        assert shown in screen


def test_box_borders_line_up():
    rows = text(help_screen.build(*CHORDS, 80, 24))
    assert {len(row) for row in rows if row.endswith(("│", "╮", "╯"))} == {79}


@pytest.mark.parametrize("width,height", [(20, 5), (80, 1), (200, 60)])
def test_any_size_builds(width, height):
    assert help_screen.build(*CHORDS, width, height)


def test_windows_chords_are_shortened():
    assert help_screen.short_chord("Control+Alt+Windows+K") == "Ctrl+Alt+Win+K"


def test_any_key_closes_help_but_a_timeout_or_resize_does_not(monkeypatch):
    keys = [-1, curses.KEY_RESIZE, ord("x"), ord("y")]
    drawn = []

    class Screen:
        def getmaxyx(self):
            return 24, 80

        def getch(self):
            return keys.pop(0)

    monkeypatch.setattr(tui, "_draw", lambda screen, styles, lines: drawn.append(lines))
    snap = tui.Snapshot(version="0", host="h", port=1, connected=True, state="disarmed",
                        latch_name="Right Option", toggle_text=CHORDS[0], panic_text=CHORDS[1])
    tui._show_help(Screen(), {}, snap, lambda: False)
    assert keys == [ord("y")] and len(drawn) == 3
