from core import keymap
from core.controller import Controller
from tests.fakes import FakeSender

CTRL, ALT, META, K, ESC, A, SHIFT = 29, 56, 125, 37, 1, 30, 42
TOGGLE = keymap.resolve_chord(["ctrl", "alt", "meta", "k"])
PANIC = keymap.resolve_chord(["ctrl", "alt", "meta", "esc"])


def make(connected=True):
    sender = FakeSender(connected)
    notes = []
    return Controller(sender, TOGGLE, PANIC, notes.append), sender, notes


def press_chord(ctl, final=K):
    for code in (CTRL, ALT, META):
        ctl.handle(code, True)
    return ctl.handle(final, True)


def release_chord(ctl, final=K):
    out = [ctl.handle(final, False)]
    for code in (META, ALT, CTRL):
        out.append(ctl.handle(code, False))
    return out


def test_disarmed_passes_everything_through():
    ctl, sender, _ = make()
    assert ctl.handle(A, True) is False
    assert ctl.handle(A, False) is False
    assert sender.sent == []


def test_toggle_arms_and_hides_chord_key():
    ctl, sender, _ = make()
    assert press_chord(ctl) is True
    assert ctl.armed
    assert sender.sent == []
    results = release_chord(ctl)
    # K up is consumed; modifiers held at arm time pass through to the Mac.
    assert results == [True, False, False, False]


def test_armed_forwards_and_suppresses():
    ctl, sender, _ = make()
    press_chord(ctl)
    release_chord(ctl)
    assert ctl.handle(A, True) is True
    assert ctl.handle(A, False) is True
    assert sender.sent == [("down", A), ("up", A)]


def test_repeat_is_not_resent():
    ctl, sender, _ = make()
    press_chord(ctl)
    release_chord(ctl)
    ctl.handle(A, True)
    ctl.handle(A, True)
    assert sender.sent == [("down", A)]
    assert ctl.is_forwarding(A)


def test_disarm_releases_forwarded_keys():
    ctl, sender, _ = make()
    press_chord(ctl)
    release_chord(ctl)
    ctl.handle(SHIFT, True)
    ctl.handle(A, True)
    press_chord(ctl)  # second toggle while shift and a are held
    assert not ctl.armed
    ups = [e for e in sender.sent if e[0] == "up"]
    assert ("up", SHIFT) in ups and ("up", A) in ups
    assert sender.release_all_calls == 1


def test_panic_disarms_and_releases():
    ctl, sender, _ = make()
    press_chord(ctl)
    release_chord(ctl)
    ctl.handle(A, True)
    assert press_chord(ctl, final=ESC) is True
    assert not ctl.armed
    assert ("up", A) in sender.sent
    assert sender.release_all_calls == 1


def test_cannot_arm_when_disconnected():
    ctl, sender, notes = make(connected=False)
    assert press_chord(ctl) is True
    assert not ctl.armed
    assert any("not connected" in n for n in notes)


def test_connection_lost_returns_keyboard():
    ctl, sender, _ = make()
    press_chord(ctl)
    release_chord(ctl)
    ctl.handle(A, True)
    ctl.connection_lost()
    assert not ctl.armed
    assert ctl.handle(A, False) is False
