"""The capture factory picks the implementation for the operating system."""

import sys
import types

import pytest

import core
from core import capture


@pytest.mark.parametrize("platform,module", [("darwin", "mac_capture"),
                                             ("win32", "win_capture")])
def test_create_picks_the_platform_capture(monkeypatch, platform, module):
    made = []
    fake = types.SimpleNamespace(Capture=lambda *args: made.append(args) or module)
    monkeypatch.setitem(sys.modules, f"core.{module}", fake)
    monkeypatch.setattr(core, module, fake, raising=False)
    monkeypatch.setattr(capture.sys, "platform", platform)
    assert capture.create(print, bool) == module
    assert made == [(print, bool)]


def test_create_refuses_other_systems(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    with pytest.raises(capture.CaptureError, match="not supported on linux"):
        capture.create(print, bool)
