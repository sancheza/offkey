"""Interactive setup for the sender: pairing, scanning for targets, choosing one.

Used by scripts/offkey.py. Reads `args` (the parsed command line) for the
options `host`, `port`, `config`, `psk_file`, `pair_port`, `scan_network`,
`type` and `name`.

Without --config, targets are kept in the device list (`core/devices.py`); with
it, the one target is kept in that file.
"""

import argparse
import ipaddress
import os
import sys
from typing import List, Optional

from core import chromecast, config, devices, pairing, paths, scan, secure_channel

DEFAULT_PORT = scan.DEFAULT_PORT
KINDS = ("offkeyd", "chromecast")
PAIR_HELP = """
To get a pairing code, log in to {host} (for example over SSH) and run the
command for its system. The command creates the key file; you do not need one first.

  Batocera:
    /userdata/system/offkey/offkeyd --pair --psk-file /userdata/system/offkey-config/psk

  Raspberry Pi OS:
    sudo -u offkey /opt/offkey/offkeyd --pair --psk-file /etc/offkey/psk

It shows a 6-digit code and waits 2 minutes. Other systems: docs/usage.md.
"""


def load_config(args: argparse.Namespace) -> dict:
    """The sender config named by --config, else the default file; empty when the
    file does not exist yet (setup creates it)."""
    path = args.config or paths.default_config_file()
    return config.load(path) if os.path.exists(path) else {}


def _settings(args: argparse.Namespace):
    """(config dict, config file path, key file path, port)."""
    cfg = load_config(args)
    config_file = args.config or paths.default_config_file()
    psk_file = os.path.expanduser(
        args.psk_file or config.get(cfg, "security", "psk_file", None) or paths.default_psk_file())
    port = args.port or config.get(cfg, "target", "port", DEFAULT_PORT)
    return cfg, config_file, psk_file, port


def target_kind(args: argparse.Namespace, cfg: dict, host: str) -> str:
    """What `host` is: --type, else the config's `type` when it is the saved
    target, else chromecast when the device identifies itself as Android TV.

    Raises:
        ValueError: If the type named is unknown.
    """
    kind = getattr(args, "type", None)
    if not kind and config.get(cfg, "target", "host", None) == host:
        kind = config.get(cfg, "target", "type", "offkeyd")
    if not kind:
        kind = "chromecast" if scan.android_tv_model(host) else "offkeyd"
    if kind not in KINDS:
        raise ValueError(f"unknown target type: {kind} (use {' or '.join(KINDS)})")
    return kind


