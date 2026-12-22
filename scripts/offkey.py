#!/usr/bin/env python3
"""offkey.py

Sender for macOS and Windows: captures the keyboard system-wide and forwards it to offkeyd on
a Raspberry Pi. Toggle forwarding with the toggle chord (default
ctrl+alt+meta+k, i.e. Control+Option+Command+K); the panic chord (default
ctrl+alt+meta+esc) disarms and releases every key on the Pi.

Usage:
    offkey.py --scan
    offkey.py --pair --host pi.local
    offkey.py
    offkey.py --init-key ~/.config/offkey/psk
    offkey.py --init-key ~/.config/offkey/psk --dry-run
    offkey.py --host pi.local --psk-file ~/.config/offkey/psk
    offkey.py --config ~/.config/offkey/offkey.toml
"""

import argparse
import logging
import os
import signal
import subprocess
import sys
import threading
import time

VERSION = "0.1.0"
DEFAULT_PORT = 7878
DEFAULT_TOGGLE = ["ctrl", "alt", "meta", "k"]
DEFAULT_PANIC = ["ctrl", "alt", "meta", "esc"]
DEFAULT_LATCH = "rightalt"


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Forward a Mac or Windows keyboard to an offkeyd Pi.")
    parser.add_argument("-v", "--version", action="version", version=f"offkey {VERSION}")
    parser.add_argument("--config", help="TOML config file")
    parser.add_argument("--host", help="offkeyd host name or address")
    parser.add_argument("--port", type=int, help=f"offkeyd port (default {DEFAULT_PORT})")
    parser.add_argument("--psk-file", help="file holding the pre-shared key (hex)")
    parser.add_argument("--pair", action="store_true",
                        help="pair with offkeyd using the 6-digit code it shows, then exit")
    parser.add_argument("--pair-port", type=int, default=7879,
                        help="offkeyd pairing port (default 7879)")
    parser.add_argument("--scan", action="store_true",
                        help="scan the network for offkeyd targets, pick one, then exit")
    parser.add_argument("--scan-network", metavar="CIDR",
                        help="range to scan, for example 192.168.0.0/24 "
                             "(default: [scan] network in the config, else this computer's /24)")
    parser.add_argument("--init-key", metavar="PATH",
                        help="write a new random pre-shared key to PATH and exit")
    parser.add_argument("--dry-run", action="store_true",
                        help="with --init-key: report what would be written")
    parser.add_argument("--plain", action="store_true",
                        help="print log lines instead of the full-screen interface "
                             "(used automatically when output is not a terminal)")
    parser.add_argument("--stats-interval", type=float, default=60.0,
                        help="seconds between latency summaries; 0 disables (default 60)")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def _inside_git_and_not_ignored(path: str) -> bool:
    """True when `path` is in a git work tree and no ignore rule matches it."""
    directory = os.path.dirname(path) or "."
    try:
        inside = subprocess.run(
            ["git", "-C", directory, "rev-parse", "--is-inside-work-tree"],
            capture_output=True, check=False)
        if inside.returncode != 0:
            return False
        ignored = subprocess.run(
            ["git", "-C", directory, "check-ignore", "-q", path],
            capture_output=True, check=False)
    except OSError:
        return False
    return ignored.returncode == 1


def init_key(path: str, dry_run: bool) -> int:
    """Write a new pre-shared key file with mode 600."""
    from core import secure_channel  # pylint: disable=import-outside-toplevel

    path = os.path.abspath(os.path.expanduser(path))
    if os.path.exists(path):
        print(f"error: {path} already exists; not overwriting", file=sys.stderr)
        return 1
    if _inside_git_and_not_ignored(path):
        print(f"warning: {path} is inside a git work tree and not ignored; "
              "add the pattern '*.psk' or '*.key' to .gitignore and name the file to match.")
    if dry_run:
        print(f"dry run: would write a new 32-byte key to {path} (mode 600)")
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(secure_channel.generate_psk() + "\n")
    print(f"wrote {path}. Copy the same file to the Pi (mode 600).")
    return 0


def _resolve_latch(name: str):
    """Linux code of the latch key; None when the setting is "none"."""
    from core import keymap  # pylint: disable=import-outside-toplevel

    if name.lower() in ("none", ""):
        return None
    return keymap.resolve_key(name)


