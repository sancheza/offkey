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
