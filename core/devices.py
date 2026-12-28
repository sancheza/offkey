"""The saved list of targets, each under a unique name.

Stored in `devices.toml` in the sender's configuration folder. offkey writes the
whole file. Each `offkeyd` device has its own key file, so pairing one does not
affect another.
"""

import ipaddress
import json
import os
import re
import socket
import tomllib
from typing import Dict, NamedTuple, Optional, Tuple

from core import config, paths

_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}\Z")


class Device(NamedTuple):
    """One saved target."""

    name: str
    host: str
    kind: str = "offkeyd"
    port: int = 7878
    psk_file: str = ""  # offkeyd only


def devices_file() -> str:
    """Path of the device list."""
    return os.path.join(paths.config_dir(), "devices.toml")


def key_file(name: str) -> str:
    """Path of the key file made for the device `name`."""
    return os.path.join(paths.config_dir(), "keys", f"{name}.psk")


def check_name(name: str) -> str:
    """`name` when it can be used for a device.

    Raises:
        ValueError: If it cannot.
    """
    if not _NAME.match(name):
        raise ValueError(f"not a device name: {name!r} (use up to 32 lowercase letters, "
                         "digits, - or _, starting with a letter or digit)")
    return name


def name_for(host: str, taken) -> str:
    """A free device name made from `host`: its short hostname, looked up first
    when `host` is an IP address. "device" when there is no name."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        full = host
    else:
        try:
            full = socket.gethostbyaddr(host)[0]
        except OSError:
            full = ""
    short = full.lower().split(".")[0]
    base = re.sub(r"[^a-z0-9_-]", "-", short).strip("-_")[:28] or "device"
    name, number = base, 2
    while name in taken:
        name, number = f"{base}-{number}", number + 1
    return name


def load() -> Tuple[str, Dict[str, Device]]:
    """(name of the default device, devices by name, in the order added).

    Raises:
        ValueError: If the file is not a valid device list.
    """
    path = devices_file()
    if not os.path.exists(path):
        return "", {}
    with open(path, "rb") as handle:
        data = tomllib.load(handle)
    found = {}
    for name, entry in data.get("devices", {}).items():
        check_name(name)
        if "host" not in entry:
            raise ValueError(f"{path}: device {name} has no host")
        found[name] = Device(name, entry["host"], entry.get("type", "offkeyd"),
                             entry.get("port", 7878), entry.get("psk_file", ""))
    return data.get("default", ""), found


def _write(default: str, found: Dict[str, Device]) -> None:
    lines = [f"default = {json.dumps(default)}"]
    for device in found.values():
        lines += ["", f"[devices.{device.name}]", f"host = {json.dumps(device.host)}",
                  f"type = {json.dumps(device.kind)}"]
        if device.kind == "offkeyd":
            lines += [f"port = {int(device.port)}",
                      f"psk_file = {json.dumps(device.psk_file, ensure_ascii=False)}"]
    path = devices_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(path + ".new", path)


def save(device: Device) -> None:
    """Add `device`, or replace the one with its name. The first is the default."""
    check_name(device.name)
    default, found = load()
    found[device.name] = device
    _write(default if default in found else device.name, found)


def set_default(name: str) -> None:
    """Make `name` the device used when none is named.

    Raises:
        ValueError: If there is no such device.
    """
    _, found = load()
    get(name)
    _write(name, found)


def get(name: str) -> Device:
    """The device called `name`.

    Raises:
        ValueError: If there is no such device.
    """
    _, found = load()
    if name not in found:
        known = ", ".join(found) or "none saved"
        raise ValueError(f"no device called {name} (devices: {known})")
    return found[name]


def _addresses(host: str) -> set:
    """IPv4 addresses of a name or address; empty when it does not resolve."""
    try:
        return {info[4][0] for info in socket.getaddrinfo(host, None, socket.AF_INET)}
    except OSError:
        return set()


def find_host(host: str) -> Optional[Device]:
    """The saved device at `host`, or None.

    A scan reports addresses while devices are often saved by name, so hosts
    that resolve to the same address are the same device.
    """
    found = load()[1].values()
    exact = next((d for d in found if d.host == host), None)
    if exact:
        return exact
    wanted = _addresses(host)
    return next((d for d in found if wanted & _addresses(d.host)), None) if wanted else None


def remove(name: str) -> None:
    """Forget `name`, deleting the key file made for it.

    Raises:
        ValueError: If there is no such device.
    """
    device = get(name)
    default, found = load()
    del found[name]
    _write(default if default in found else next(iter(found), ""), found)
    if device.psk_file == key_file(name) and os.path.exists(device.psk_file):
        os.remove(device.psk_file)


def import_config_target() -> None:
    """Start the list with the target in the default `offkey.toml`, keeping its
    key file. Does nothing when the list exists or the config names no target."""
    config_file = paths.default_config_file()
    if os.path.exists(devices_file()) or not os.path.exists(config_file):
        return
    cfg = config.load(config_file)
    host = config.get(cfg, "target", "host", None)
    if not host:
        return
    kind = config.get(cfg, "target", "type", "offkeyd")
    psk_file = ""
    if kind == "offkeyd":
        psk_file = os.path.expanduser(
            config.get(cfg, "security", "psk_file", None) or paths.default_psk_file())
    save(Device(name_for(host, ()), host, kind,
                config.get(cfg, "target", "port", 7878), psk_file))