def load_settings(args: argparse.Namespace) -> dict:
    """Merge the config file and flags into one settings dict.

    Raises:
        OSError: If a file cannot be read.
        ValueError: If the config, chord names or key file are invalid.
    """
    from core import config, keymap, paths, secure_channel  # pylint: disable=import-outside-toplevel

    config_file = args.config
    if config_file is None and os.path.exists(paths.default_config_file()):
        config_file = paths.default_config_file()
    cfg = config.load(config_file)
    host = args.host or config.get(cfg, "target", "host", None)
    psk_file = (args.psk_file or config.get(cfg, "security", "psk_file", None)
                or paths.default_psk_file())
    if not host:
        raise ValueError("no target address: run `offkey.py --scan` or `offkey.py --pair --host <address>`, "
                         "or pass --host")
    return {
        "host": host,
        "port": args.port or config.get(cfg, "target", "port", DEFAULT_PORT),
        "toggle": keymap.resolve_chord(config.get(cfg, "keys", "toggle", DEFAULT_TOGGLE)),
        "toggle_names": list(config.get(cfg, "keys", "toggle", DEFAULT_TOGGLE)),
        "panic": keymap.resolve_chord(config.get(cfg, "keys", "panic", DEFAULT_PANIC)),
        "panic_names": list(config.get(cfg, "keys", "panic", DEFAULT_PANIC)),
        "latch": _resolve_latch(config.get(cfg, "keys", "latch", DEFAULT_LATCH)),
        "latch_name": str(config.get(cfg, "keys", "latch", DEFAULT_LATCH)),
        "heartbeat": float(config.get(cfg, "timing", "heartbeat_s", 1.0)),
        "psk": secure_channel.load_psk_file(os.path.expanduser(psk_file)),
    }


def make_snapshot(settings: dict, link, ctl):
    """Return a function that reads the current screen state."""
    from core import tui  # pylint: disable=import-outside-toplevel

    def snapshot(logs):
        return tui.Snapshot(
            version=VERSION, host=settings["host"], port=settings["port"],
            connected=link.is_connected(), state=ctl.state,
            latch_name=tui.key_text(settings["latch_name"]),
            toggle_text=tui.chord_text(settings["toggle_names"]),
            panic_text=tui.chord_text(settings["panic_names"]),
            stats=link.stats.summary(),
            key_stats=link.key_stats.summary(),
            key_last_ms=link.key_stats.last_us / 1000.0, logs=logs)

    return snapshot


def schedule_stats(link, interval: float, log: logging.Logger) -> None:
    """Log the latency summary every `interval` seconds."""
    def report():
        summary = link.stats.summary()
        if summary:
            log.info("rtt ms: %s", summary)
        keys = link.key_stats.summary()
        if keys:
            log.info("keystroke rtt ms: %s", keys)
        schedule_stats(link, interval, log)

    timer = threading.Timer(interval, report)
    timer.daemon = True
    timer.start()


def run_sender(args: argparse.Namespace, settings: dict):
    """Connect and run until the user quits or picks another target.

    Returns:
        (exit status, address of a target picked in the interface or None).
    """
    from core import capture, client, controller, log_format, scan, sender_setup, tui  # pylint: disable=import-outside-toplevel

    use_tui = not args.plain and sys.stdout.isatty() and sys.stdin.isatty()
    buffer = tui.LogBuffer()
    if use_tui:
        logging.basicConfig(level=args.log_level, handlers=[buffer], force=True)
        logging.captureWarnings(True)
    else:
        log_format.setup(args.log_level)
    log = logging.getLogger("offkey")

    ctl_holder = {}
    link = client.Client(settings["host"], settings["port"], settings["psk"],
                         heartbeat_s=settings["heartbeat"],
                         on_lost=lambda: ctl_holder["ctl"].connection_lost())
    ctl = controller.Controller(link, settings["toggle"], settings["panic"],
                                latch=settings["latch"])
    ctl_holder["ctl"] = ctl
    try:
        keys = capture.create(ctl.handle, ctl.is_forwarding)
        keys.start()
    except capture.CaptureError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1, None

    quit_event = threading.Event()

    def stop(_signum, _frame):
        quit_event.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    def scan_targets(progress):
        network = sender_setup.scan_range(args)
        found = scan.scan(network, settings["port"], progress=progress,
                          skip=scan.local_address())
        return str(network), found

    link.start()
    if link.wait_connected(5):
        log.info("ready: press the toggle chord to arm")
    else:
        log.warning("not connected yet; retrying in the background")
    if args.stats_interval > 0 and not use_tui:
        schedule_stats(link, args.stats_interval, log)

    picked = None
    try:
        if use_tui:
            snapshot = make_snapshot(settings, link, ctl)
            picked = tui.run(lambda: snapshot(buffer.recent(200)), quit_event.is_set,
                             scan_targets)
        else:
            while not quit_event.is_set():
                time.sleep(0.2)
    finally:
        keys.stop()
        ctl.disarm("exiting")
        link.stop()
        summary = link.stats.summary()
        if summary:
            log.info("rtt ms: %s", summary)
    return 0, picked


def main(argv=None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    try:
        from core import sender_setup  # pylint: disable=import-outside-toplevel
        if args.init_key:
            return init_key(args.init_key, args.dry_run)
        if args.pair:
            return sender_setup.pair(args)
        if args.scan:
            return sender_setup.scan_command(args)
        status = sender_setup.first_run(args)
        if status:
            return status
        while True:
            settings = load_settings(args)
            status, picked = run_sender(args, settings)
            if picked is None:
                return status
            # A target was picked in the interface: save it (pairing if needed),
            # then reconnect to it.
            status = sender_setup.adopt_target(args, picked)
            if status:
                return status
            args.host = picked
    except ModuleNotFoundError as error:
        print(f"error: {error}. Install the repo: pip install -r requirements.txt "
              "&& pip install -e . If this worked before, the system Python may have "
              "changed: delete .venv and run the install steps again.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
