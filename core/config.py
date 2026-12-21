"""TOML configuration loading for offkey and offkeyd."""

import json
import tomllib
from typing import Any, Dict, Optional


def load(path: Optional[str]) -> Dict[str, Any]:
    """Load a TOML file; an empty dict when `path` is None.

    Raises:
        OSError: If the file cannot be read.
        tomllib.TOMLDecodeError: If the file is not valid TOML.
    """
    if path is None:
        return {}
    with open(path, "rb") as handle:
        return tomllib.load(handle)


def get(config: Dict[str, Any], section: str, key: str, default: Any) -> Any:
    """Read `[section] key` from a loaded config with a default."""
    return config.get(section, {}).get(key, default)


def _quote(value: str) -> str:
    """A TOML basic string; backslashes in Windows paths are escaped."""
    return json.dumps(value, ensure_ascii=False)


def write_sender_config(path: str, host: str, port: int, psk_file: str) -> bool:
    """Create a sender config file if none exists. Returns True if written."""
    import os  # pylint: disable=import-outside-toplevel

    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = (f"[target]\nhost = {_quote(host)}\nport = {port}\n\n"
            f"[security]\npsk_file = {_quote(psk_file)}\n\n"
            '[keys]\nlatch = "rightalt"\n')
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return True
