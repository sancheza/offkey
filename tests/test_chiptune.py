"""The arm and disarm tunes."""

import wave

from core import chiptune, controller, keymap, paths
from tests.fakes import FakeSender


def test_tunes_rise_on_arm_and_fall_on_disarm():
    assert list(chiptune.TUNES["arm"]) == sorted(chiptune.TUNES["arm"])
    assert list(chiptune.TUNES["disarm"]) == sorted(chiptune.TUNES["disarm"], reverse=True)


def test_tune_file_is_a_short_wav(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "config_dir", lambda: str(tmp_path / "cfg"))
    with wave.open(chiptune.tune_file("arm"), "rb") as sound:
        assert sound.getnchannels() == 1
        assert 0.2 < sound.getnframes() / sound.getframerate() < 0.5


def test_controller_reports_arming_and_disarming_but_not_pausing():
    states = []
    latch = keymap.LINUX["rightalt"]
    ctl = controller.Controller(FakeSender(), keymap.resolve_chord(["f1"]),
                                keymap.resolve_chord(["f2"]), latch=latch,
                                on_armed=states.append)
    ctl.arm()
    ctl.handle(latch, True)
    ctl.handle(latch, False)
    assert ctl.state == "paused"
    ctl.disarm()
    ctl.arm()
    ctl.connection_lost()
    ctl.connection_lost()
    assert states == [True, False, True, False]
