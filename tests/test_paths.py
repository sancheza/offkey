"""Default sender file locations per operating system."""

import os

from core import paths


def test_windows_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.default_psk_file() == os.path.join(str(tmp_path), "offkey", "psk")
    assert paths.default_config_file() == os.path.join(str(tmp_path), "offkey",
                                                       "offkey.toml")


def test_other_systems_use_dot_config(monkeypatch, isolated_home):
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    assert paths.config_dir() == os.path.join(str(isolated_home), ".config",
                                              "offkey")
