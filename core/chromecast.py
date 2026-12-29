"""Chromecast with Google TV (Android TV) as a target.

Speaks the Android TV remote protocol through `androidtvremote2`; nothing is
installed on the device. `ChromecastLink` has the same methods as
`client.Client`, so the controller drives either one.

Printable characters are sent as text (the device ignores letter and space key
presses); navigation and editing keys are sent as key presses. Characters
follow the US keyboard layout. `androidtvremote2` is imported when first used,
so targets and tests do not need it installed.
"""

import asyncio
import importlib
import logging
import os
import threading
from typing import Callable, Optional

from core import keymap, paths
from core.latency import LatencyStats

LOG = logging.getLogger("offkey")
CLIENT_NAME = "offkey"
PORT = 6466  # remote control
CONNECT_TIMEOUT_S = 10.0


def _plain_and_shifted() -> dict:
    """Linux code to (character, character with Shift), US layout."""
    rows = [
        ("1", "1", "!"), ("2", "2", "@"), ("3", "3", "#"), ("4", "4", "$"),
        ("5", "5", "%"), ("6", "6", "^"), ("7", "7", "&"), ("8", "8", "*"),
        ("9", "9", "("), ("0", "0", ")"), ("minus", "-", "_"),
        ("equal", "=", "+"), ("leftbrace", "[", "{"), ("rightbrace", "]", "}"),
        ("semicolon", ";", ":"), ("apostrophe", "'", '"'), ("grave", "`", "~"),
        ("backslash", "\\", "|"), ("comma", ",", "<"), ("dot", ".", ">"),
        ("slash", "/", "?"), ("space", " ", " "), ("kpdot", ".", "."),
        ("kpslash", "/", "/"), ("kpasterisk", "*", "*"), ("kpminus", "-", "-"),
        ("kpplus", "+", "+"), ("kpequal", "=", "="),
    ]
    rows += [(c, c, c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"]
    rows += [(f"kp{d}", d, d) for d in "0123456789"]
    return {keymap.LINUX[name]: (plain, shifted) for name, plain, shifted in rows}


CHARACTERS = _plain_and_shifted()

ANDROID_KEYS = {keymap.LINUX[name]: android for name, android in (
    ("enter", "ENTER"), ("kpenter", "ENTER"), ("esc", "BACK"), ("tab", "TAB"),
    ("backspace", "DEL"), ("delete", "FORWARD_DEL"), ("up", "DPAD_UP"),
    ("down", "DPAD_DOWN"), ("left", "DPAD_LEFT"), ("right", "DPAD_RIGHT"),
    ("home", "HOME"), ("pageup", "PAGE_UP"), ("pagedown", "PAGE_DOWN"),
    ("menu", "MENU"),
)}

_SHIFT = frozenset(keymap.MODIFIER_GROUPS["shift"])
_COMMAND_MODIFIERS = frozenset(
    keymap.MODIFIER_GROUPS["ctrl"] + keymap.MODIFIER_GROUPS["alt"]
    + keymap.MODIFIER_GROUPS["meta"])


def cert_files() -> tuple:
    """(certificate, private key) that identify this computer to a Chromecast."""
    base = paths.config_dir()
    return (os.path.join(base, "chromecast-cert.pem"),
            os.path.join(base, "chromecast-key.pem"))


def _library():
    """The `androidtvremote2` module, with its own logging limited to warnings:
    its debug output includes the text being typed."""
    module = importlib.import_module("androidtvremote2")
    logging.getLogger("androidtvremote2").setLevel(logging.WARNING)
    return module


def _remote(library, host: str):
    certfile, keyfile = cert_files()
    return library.AndroidTVRemote(CLIENT_NAME, certfile, keyfile, host)


def pair(host: str, ask_code: Callable[[], str]) -> None:
    """Pair with the Chromecast at `host`.

    Args:
        host: Name or address.
        ask_code: Returns the code the TV shows.

    Raises:
        OSError: If the device cannot be reached or refuses the code.
    """
    library = _library()
    os.makedirs(paths.config_dir(), exist_ok=True)

    async def run() -> None:
        remote = _remote(library, host)
        old_umask = os.umask(0o077)  # the private key is for this user only
        try:
            await remote.async_generate_cert_if_missing()
        finally:
            os.umask(old_umask)
        try:
            await remote.async_start_pairing()
            code = await asyncio.get_running_loop().run_in_executor(None, ask_code)
            await remote.async_finish_pairing(code)
        finally:
            remote.disconnect()

    try:
        asyncio.run(run())
    except library.InvalidAuth as error:
        raise OSError(f"the Chromecast refused the code ({error})") from error
    except (library.CannotConnect, library.ConnectionClosed) as error:
        raise OSError(f"cannot pair with {host} ({error})") from error


def is_paired(host: str) -> bool:
    """True when this computer's certificate is accepted by `host`."""
    if not all(os.path.exists(path) for path in cert_files()):
        return False
    library = _library()

    async def run() -> None:
        remote = _remote(library, host)
        try:
            await asyncio.wait_for(remote.async_connect(), CONNECT_TIMEOUT_S)
        finally:
            remote.disconnect()

    try:
        asyncio.run(run())
    except (library.InvalidAuth, library.CannotConnect, library.ConnectionClosed,
            asyncio.TimeoutError, OSError):
        return False
    return True


class ChromecastLink:
    """Keeps a remote-control session with a Chromecast and reconnects on loss."""

    def __init__(self, host: str, on_lost: Optional[Callable[[], None]] = None) -> None:
        self._host = host
        self._on_lost = on_lost or (lambda: None)
        # The protocol has no acknowledgements, so these stay empty.
        self.stats = LatencyStats()
        self.key_stats = LatencyStats()
        self._library = None
        self._remote = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop: Optional[asyncio.Event] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._connected = threading.Event()
        self._modifiers: set = set()
        self._held: dict = {}  # Linux code to the Android key held down

    def start(self) -> None:
        """Start the connection thread."""
        self._library = _library()
        self._thread = threading.Thread(target=lambda: asyncio.run(self._run()),
                                        daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self) -> None:
        """Release held keys and disconnect."""
        self.release_all()
        self._call(lambda: self._stop.set())
        if self._thread is not None:
            self._thread.join(timeout=3)

    def is_connected(self) -> bool:
        """True while the session is up."""
        return self._connected.is_set()

    def wait_connected(self, timeout: float) -> bool:
        """Block until connected or the timeout elapses."""
        return self._connected.wait(timeout)

    def key(self, code: int, down: bool) -> None:
        """Queue a key transition (dropped when disconnected)."""
        self._call(self._apply, code, down)

    def release_all(self) -> None:
        """Release every held key."""
        self._call(self._release)

    def _call(self, function, *args) -> None:
        """Run `function` on the connection thread, in call order."""
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(function, *args)

    async def _run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        self._ready.set()
        self._remote = _remote(self._library, self._host)
        self._remote.add_is_available_updated_callback(self._availability)
        connect = asyncio.ensure_future(self._connect())
        await self._stop.wait()
        connect.cancel()
        self._connected.clear()
        self._remote.disconnect()

    async def _connect(self) -> None:
        """Connect, retrying; the library reconnects after later losses."""
        library = self._library
        delay = 0.5
        while True:
            try:
                await asyncio.wait_for(self._remote.async_connect(), CONNECT_TIMEOUT_S)
                break
            except library.InvalidAuth:
                self._not_paired()
                return
            except (library.CannotConnect, library.ConnectionClosed,
                    asyncio.TimeoutError, OSError) as error:
                LOG.warning("connect to %s failed: %s", self._host, error)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 5.0)
        self._availability(True)
        self._remote.keep_reconnecting(self._not_paired)

    def _not_paired(self) -> None:
        LOG.error("%s does not accept this computer; pair again: ./offkey --pair --host %s",
                  self._host, self._host)

    def _availability(self, available: bool) -> None:
        if available and not self._connected.is_set():
            self._connected.set()
            LOG.info("connected to %s", self._host)
        elif not available and self._connected.is_set():
            self._connected.clear()
            self._modifiers.clear()
            self._held.clear()
            LOG.warning("disconnected from %s", self._host)
            self._on_lost()

    def _apply(self, code: int, down: bool) -> None:
        if code in _SHIFT or code in _COMMAND_MODIFIERS:
            (self._modifiers.add if down else self._modifiers.discard)(code)
        elif code in ANDROID_KEYS:
            if down:
                self._held[code] = ANDROID_KEYS[code]
                self._send_key(ANDROID_KEYS[code], "START_LONG")
            elif code in self._held:
                self._send_key(self._held.pop(code), "END_LONG")
        elif down and code in CHARACTERS and not self._modifiers & _COMMAND_MODIFIERS:
            self._send_text(CHARACTERS[code][bool(self._modifiers & _SHIFT)])

    def _release(self) -> None:
        for code in list(self._held):
            self._send_key(self._held.pop(code), "END_LONG")
        self._modifiers.clear()

    def _send_key(self, name: str, direction: str) -> None:
        if self._connected.is_set():
            try:
                self._remote.send_key_command(name, direction)
            except self._library.ConnectionClosed:
                LOG.warning("a key was not sent: connection closed")

    def _send_text(self, text: str) -> None:
        if self._connected.is_set():
            try:
                self._remote.send_text(text)
            except self._library.ConnectionClosed:
                LOG.warning("a character was not sent: connection closed")