def _pair_chromecast(host: str) -> int:
    print("The TV will show a 6-character code. Turn it on and select the Chromecast's input.")
    try:
        chromecast.pair(host, lambda: input("Enter the code shown on the TV: ").strip())
    except (OSError, ImportError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("Paired.")
    return 0


def _pair_offkeyd(args: argparse.Namespace, host: str, psk_file: str) -> int:
    print(PAIR_HELP.format(host=host))
    code = input("Enter the 6-digit code shown on the target: ").strip()
    try:
        psk = pairing.pair_with(host, args.pair_port, code)
        pairing.write_psk_file(psk_file, psk)
    except (pairing.PairingError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Paired. Key saved to {psk_file}")
    return 0


def pair_chromecast(args: argparse.Namespace, guided: bool = False) -> int:
    """Pair with a Chromecast and save it in the --config file."""
    status = _pair_chromecast(args.host)
    if status:
        return status
    if config.write_sender_config(args.config, args.host, DEFAULT_PORT, "", "chromecast"):
        print(f"Settings saved to {args.config}")
    elif not guided:
        print(f"{args.config} already exists and was not changed; under [target] set "
              f"host = \"{args.host}\" and type = \"chromecast\" if needed.")
    if not guided:
        print("Start the sender with: offkey.py")
    return 0


def _choose_name(args: argparse.Namespace, host: str) -> str:
    """--name, else what the user types; Enter takes a name made from `host`.
    A device already saved at `host` keeps its name.

    Raises:
        ValueError: If the name cannot be used.
    """
    if getattr(args, "name", None):
        return devices.check_name(args.name)
    known = devices.find_host(host)
    if known:
        return known.name
    suggested = devices.name_for(host, devices.load()[1])
    if not sys.stdin.isatty():
        return suggested
    while True:
        typed = input(f"Name for this device (Enter for {suggested}): ").strip() or suggested
        try:
            devices.check_name(typed)
        except ValueError as error:
            print(error)
            continue
        if typed not in devices.load()[1]:
            return typed
        print(f"There is already a device called {typed}.")


def pair_device(args: argparse.Namespace, host: str) -> int:
    """Pair with `host` and add it to the device list under its own name."""
    devices.import_config_target()
    name = _choose_name(args, host)
    old = devices.load()[1].get(name)
    if old and old.host != host and not _yes(f"{name} is {old.host}. Replace it with {host}?"):
        return 0
    cfg = load_config(args)
    kind = target_kind(args, {}, host)
    port = args.port or config.get(cfg, "target", "port", DEFAULT_PORT)
    psk_file = ""
    if kind == "chromecast":
        status = _pair_chromecast(host)
    else:
        psk_file = os.path.expanduser(args.psk_file or (old.psk_file if old else "")
                                      or devices.key_file(name))
        status = _pair_offkeyd(args, host, psk_file)
    if status:
        return status
    devices.save(devices.Device(name, host, kind, port, psk_file))
    print(f"Saved as {name}. Start it with: offkey.py {name}")
    return 0


def pair(args: argparse.Namespace, guided: bool = False) -> int:
    """Pair with offkeyd and save the key and a starter config."""
    if not args.host:
        print("error: --pair needs --host <target address>", file=sys.stderr)
        return 2
    if not args.config:
        return pair_device(args, args.host)
    if target_kind(args, load_config(args), args.host) == "chromecast":
        return pair_chromecast(args, guided)
    psk_file = os.path.expanduser(args.psk_file or paths.default_psk_file())
    status = _pair_offkeyd(args, args.host, psk_file)
    if status:
        return status
    config_file = args.config or paths.default_config_file()
    if config.write_sender_config(config_file, args.host, args.port or DEFAULT_PORT, psk_file):
        print(f"Settings saved to {config_file}")
    elif not guided:
        print(f"{config_file} already exists and was not changed; "
              f"set host = \"{args.host}\" in it if needed.")
    if not guided:
        print("Start the sender with: offkey.py")
    return 0


def scan_range(args: argparse.Namespace) -> ipaddress.IPv4Network:
    """The range to scan: --scan-network, then `[scan] network`, then this
    computer's /24.

    Raises:
        ValueError: If the range is invalid or too large, or no network is found.
    """
    text = args.scan_network or config.get(load_config(args), "scan", "network", "")
    if text:
        return scan.parse_network(text)
    network = scan.detect_network()
    if network is None:
        raise ValueError("no network found; connect to a network or set `[scan] network` "
                         "in offkey.toml (for example 192.168.0.0/24)")
    return network


def run_scan(args: argparse.Namespace) -> List[scan.Found]:
    """Scan and print progress. Returns the targets found."""
    network = scan_range(args)
    port = args.port or config.get(load_config(args), "target", "port", DEFAULT_PORT)
    print(f"Scanning {network} for offkeyd on port {port} and Android TV ...", end="", flush=True)
    steps = {"last": 0}

    def progress(done: int, total: int) -> None:
        if done * 10 // total > steps["last"]:
            steps["last"] = done * 10 // total
            print(".", end="", flush=True)

    found = scan.scan(network, port, progress=progress, skip=scan.local_address())
    print(f" {len(found)} found")
    return found


def pick_from_list(found: List[scan.Found]) -> Optional[str]:
    """Show a numbered list and return the chosen address, or None to cancel.

    `0` lets the user type an address by hand.
    """
    for number, item in enumerate(found, start=1):
        print(f"  {number}. {item.host:<16} {item.name}")
    print("  0. Type an address")
    while True:
        answer = input("Choose a number (Enter to cancel): ").strip()
        if not answer:
            return None
        if answer == "0":
            host = input("Address (name or IP): ").strip()
            return host or None
        if answer.isdigit() and 1 <= int(answer) <= len(found):
            return found[int(answer) - 1].host
        print(f"Enter a number from 0 to {len(found)}.")


def _yes(question: str) -> bool:
    return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")


def adopt_device(args: argparse.Namespace, host: str) -> int:
    """Add `host` to the device list, pairing unless it is saved already."""
    devices.import_config_target()
    known = devices.find_host(host)
    if known:
        print(f"{host} is saved as {known.name}.")
        return 0
    if not _yes(f"Pair with {host} and save it?"):
        return 0
    return pair_device(args, host)


def adopt_target(args: argparse.Namespace, host: str) -> int:
    """Make `host` the saved target, pairing first when this computer's key does
    not work with it. Asks before changing the saved target or replacing the key.

    Returns 0 when done or cancelled, otherwise an exit status.
    """
    if not args.config:
        return adopt_device(args, host)
    cfg, config_file, psk_file, port = _settings(args)
    kind = target_kind(args, cfg, host)
    paired = False
    if kind == "chromecast":
        paired = chromecast.is_paired(host)
    elif os.path.exists(psk_file):
        try:
            paired = scan.key_works(host, port, secure_channel.load_psk_file(psk_file))
        except (OSError, ValueError):
            paired = False
    if paired:
        print(f"This computer is already paired with {host}.")
    else:
        print(f"{host} is not paired with this computer (or uses a different key).")
        if kind == "offkeyd":
            print("Pairing saves a new key here; a device paired earlier stops working.")
        if not _yes("Pair now?"):
            return 0
        args.host = host
        status = pair(args, guided=True)
        if status:
            return status
        cfg = config.load(config_file)  # pairing may have created it
    saved = config.get(cfg, "target", "host", None)
    saved_kind = config.get(cfg, "target", "type", "offkeyd")
    if os.path.exists(config_file):
        if (saved, saved_kind) != (host, kind) and _yes(f"Save {host} as the target in {config_file}?"):
            config.set_target_host(config_file, host, kind if kind != saved_kind else None)
            print("Saved.")
    else:
        config.write_sender_config(config_file, host, port, psk_file, kind)
        print(f"Settings saved to {config_file}")
    return 0


def scan_command(args: argparse.Namespace) -> int:
    """`offkey.py --scan`: list the targets, then offer to pick one."""
    try:
        found = run_scan(args)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if not found:
        print("No offkeyd targets found. Check that the service is running on the target "
              "and that the port is open, or set `[scan] network` in offkey.toml.")
        return 1
    if not sys.stdin.isatty():
        for item in found:
            print(f"{item.host}\t{item.name}")
        return 0
    host = pick_from_list(found)
    return adopt_target(args, host) if host else 0


def first_run(args: argparse.Namespace) -> int:
    """Find and pair with a target when nothing is configured yet.

    Returns 0 when setup is complete or not needed, otherwise an exit status.
    """
    needed = (not args.host and not args.config and sys.stdin.isatty()
              and not os.path.exists(paths.default_config_file())
              and not os.path.exists(devices.devices_file()))
    if not needed:
        return 0
    print("Welcome to offkey. No settings were found, so let's connect to a target.")
    print("On a Pi or Steam Link, install offkeyd (docs/usage.md) and start it. "
          "A Chromecast needs nothing installed.")
    host = None
    if _yes("Scan the network for targets?"):
        try:
            found = run_scan(args)
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            found = []
        if found:
            host = pick_from_list(found)
        else:
            print("No targets found; enter the address by hand.")
    if not host:
        host = input("Target address (name or IP): ").strip()
    if not host:
        print("error: an address is required", file=sys.stderr)
        return 2
    return adopt_target(args, host)
