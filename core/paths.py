"""Default file locations for the sender."""

import os
import sys


def config_dir() -> str:
    """Directory for the sender's configuration and key file."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "offkey")
    return os.path.join(os.path.expanduser("~"), ".config", "offkey")


def default_psk_file() -> str:
    """Default pre-shared key path."""
    return os.path.join(config_dir(), "psk")


def default_config_file() -> str:
    """Default sender configuration path."""
    return os.path.join(config_dir(), "offkey.toml")
