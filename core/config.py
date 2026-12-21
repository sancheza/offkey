"""TOML configuration loading for offkey and offkeyd."""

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
