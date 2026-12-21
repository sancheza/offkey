# OffKey

Ever wish you could interact with your Raspberry Pi without having to plug in a keyboard? Whether you're running Batocera, RetroPie, Kodi, or another Raspberry Pi-based appliance, sometimes you just need to send a few keystrokes to get things done.

Imagine being able to use your Mac as a remote keyboard, sending keystrokes directly to your Raspberry Pi whenever you need them.

Well, now you can!

No need to hunt for a spare keyboard, connect additional peripherals, or get up from your desk. Just use your Mac to interact with your Raspberry Pi.

**Introducing OffKey**

Forward a Mac keyboard to a headless Raspberry Pi over Wi-Fi. The Pi receives each key through `/dev/uinput` as a physical USB keyboard: consoles, login prompts and evdev programs work with no desktop.

| Part | Runs on | Entry point |
|---|---|---|
| `offkey` | macOS (Apple Silicon) or Windows | `scripts/offkey.py` |
| `offkeyd` | Raspberry Pi | `scripts/offkeyd.py` |

## 1. Features

- Press, release and held-modifier chords, with kernel auto-repeat on the Pi.
- Pair once with a 6-digit code; the link is encrypted and authenticated (ChaCha20-Poly1305).
- Every held key is released within 3 seconds when the sender crashes, disconnects or goes silent.
- Toggle chord (Control+Option+Command+K) arms and disarms forwarding; a panic chord releases everything.
- Full-screen terminal interface: connection, state, latency and log.
- A tap of Right Option (configurable) switches between sending to the Pi and typing on the Mac while armed.
- Round-trip latency percentiles from the sender.

## 2. Quick start

```
git clone https://github.com/sancheza/offkey.git && cd offkey
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
.venv/bin/python scripts/offkey.py --pair --host <pi host>
.venv/bin/python scripts/offkey.py
```

Pi install and service setup, macOS permissions, configuration and first run: [docs/usage.md](docs/usage.md).

## 3. Documentation

| Document | Content |
|---|---|
| [docs/overview.md](docs/overview.md) | Purpose, scenarios, comparison with other tools, operating limits |
| [docs/requirements.md](docs/requirements.md) | Technical requirements and verification status |
| [docs/architecture.md](docs/architecture.md) | Components, wire protocol, key release rules, key mapping |
| [docs/usage.md](docs/usage.md) | Getting started, daily use, configuration, troubleshooting |
| [docs/adr/](docs/adr/README.md) | Design decisions |

## 4. Files written outside the repo

| File | Written by | Purpose |
|---|---|---|
| Pre-shared key file (default `~/.config/offkey/psk`, `%APPDATA%\offkey\psk` on Windows) | `offkey.py --pair`, `offkey.py --init-key` | Shared secret, mode 600. Name it to match `*.psk` or `*.key`; the repo's `.gitignore` ignores both patterns. `--init-key` warns when the path is inside an unignored git work tree. |

`offkey.py --pair` also writes `offkey.toml` next to the key file if none exists. `offkeyd.py --pair` writes the Pi's key file (default `/etc/offkey/psk`). `offkeyd` otherwise writes no files; its logs go to standard output. The Pi setup in [docs/usage.md](docs/usage.md) installs system files (`/etc/offkey/`, a udev rule, a systemd unit, a module-load file).

## 5. Tests and CI

```
.venv/bin/python -m pytest
```

CI (`.github/workflows/tests.yml`) runs the same command on Python 3.11 for every push to `main` and every pull request that changes more than documentation. A green run means the unit and loopback tests pass. It does not exercise macOS key capture or `/dev/uinput`; see [docs/requirements.md](docs/requirements.md).

[![tests](https://github.com/sancheza/offkey/actions/workflows/tests.yml/badge.svg)](https://github.com/sancheza/offkey/actions/workflows/tests.yml)

## 6. License

[PolyForm Noncommercial 1.0.0](LICENSE).
