from core import keymap
from core.controller import Controller
from tests.fakes import FakeSender

CTRL, ALT, META, K, ESC, A, SHIFT = 29, 56, 125, 37, 1, 30, 42
TOGGLE = keymap.resolve_chord(["ctrl", "alt", "meta", "k"])
PANIC = keymap.resolve_chord(["ctrl", "alt", "meta", "esc"])


def make(connected=True):
    sender = FakeSender(connected)
    notes = []
    return Controller(sender, TOGGLE, PANIC, notify=notes.append), sender, notes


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


RALT = 100


def make_latch():
    sender = FakeSender()
    notes = []
    ctl = Controller(sender, TOGGLE, PANIC, latch=RALT, notify=notes.append)
    press_chord(ctl)
    release_chord(ctl)
    return ctl, sender, notes


def test_latch_tap_pauses_and_resumes():
    ctl, sender, _ = make_latch()
    assert ctl.handle(RALT, True) is True      # held back from the Mac
    assert ctl.handle(RALT, False) is True     # tap: switch to paused
    assert ctl.armed and ctl.paused
    assert sender.sent == []                   # the latch key never reaches the Pi
    assert ctl.handle(A, True) is False        # paused: key stays on the Mac
    assert ctl.handle(A, False) is False
    assert ctl.handle(RALT, True) is False     # paused: passes through
    assert ctl.handle(RALT, False) is False    # tap: back to armed
    assert not ctl.paused
    assert ctl.handle(A, True) is True
    assert sender.sent == [("down", A)]


def test_latch_held_with_another_key_is_a_modifier_on_the_pi():
    ctl, sender, _ = make_latch()
    assert ctl.handle(RALT, True) is True
    assert sender.sent == []                   # not sent until another key
    assert ctl.handle(A, True) is True
    assert sender.sent == [("down", RALT), ("down", A)]
    ctl.handle(A, False)
    assert ctl.handle(RALT, False) is True
    assert sender.sent[-2:] == [("up", A), ("up", RALT)]
    assert not ctl.paused


def test_latch_held_with_another_key_while_paused_stays_on_the_mac():
    ctl, sender, _ = make_latch()
    ctl.handle(RALT, True)
    ctl.handle(RALT, False)                    # paused
    assert ctl.handle(RALT, True) is False
    assert ctl.handle(A, True) is False        # modifier use, not a tap
    assert ctl.handle(A, False) is False
    assert ctl.handle(RALT, False) is False
    assert ctl.paused                          # still paused
    assert sender.sent == []


def test_pausing_releases_keys_held_on_the_pi():
    ctl, sender, _ = make_latch()
    ctl.handle(A, True)
    ctl.handle(RALT, True)
    ctl.handle(RALT, False)
    assert ("up", A) in sender.sent
    assert sender.release_all_calls == 1
    assert ctl.handle(A, False) is False       # the Mac sees the release


def test_resume_lets_held_local_keys_release_on_the_mac():
    ctl, sender, _ = make_latch()
    ctl.handle(RALT, True)
    ctl.handle(RALT, False)                    # paused
    ctl.handle(SHIFT, True)                    # pressed on the Mac
    ctl.handle(RALT, True)
    ctl.handle(RALT, False)                    # resume
    assert ctl.handle(SHIFT, False) is False   # release goes to the Mac
    assert sender.sent == []


def test_latch_ignored_when_disarmed_or_unset():
    sender = FakeSender()
    ctl = Controller(sender, TOGGLE, PANIC, latch=RALT)
    assert ctl.handle(RALT, True) is False
    assert ctl.handle(RALT, False) is False
    ctl2, sender2, _ = make()
    press_chord(ctl2)
    release_chord(ctl2)
    assert ctl2.handle(RALT, True) is True     # forwarded as an ordinary key
    assert sender2.sent == [("down", RALT)]


def test_disarm_from_paused_state():
    ctl, _sender, _ = make_latch()
    ctl.handle(RALT, True)
    ctl.handle(RALT, False)
    assert ctl.paused
    press_chord(ctl)
    assert not ctl.armed and not ctl.paused


def test_resolve_key():
    from core import keymap
    assert keymap.resolve_key("RightAlt") == RALT
    import pytest
    with pytest.raises(ValueError):
        keymap.resolve_key("alt")
