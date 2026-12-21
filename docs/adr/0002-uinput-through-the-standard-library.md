# ADR 0002: Write the virtual keyboard with the standard library

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

Repo ADR 0001 (decision 6) names `python-evdev` for the Pi side. `python-evdev` is published as source and compiles a C extension, which needs a compiler, Python headers and Linux headers on the Pi. Some target systems have none of them (an appliance Linux without a compiler or package manager). The daemon needs five ioctls and one write format.

## 2. Decision

`core/uinput_sink.py` creates and writes the virtual keyboard with `fcntl.ioctl`, `os.write` and `struct`, following `linux/uinput.h` and `linux/input.h`. `python-evdev` is not a dependency. This replaces the `python-evdev` part of repo ADR 0001, decision 6.

## 3. Consequences

- The Pi needs Python 3.11+ and `cryptography` (a prebuilt wheel); it needs no compiler.
- The ioctl numbers use the generic Linux encoding (x86, ARM). Other architectures need a different encoding.
- A unit test pins each ioctl number and the event bytes; the real device is checked on a Pi.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Keep `python-evdev`, document build tools | Fails on systems without a compiler |
| Prebuilt `evdev-binary` | Third-party wheel that may not match the running kernel |
