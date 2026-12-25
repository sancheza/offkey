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


def write_sender_config(path: str, host: str, port: int, psk_file: str,
                        kind: str = "offkeyd") -> bool:
    """Create a sender config file if none exists. Returns True if written."""
    import os  # pylint: disable=import-outside-toplevel

    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if kind == "chromecast":  # no port or key file: it pairs with a certificate
        target = f"[target]\nhost = {_quote(host)}\ntype = {_quote(kind)}\n\n"
    else:
        target = (f"[target]\nhost = {_quote(host)}\nport = {port}\n\n"
                  f"[security]\npsk_file = {_quote(psk_file)}\n\n")
    text = target + '[keys]\nlatch = "rightalt"\n'
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return True


def set_target_host(path: str, host: str, kind: Optional[str] = None) -> None:
    """Set `[target] host`, and `type` when `kind` is given, in an existing sender
    config, keeping everything else.

    Raises:
        OSError: If the file cannot be read or written.
    """
    values = {"host": host} if kind is None else {"host": host, "type": kind}
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    in_target = False
    target_at = -1
    missing = dict(values)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            in_target = stripped == "[target]"
            if in_target:
                target_at = index
        elif in_target and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in values:
                lines[index] = f"{key} = {_quote(values[key])}"
                missing.pop(key, None)
    added = [f"{key} = {_quote(value)}" for key, value in missing.items()]
    if added:
        if target_at >= 0:
            lines[target_at + 1:target_at + 1] = added
        else:
            lines += ["", "[target]", *added, ""]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
