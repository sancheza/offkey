"""mac_capture: events that must never crash the capture thread (macOS only)."""

import logging

import pytest

pytest.importorskip("Quartz")
from core import mac_capture  # noqa: E402  pylint: disable=wrong-import-position


def make(on_key=None):
    calls = []
    capture = mac_capture.Capture(on_key or (lambda code, down: calls.append((code, down)) or False),
                                  lambda code: False)
    return capture, calls


def test_modifier_event_with_an_unknown_keycode_passes_through(caplog):
    capture, calls = make()
    event = object()
    with caplog.at_level(logging.WARNING, logger="offkey"):
        # Keycode 0 is the letter A, which is not a modifier key.
        assert capture._modifier(event, 0, 30) is event  # pylint: disable=protected-access
        assert capture._modifier(event, 0, 30) is event  # pylint: disable=protected-access
    assert calls == []
    assert [r.getMessage() for r in caplog.records].count(
        "ignored a modifier-change event with keycode 0") == 1  # logged once


def test_an_error_in_the_handler_lets_the_key_through(caplog):
    capture, _ = make()

    def boom(*_args):
        raise RuntimeError("boom")

    capture._handle_event = boom  # pylint: disable=protected-access
    event = object()
    with caplog.at_level(logging.ERROR, logger="offkey"):
        assert capture._callback(None, 10, event, None) is event  # pylint: disable=protected-access
    assert any("keyboard event error" in r.getMessage() for r in caplog.records)


KEY_A, KEY_LEFTSHIFT, KEY_CAPSLOCK = 30, 42, 58


@pytest.fixture
def quartz(monkeypatch):
    """Read event fields and flags from a dict in place of a real CGEvent."""
    q = mac_capture.Quartz
    monkeypatch.setattr(q, "CGEventGetIntegerValueField",
                        lambda event, field: event.get(field, 0))
    monkeypatch.setattr(q, "CGEventGetFlags", lambda event: event.get("flags", 0))
    return q


def event_for(q, keycode, repeat=0, flags=0):
    return {q.kCGKeyboardEventKeycode: keycode,
            q.kCGKeyboardEventAutorepeat: repeat, "flags": flags}


@pytest.mark.parametrize("suppress", [True, False])
def test_press_and_release_are_reported(quartz, suppress):
    calls = []
    capture, _ = make(lambda code, down: calls.append((code, down)) or suppress)
    event = event_for(quartz, 0)
    for kind in (quartz.kCGEventKeyDown, quartz.kCGEventKeyUp):
        assert capture._handle_event(kind, event) is (None if suppress else event)
    assert calls == [(KEY_A, True), (KEY_A, False)]


@pytest.mark.parametrize("forwarding", [True, False])
def test_auto_repeat_is_never_reported(quartz, forwarding):
    calls = []
    capture = mac_capture.Capture(lambda *args: calls.append(args), lambda code: forwarding)
    event = event_for(quartz, 0, repeat=1)
    result = capture._handle_event(quartz.kCGEventKeyDown, event)
    assert result is (None if forwarding else event)
    assert calls == []


def test_modifier_press_and_release_follow_the_side_specific_bit(quartz):
    capture, calls = make()
    for flags in (0x00000002, 0):
        capture._handle_event(quartz.kCGEventFlagsChanged,
                              event_for(quartz, 56, flags=flags))
    assert calls == [(KEY_LEFTSHIFT, True), (KEY_LEFTSHIFT, False)]


def test_caps_lock_sends_a_press_and_a_release(quartz):
    capture, calls = make()
    capture._handle_event(quartz.kCGEventFlagsChanged, event_for(quartz, 57))
    assert calls == [(KEY_CAPSLOCK, True), (KEY_CAPSLOCK, False)]


def test_a_disabled_tap_is_enabled_again(quartz, monkeypatch):
    enabled = []
    monkeypatch.setattr(quartz, "CGEventTapEnable", lambda tap, on: enabled.append(on))
    capture, calls = make()
    capture._handle_event(quartz.kCGEventTapDisabledByTimeout, {})
    assert enabled == [True]
    assert calls == []


def test_refused_tap_raises_with_the_settings_to_change(quartz, monkeypatch):
    monkeypatch.setattr(quartz, "CGPreflightListenEventAccess", lambda: True)
    monkeypatch.setattr(quartz, "CGEventTapCreate", lambda *args: None)
    capture, _ = make()
    with pytest.raises(mac_capture.CapturePermissionError, match="Input Monitoring"):
        capture.start()
