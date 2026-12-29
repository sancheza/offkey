# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/2.0.0/). Versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- `offkey --install <host>` installs `offkeyd` on a Raspberry Pi OS or Batocera target over SSH, pairs and saves it.
- `offkey --update <name>` updates offkey on a Raspberry Pi OS or Batocera target over SSH.

### Changed

- The pairing instructions give the full command for each target system.

### Fixed

- `offkeyd` on Batocera keeps running after the SSH session that started it ends.
- A device picked from a scan is named after its hostname instead of `device`.
- A target with Python older than 3.11 gets a message naming the version needed instead of a `pip` traceback.

## 0.2.0 - 2026-12-25

### Added

- `?` opens a help screen in the interface.
- The interface opens without waiting for the connection.
- Saved devices: `offkey <name>`, `--list`, `--default`, `--remove`, `--name`, and arrow or number keys in the interface. Each `offkeyd` device has its own key.
- A rising tune on arm and a falling tune on disarm; `[sound] enabled = false` turns them off.
- Chromecast with Google TV as a target, without `offkeyd`: pair with the TV's code, then type and navigate ([ADR 0012](docs/adr/0012-chromecast-target.md)). Adds `--type`, `[target] type`, and Android TV devices in the target scan. New dependency on macOS and Windows: `androidtvremote2`.
- Steam Link (hardware, discontinued) as a daemon target: `scripts/build_steamlink_runtime.py` cross-builds a static Python 3.11 for the device with Zig and packages it with `offkeyd`; setup steps in `docs/usage.md`; decisions and verification status in [ADR 0011](docs/adr/0011-steam-link-target.md) and `docs/requirements.md` (P7).
- `core/fallback_crypto.py`: a pure Python ChaCha20-Poly1305 and HKDF-SHA256 implementation, used automatically only where the compiled `cryptography` package cannot be installed.

### Changed

- On Windows the interface names the keys Alt and Windows instead of Option and Command.
- The documents describe the sender as macOS or Windows.
- CI runs the tests on Linux, macOS and Windows, in random order.
- `docs/usage.md`: Getting started is two parts. Part 1 sets up the target, with a collapsible block per target (Raspberry Pi OS, Batocera, Steam Link) to follow top to bottom. Part 2 sets up the sender, with Windows blocks inside each step.

### Fixed

- `core/uinput_sink.py` wrote a key event and its `SYN_REPORT` in a single `write()` call, which a kernel older than 3.11 (predating upstream commit `cbf0541374e2`) does not reliably deliver: most keystrokes were lost, with several then arriving at once. Every `input_event` is now written in its own `write()` call. Also falls back to the pre-4.5-kernel `uinput_user_dev` write-based device setup when the `UI_DEV_SETUP` ioctl is unavailable.
- A target scan failed when looking up a target's name took longer than 4 seconds. The target is now listed without a name.
- macOS: a modifier-change event with an unexpected keycode raised `KeyError` in the event tap and ended the capture thread, so the sender stopped seeing keys. Such events are now passed through, and any error in the event handler is logged and the key passed through.
- Targets: a system update that replaced Python left `.venv` without its packages, and the service failed with a misleading `No module named 'core'`. `scripts/ensure_env.py` now checks the environment before every start (Batocera service script, systemd unit) and rebuilds it, waiting for the network when needed.
- Windows: pairing wrote a key path that is invalid in TOML; the key file mode check rejected every key file; round-trip times were quantized to 15.6 ms.

### Added

- Launchers `./offkey` and `./offkeyd` (`offkey.cmd`, `offkeyd.cmd` on Windows) run the scripts with the folder's `.venv`, so the environment path never has to be typed; the documentation uses them.
- Target scan: `offkey.py --scan`, the `s` key in the interface and the first-run guide probe the network (this computer's /24 by default; `[scan] network` or `--scan-network` to change it) and offer a pick list; picking a target saves it and pairs when needed.
- Keystroke latency: the target acknowledges each key it writes (only to senders that ask), and the interface shows the last key and p50, p95, p99 over the last 200 keys.
- Attack tests for the encrypted channel (`tests/test_security.py`); threat model and known limitations in `SECURITY.md`.
- Full-screen terminal interface for the sender (`--plain` for log lines), first-run guide that asks for the Pi address and pairs, console log format following dev ADR 0020.
- Pairing with a 6-digit code (`offkeyd.py --pair`, `offkey.py --pair`) replaces copying a key file; `offkeyd` reads the key file per connection and starts without one.
- Windows sender: low-level keyboard hook through `ctypes`, scan-code key map, `%APPDATA%\offkey` default location.
- Latch key (default Right Option, set with `keys.latch`): a tap while armed switches between sending to the Pi and typing on the Mac.
- Batocera service script (`batocera/offkeyd`) and install steps.

### Changed

- `offkeyd` writes the virtual keyboard with the standard library instead of `python-evdev`. The Pi no longer needs a compiler or Python headers.

## 0.1.0 - 2026-12-21

### Added

- `offkey` macOS sender: system-wide key capture, arm/disarm and panic chords, reconnect, round-trip latency summary.
- `offkeyd` Raspberry Pi daemon: virtual keyboard through `/dev/uinput`, one session at a time, key release on disconnect, timeout, replacement or shutdown.
- Encrypted, authenticated link with a pre-shared key (ChaCha20-Poly1305).
- systemd unit, udev rule and module-load file for the Pi.
- Documentation: overview, requirements, architecture, usage and a decision record.
