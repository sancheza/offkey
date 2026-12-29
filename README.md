# OffKey

Ever wanted to interact with a headless Linux appliance without connecting a physical keyboard? Whether it's a Raspberry Pi running Batocera, RetroPie or another Raspberry Pi-based system, or a Steam Link, sometimes you just need to send a few keystrokes.

Now you can send keyboard input directly from your Mac or Windows PC to your Raspberry Pi or Steam Link over your local network.

Simply run the lightweight service on your Pi, connect from your computer, and start typing.

No Bluetooth. No additional hardware. No physical keyboard. Just a simple way to interact with your Raspberry Pi remotely.


It also types on a Chromecast with Google TV, with nothing installed on it.

## 🕹️ Play vintage computers from your couch

**Your laptop is now the keyboard for your retro gaming system.**

Emulation systems like Batocera bring the classic home computers back to the big screen. A gamepad is
perfect for consoles, but computer games expect a *keyboard*. With OffKey you already have one:

- **Sink into the couch** with your laptop and type straight into the game on your TV.
- **No extra keyboard** to buy, charge, pair or trip over.
- **Type like you're at the original machine:** letters, arrows and Space go straight to the game.
- **Instant switching:** tap Right Option to get your laptop back, tap it again to return to the game.

Grab a gamepad for the console classics, open your laptop for the computer ones, and never get up.

> [!NOTE]
> Tried with Apple II games on Batocera 44 from a Mac. Some emulators need a setting so that they hand
> the keyboard to the game.

**Introducing OffKey**

Forward a Mac or Windows keyboard to a headless Raspberry Pi, Batocera system or Steam Link over Wi-Fi. The target receives each key through `/dev/uinput` as a physical USB keyboard: consoles, login prompts and evdev programs work with no desktop.

| Part | Runs on | Entry point |
|---|---|---|
| `offkey` | macOS (Apple Silicon), or Windows with limited support ([status](docs/requirements.md#4-platform)) | `scripts/offkey.py` |
| `offkeyd` | Raspberry Pi, Batocera, or Steam Link | `scripts/offkeyd.py` |

## 1. Features

- Press, release and held-modifier chords, with kernel auto-repeat on the Pi.
- Chromecast with Google TV: typing and navigation keys over the Android TV remote protocol ([setup](docs/usage.md)).
- Saved devices: give each target a name, connect with `./offkey <name>`, or press its number to switch.
- Pair once with a 6-digit code; the link is encrypted and authenticated (ChaCha20-Poly1305).
- Install on a Raspberry Pi OS or Batocera target with `./offkey --install <host>`; update it with `./offkey --update <name>`.
- Every held key is released within 3 seconds when the sender crashes, disconnects or goes silent.
- Toggle chord (Control+Option+Command+K) arms and disarms forwarding; a panic chord releases everything.
- Find targets: scan the network (this computer's /24, or a range you set) and pick one from a list.
- Full-screen terminal interface: connection, state, latency and log.
- A tap of Right Option (configurable) switches between sending to the Pi and typing on your computer while armed. Key names are macOS names; on Windows, Option is Alt and Command is the Windows key.
- Keystroke latency in the interface: the round trip of each key press (last key, p50, p95, p99), next to the heartbeat round trip.

## 2. Quick start

```
git clone https://github.com/sancheza/offkey.git && cd offkey
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
./offkey --install <pi host> --ssh-user <account>
./offkey
```

These are the macOS commands. Windows commands, Pi install and service setup, macOS permissions, configuration and first run: [docs/usage.md](docs/usage.md).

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
| `chromecast-cert.pem`, `chromecast-key.pem` in the same folder | `offkey.py --pair` with a Chromecast | Identifies this computer to the Chromecast; private key mode 600 |
| `arm.wav`, `disarm.wav` in the same folder | `offkey.py`, on first use | The arm and disarm sounds |
| `devices.toml`, `keys/<name>.psk` in the same folder | `offkey.py` | Saved devices and one key for each `offkeyd` device |

`offkey.py --pair` also writes `offkey.toml` next to the key file if none exists. `offkeyd.py --pair` writes the Pi's key file (default `/etc/offkey/psk`). `offkeyd` otherwise writes no files; its logs go to standard output. The Pi setup in [docs/usage.md](docs/usage.md) installs system files (`/etc/offkey/`, a udev rule, a systemd unit, a module-load file).

## 5. Tests and CI

```
.venv/bin/python -m pytest
```

CI (`.github/workflows/tests.yml`) runs the same command on Python 3.11 for every push to `main` and every pull request that changes more than documentation.

| Job | A green run means |
|---|---|
| `run-tests` on Linux | Unit and loopback tests pass, including the Windows capture logic |
| `run-tests` on macOS | The same, plus the macOS capture logic |
| `run-tests` on Windows | The same, plus the Windows keyboard hook installs and is removed |

No job types on a physical keyboard or writes to a real `/dev/uinput`; see [docs/requirements.md](docs/requirements.md).

[![tests](https://github.com/sancheza/offkey/actions/workflows/tests.yml/badge.svg)](https://github.com/sancheza/offkey/actions/workflows/tests.yml)

## 6. License

[PolyForm Noncommercial 1.0.0](LICENSE).
