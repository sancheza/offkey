#!/usr/bin/env python3
"""offkeyd.py

Raspberry Pi daemon: accepts one authenticated offkey sender and injects its
key events into the kernel through /dev/uinput. Held keys are released when
the sender disconnects, goes silent past the timeout, or is replaced.

Usage:
    offkeyd.py --pair --psk-file /etc/offkey/psk
    offkeyd.py --psk-file /etc/offkey/psk
    offkeyd.py --config /etc/offkey/offkeyd.toml
    offkeyd.py --psk-file /etc/offkey/psk --listen 192.168.1.50 --port 7878
"""

import argparse
import logging
import os
import signal
import sys

VERSION = "0.2.0"
DEFAULT_PORT = 7878


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Inject network key events into /dev/uinput.")
    parser.add_argument("-v", "--version", action="version", version=f"offkeyd {VERSION}")
    parser.add_argument("--config", help="TOML config file")
    parser.add_argument("--listen", help="address to bind (default 0.0.0.0)")
    parser.add_argument("--port", type=int, help=f"TCP port (default {DEFAULT_PORT})")
    parser.add_argument("--psk-file", help="file holding the pre-shared key (hex)")
    parser.add_argument("--pair", action="store_true",
                        help="show a 6-digit code and wait for offkey to pair, then exit")
    parser.add_argument("--pair-port", type=int,
                        help="TCP port for pairing (default 7879)")
    parser.add_argument("--timeout", type=float,
                        help="seconds of silence before keys are released (default 3)")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def load_settings(args: argparse.Namespace) -> dict:
    """Merge the config file and flags into one settings dict.

    Raises:
        OSError: If a file cannot be read.
        ValueError: If the config or key file is invalid.
    """
    from core import config  # pylint: disable=import-outside-toplevel

    cfg = config.load(args.config)
    psk_file = args.psk_file or config.get(cfg, "security", "psk_file", None)
    if not psk_file:
        raise ValueError("a pre-shared key file is required (--psk-file or --config)")
    return {
        "listen": args.listen or config.get(cfg, "server", "listen", "0.0.0.0"),
        "port": args.port or config.get(cfg, "server", "port", DEFAULT_PORT),
        "timeout": args.timeout or float(config.get(cfg, "server", "timeout_s", 3.0)),
        "name": config.get(cfg, "server", "device_name", "offkeyd virtual keyboard"),
        "pair_port": args.pair_port or config.get(cfg, "server", "pair_port", 7879),
        "psk_file": psk_file,
    }


def run_pairing(settings: dict) -> int:
    """Show a code and wait for one pairing."""
    from core import pairing  # pylint: disable=import-outside-toplevel

    code = pairing.generate_code()
    print(f"Pairing code: {code}", flush=True)
    print(f"Enter it on the other computer within {int(pairing.DEFAULT_WINDOW_S)} "
          f"seconds (port {settings['pair_port']}).", flush=True)
    try:
        ok = pairing.serve(settings["listen"], settings["pair_port"], code,
                           settings["psk_file"],
                           say=lambda line: print(line, flush=True))
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0 if ok else 1


def open_sink(name: str):
    """Create the virtual keyboard, or print the reason and return None."""
    try:
        from core import uinput_sink  # pylint: disable=import-outside-toplevel
        return uinput_sink.UInputSink(name=name)
    except OSError as error:
        print(f"error: cannot open /dev/uinput: {error}. Load the module "
              "(modprobe uinput) and grant the service account access (see "
              "docs/usage.md).", file=sys.stderr)
    return None


def main(argv=None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    if sys.version_info < (3, 11):
        print("error: offkeyd needs Python 3.11 or later; this is "
              f"{sys.version.split()[0]}", file=sys.stderr)
        return 1
    try:
        from core import daemon, log_format, secure_channel  # pylint: disable=import-outside-toplevel
        settings = load_settings(args)
    except ModuleNotFoundError as error:
        print(f"error: {error}. Install the repo: pip install -r requirements.txt "
              "&& pip install -e . If this worked before, the system Python may have "
              "changed: delete .venv and run the install steps again.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.pair:
        return run_pairing(settings)

    log_format.setup(args.log_level)
    if not os.path.exists(settings["psk_file"]):
        logging.getLogger("offkeyd").warning(
            "not paired yet: run `offkeyd.py --pair --psk-file %s`", settings["psk_file"])
    sink = open_sink(settings["name"])
    if sink is None:
        return 1

    psk_file = settings["psk_file"]
    server = daemon.Daemon(sink, lambda: secure_channel.load_psk_file(psk_file),
                           timeout_s=settings["timeout"])
    try:
        server.listen(settings["listen"], settings["port"])
    except OSError as error:
        print(f"error: cannot listen on {settings['listen']}:{settings['port']}: {error}",
              file=sys.stderr)
        sink.close()
        return 1

    def stop(_signum, _frame):
        logging.getLogger("offkeyd").info("stopping")
        server.stop()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    finally:
        server.stop()
        sink.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
