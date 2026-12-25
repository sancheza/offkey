"""Shared setup: no test reads or writes the developer's own offkey files."""

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
    """Point every default config and key location at an empty folder."""
    home = tmp_path_factory.mktemp("home")
    for name in ("HOME", "USERPROFILE", "APPDATA"):
        monkeypatch.setenv(name, str(home))
    return home


@pytest.fixture(autouse=True)
def silent(monkeypatch):
    """No test plays a sound."""
    monkeypatch.setattr("core.chiptune.play", lambda name: None)
