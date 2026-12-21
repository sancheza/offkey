#!/usr/bin/env python3
"""offkey.py

Sender for macOS and Windows: captures the keyboard system-wide and forwards it to offkeyd on
a Raspberry Pi. Toggle forwarding with the toggle chord (default
ctrl+alt+meta+k, i.e. Control+Option+Command+K); the panic chord (default
ctrl+alt+meta+esc) disarms and releases every key on the Pi.

Usage:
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
    parser = argparse.ArgumentParser(description="Forward the Mac keyboard to an offkeyd Pi.")
    parser.add_argument("-v", "--version", action="version", version=f"offkey {VERSION}")
    parser.add_argument("--config", help="TOML config file")
    parser.add_argument("--host", help="offkeyd host name or address")
    parser.add_argument("--port", type=int, help=f"offkeyd port (default {DEFAULT_PORT})")
    parser.add_argument("--psk-file", help="file holding the pre-shared key (hex)")
    parser.add_argument("--pair", action="store_true",
                        help="pair with offkeyd using the 6-digit code it shows, then exit")
    parser.add_argument("--pair-port", type=int, default=7879,
                        help="offkeyd pairing port (default 7879)")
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
        raise ValueError("no Pi address: pair first with `offkey.py --pair --host <address>`, "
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


def pair(args: argparse.Namespace, guided: bool = False) -> int:
    """Pair with offkeyd and save the key and a starter config."""
    from core import config, pairing, paths  # pylint: disable=import-outside-toplevel

    if not args.host:
        print("error: --pair needs --host <Pi address>", file=sys.stderr)
        return 2
    psk_file = os.path.expanduser(args.psk_file or paths.default_psk_file())
    print("On the Pi, run: offkeyd.py --pair --psk-file <key file>   (it shows a 6-digit code)")
    code = input("Enter the 6-digit code shown on the Pi: ").strip()
    try:
        psk = pairing.pair_with(args.host, args.pair_port, code)
        pairing.write_psk_file(psk_file, psk)
    except (pairing.PairingError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Paired. Key saved to {psk_file}")
    config_file = args.config or paths.default_config_file()
    if config.write_sender_config(config_file, args.host, args.port or DEFAULT_PORT,
                                  psk_file):
        print(f"Settings saved to {config_file}")
    else:
        print(f"{config_file} already exists and was not changed; "
              f"set host = \"{args.host}\" in it if needed.")
    if not guided:
        print("Start the sender with: offkey.py")
    return 0


def first_run(args: argparse.Namespace) -> int:
    """Ask for the Pi address and pair, when nothing is configured yet.

    Returns 0 when setup is complete or not needed, otherwise an exit status.
    """
    from core import paths  # pylint: disable=import-outside-toplevel

    needed = (not args.host and not args.config and sys.stdin.isatty()
              and not os.path.exists(paths.default_config_file()))
    if not needed:
        return 0
    print("Welcome to offkey. No settings were found, so let's pair with your Pi.")
    print("1. On the Pi, install offkeyd (docs/usage.md) and run: "
          "offkeyd.py --pair --psk-file <key file>")
    args.host = input("2. Pi address (name or IP): ").strip()
    if not args.host:
        print("error: an address is required", file=sys.stderr)
        return 2
    return pair(args, guided=True)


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


def main(argv=None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    try:
        from core import capture, client, controller  # pylint: disable=import-outside-toplevel
        if args.init_key:
            return init_key(args.init_key, args.dry_run)
        if args.pair:
            return pair(args)
        status = first_run(args)
        if status:
            return status
        settings = load_settings(args)
    except ModuleNotFoundError as error:
        print(f"error: {error}. Install the repo: pip install -r requirements.txt "
              "&& pip install -e . If this worked before, the system Python may have "
              "changed: delete .venv and run the install steps again.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    from core import log_format, tui  # pylint: disable=import-outside-toplevel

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
        return 1

    quit_event = threading.Event()

    def stop(_signum, _frame):
        quit_event.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    link.start()
    if link.wait_connected(5):
        log.info("ready: press the toggle chord to arm")
    else:
        log.warning("not connected yet; retrying in the background")
    if args.stats_interval > 0 and not use_tui:
        schedule_stats(link, args.stats_interval, log)

    try:
        if use_tui:
            snapshot = make_snapshot(settings, link, ctl)
            tui.run(lambda: snapshot(buffer.recent(200)), quit_event.is_set)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
