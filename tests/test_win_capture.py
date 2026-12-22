"""Windows hook logic (all platforms) and hook installation (Windows only)."""

import ctypes
import logging
import sys
import types

import pytest

from core import win_capture

SCAN_A, SCAN_RIGHT_ALT, SCAN_CONTROL = 0x1E, 0x38, 0x1D
KEY_A, KEY_RIGHTALT = 30, 100


def event(scan, flags=0, vk=0):
    return types.SimpleNamespace(scanCode=scan, flags=flags, vkCode=vk)


def make(suppress=True, forwarding=False, **kwargs):
    calls = []
    hook = win_capture.Capture(lambda code, down: calls.append((code, down)) or suppress,
                               lambda code: forwarding, **kwargs)
    return hook, calls


def test_press_and_release_are_reported_and_hidden():
    hook, calls = make()
    assert hook._handle(win_capture.WM_KEYDOWN, event(SCAN_A)) is True
    assert hook._handle(win_capture.WM_KEYUP, event(SCAN_A)) is True
    assert calls == [(KEY_A, True), (KEY_A, False)]


def test_system_key_messages_count_as_press_and_release():
    hook, calls = make()
    right_alt = event(SCAN_RIGHT_ALT, win_capture.LLKHF_EXTENDED)
    hook._handle(win_capture.WM_SYSKEYDOWN, right_alt)
    hook._handle(win_capture.WM_SYSKEYUP, right_alt)
    assert calls == [(KEY_RIGHTALT, True), (KEY_RIGHTALT, False)]


@pytest.mark.parametrize("forwarding", [True, False])
def test_auto_repeat_is_reported_once_and_hidden_only_while_forwarding(forwarding):
    hook, calls = make(forwarding=forwarding)
    hook._handle(win_capture.WM_KEYDOWN, event(SCAN_A))
    assert hook._handle(win_capture.WM_KEYDOWN, event(SCAN_A)) is forwarding
    assert calls == [(KEY_A, True)]


@pytest.mark.parametrize("message,key", [
    (win_capture.WM_KEYDOWN, event(SCAN_A, win_capture.LLKHF_INJECTED)),
    (win_capture.WM_KEYDOWN, event(win_capture.FAKE_CONTROL_SCAN_BIT | SCAN_CONTROL,
                                   vk=win_capture.VK_LCONTROL)),
    (win_capture.WM_QUIT, event(SCAN_A)),
    (win_capture.WM_KEYDOWN, event(0)),
])
def test_events_that_pass_through_unreported(message, key):
    hook, calls = make()
    assert hook._handle(message, key) is False
    assert calls == []


def test_injected_events_can_be_captured_for_checks():
    hook, calls = make(ignore_injected=False)
    hook._handle(win_capture.WM_KEYDOWN, event(SCAN_A, win_capture.LLKHF_INJECTED))
    assert calls == [(KEY_A, True)]


def test_an_error_in_the_handler_lets_the_key_through(caplog):
    hook, _ = make()
    hook._user32 = types.SimpleNamespace(CallNextHookEx=lambda *args: "next")
    data = win_capture.KBDLLHOOKSTRUCT(0, SCAN_A, 0, 0, 0)

    def boom(*_args):
        raise RuntimeError("boom")

    hook._handle = boom
    with caplog.at_level(logging.ERROR, logger="offkey"):
        assert hook._callback(0, win_capture.WM_KEYDOWN,
                              ctypes.addressof(data)) == "next"
    assert any("keyboard hook error" in r.getMessage() for r in caplog.records)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keyboard hook")
def test_the_real_hook_installs_and_stops():
    hook = win_capture.Capture(lambda code, down: False, lambda code: False)
    hook.start()
    try:
        assert hook._thread.is_alive()
    finally:
        hook.stop()
    assert not hook._thread.is_alive()
