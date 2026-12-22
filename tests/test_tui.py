"""Screen content and log formatting (no terminal needed)."""

import logging

from core import controller, log_format, tui
from tests.fakes import FakeSender


def snap(**kw):
    base = dict(version="0.1.0", host="pi", port=7878, connected=True, state="armed",
                latch_name="Right Option", toggle_text="Control+Option+Command+K",
                panic_text="Control+Option+Command+Esc", stats={}, logs=[])
    base.update(kw)
    return tui.Snapshot(**base)


def text(lines):
    return "\n".join("".join(t for t, _ in line) for line in lines)


def test_states_are_shown_with_meaning():
    for state, word in (("disarmed", "DISARMED"), ("armed", "ARMED"), ("paused", "PAUSED")):
        out = text(tui.build_lines(snap(state=state), 40))
        assert word in out
    assert "tap the latch key" in text(tui.build_lines(snap(state="paused"), 40))


def test_connection_and_latency():
    out = text(tui.build_lines(snap(connected=False), 40))
    assert "not connected" in out and "waiting for samples" in out
    stats = {"count": 12, "p50_ms": 3.1, "p95_ms": 8.4, "p99_ms": 14.0, "max_ms": 20.0}
    out = text(tui.build_lines(snap(stats=stats), 40))
    assert "p50 3.1 ms" in out and "12 samples" in out


def test_latch_line_hidden_when_off():
    assert "Tap Right Option" in text(tui.build_lines(snap(), 40))
    assert "Tap" not in text(tui.build_lines(snap(latch_name=""), 40))


def test_log_lines_fit_the_screen_and_keep_the_newest():
    logs = [("12:00:0%d" % i, "INFO", "event %d" % i) for i in range(9)]
    lines = tui.build_lines(snap(logs=logs), 20)
    assert len(lines) <= 20
    assert "event 8" in text(lines)
    assert "event 0" not in text(tui.build_lines(snap(logs=logs), 20))


def test_log_levels_use_adr_labels_and_styles():
    lines = tui.build_lines(snap(logs=[("12:00:00", "WARNING", "slow")]), 40)
    last = lines[-1]
    assert ("WARNING: ", "warning") in last


def test_log_buffer_keeps_recent_records():
    buf = tui.LogBuffer(size=3)
    log = logging.getLogger("test_buf")
    log.setLevel(logging.INFO)
    log.addHandler(buf)
    for i in range(5):
        log.info("msg %d", i)
    assert [r[2] for r in buf.recent(10)] == ["msg 2", "msg 3", "msg 4"]
    log.removeHandler(buf)


def test_chord_and_key_text_on_windows(monkeypatch):
    monkeypatch.setattr(tui.sys, "platform", "win32")
    assert tui.chord_text(["ctrl", "alt", "meta", "k"]) == "Control+Alt+Windows+K"
    assert tui.key_text("rightalt") == "Right Alt"
    assert tui.key_text("rightmeta") == "Right Windows"


def test_chord_and_key_text(monkeypatch):
    monkeypatch.setattr(tui.sys, "platform", "darwin")
    assert tui.chord_text(["ctrl", "alt", "meta", "k"]) == "Control+Option+Command+K"
    assert tui.chord_text(["ctrl", "alt", "meta", "esc"]) == "Control+Option+Command+Esc"
    assert tui.key_text("rightalt") == "Right Option"
    assert tui.key_text("none") == ""


def test_controller_state_names():
    ctl = controller.Controller(FakeSender(), [(29,)], [(1,)], latch=100)
    assert ctl.state == "disarmed"
    ctl.arm()
    assert ctl.state == "armed"
    ctl.paused = True
    assert ctl.state == "paused"


def test_log_label_padding_and_cleaning():
    assert log_format.label("INFO") == "INFO:    "
    assert log_format.label("WARNING") == "WARNING: "
    assert log_format.clean("WARNING: slow") == "slow"
    assert log_format.clean("not WARNING: x") == "not WARNING: x"


def test_formatter_colors_follow_the_adr(monkeypatch):
    record = logging.LogRecord("x", logging.WARNING, "f", 1, "ERROR in body", None, None)
    colored = log_format.ConsoleFormatter(color=True).format(record)
    assert "\033[38;5;214mWARNING\033[0m:" in colored
    assert "\033[31mERROR\033[0m" in colored
    plain = log_format.ConsoleFormatter(color=False).format(record)
    assert plain == "WARNING: ERROR in body"


def test_color_switches(monkeypatch):
    class Tty:
        @staticmethod
        def isatty():
            return True
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    assert log_format.use_color(Tty()) is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert log_format.use_color(Tty()) is False
    monkeypatch.delenv("NO_COLOR")
    assert log_format.use_color(object()) is False
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert log_format.use_color(object()) is True


def test_keystroke_latency_line():
    stats = {"count": 40, "p50_ms": 5.0, "p95_ms": 9.0, "p99_ms": 12.0, "max_ms": 20.0}
    out = text(tui.build_lines(snap(key_stats=stats, key_last_ms=6.2), 40))
    assert "last 6.2 ms" in out and "p95 9.0 ms" in out and "last 40 keys" in out
    assert "send a key to measure" in text(tui.build_lines(snap(), 40))


def test_scan_progress_screen():
    out = text(tui.build_scan_lines("192.168.0.0/24", 120, 254))
    assert "192.168.0.0/24" in out and "120 of 254 addresses" in out
    assert "starting" in text(tui.build_scan_lines("x", 0, 0))


def test_pick_list_marks_the_selected_row():
    found = [("192.168.0.10", "pi.home"), ("192.168.0.20", "")]
    lines = tui.build_picklist("192.168.0.0/24", found, 1)
    out = text(lines)
    assert "2 found on 192.168.0.0/24" in out
    assert "  > 192.168.0.20" in out and "    192.168.0.10" in out
    assert "Enter pick" in out
    selected_row = [line for line in lines if line and line[0][0].startswith("  > ")][0]
    assert selected_row[0][1] == "info" and "192.168.0.20" in selected_row[0][0]


def test_empty_pick_list_explains_what_to_check():
    out = text(tui.build_picklist("192.168.0.0/24", [], 0))
    assert "No offkeyd targets found on 192.168.0.0/24" in out and "[scan] network" in out
    assert "range too large" in text(tui.build_picklist("", [], 0, "range too large"))


def test_interface_lists_the_scan_key():
    assert "scan the network for targets" in text(tui.build_lines(snap(), 40))
