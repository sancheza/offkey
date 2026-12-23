# ADR 0011: Steam Link as a daemon target

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-23 |
| **Scope** | `offkey` repository |

## 1. Context

The Steam Link (hardware, discontinued) is a 2013-era ARMv7 device with 263 MB RAM, running a vendor Linux kernel (3.8.13) with no on-device compiler and no Python. It has no package manager with network access, and its vendor OS image ships no Python, no OpenSSL development headers and no Rust toolchain. Root SSH is available once enabled through its SDK's USB-file method. Running `offkeyd` there needs a Python interpreter built for the target rather than installed, and that interpreter needs to run the project's cryptography and `/dev/uinput` code on a kernel old enough to predate several assumptions the rest of the project makes about a modern Linux target.

## 2. Decision

| Topic | Decision |
|---|---|
| Interpreter | A statically linked CPython 3.11, cross-compiled for `arm-linux-musleabihf` with Zig as the C compiler (bundles its own musl libc and cross linker, so no separate toolchain install). `scripts/build_steamlink_runtime.py` automates the build and packages it with `offkeyd` and its dependencies into one tarball. |
| Cryptography | `cryptography`'s C extension needs OpenSSL or a Rust toolchain cross-built for the same target, which this build does not attempt. `core/secure_channel.py` falls back to `core/fallback_crypto.py`, a pure Python ChaCha20-Poly1305 and HKDF-SHA256 implementation, only when `cryptography` cannot be imported. Verified byte-for-byte against `cryptography` across hundreds of randomized trials (encrypt, decrypt, tamper detection, HKDF at several lengths) before use on the device. The Mac and Windows senders are unaffected; they always have the real package. |
| `/dev/uinput` setup | The kernel predates the `UI_DEV_SETUP` ioctl (added in Linux 4.5); `core/uinput_sink.py` falls back to the legacy `uinput_user_dev` write-based setup on `EINVAL`/`ENOTTY` (this fallback also covers any other pre-4.5 target, not just the Steam Link). |
| `/dev/uinput` event writes | The kernel (3.8.13, February 2013) predates the upstream patch that let `uinput` accept more than one `input_event` per `write()` call (commit `cbf0541374e2`, merged around September 2013). Writing a key event and its `SYN_REPORT` in one `write()`, as the modern-kernel code did, left events undelivered most of the time on this kernel: a key event's sync could be lost, leaving it pending until an unrelated later write happened to supply one, which looked like most keystrokes vanishing and then several firing at once. `UInputSink.key()` and `.release()` now issue one `write()` per `input_event`, unconditionally, which fixed this on the device (confirmed 20/20 in a local, network-free repeated trial, against 0/1 before the fix). |
| Pairing | `spake2` is not cross-built for this target, so `offkeyd.py --pair` cannot run there. The target is set up with a manually generated key copied to both sides (README's "without pairing" method), not the interactive pairing flow. |
| Wi-Fi power save | The device's own Wi-Fi radio ships with power management on, adding tens of milliseconds of jitter. `iwconfig mlan0 power off` (the device has `iwconfig`, not `iw`) fixes it; not persisted across reboot by this ADR's scope. |
| Service persistence | Not solved here: the device has no `systemd` or `batocera-services` equivalent found so far. `offkeyd` is started by hand over SSH each session; it does not survive a reboot. |

## 3. Consequences

- The pure Python crypto path is slower per operation (about 4 ms encrypt, 4 ms decrypt on this CPU) than the C-accelerated library, acceptable for keystroke-rate traffic but not for a high-throughput use.
- A future kernel update on this device that backports the September 2013 `uinput` patch would make the single-event-per-write change unnecessary but not incorrect; it stays in place unconditionally rather than detecting the kernel version.
- Anyone rebuilding the runtime needs Zig, `llvm-readelf` (from a Homebrew LLVM package) and a matching-version host Python (3.11) to bootstrap the cross build; `scripts/build_steamlink_runtime.py` checks for these and gives the `brew install` command when one is missing.
- No persistent install exists yet; the target needs a manual `offkeyd` start after every reboot until a startup mechanism is found and verified.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| A from-scratch C receiver using Valve's `steamlink-sdk` | Matches the device's native toolchain exactly, but duplicates `offkeyd`'s logic in a second language and codebase; not needed once the static Python build proved workable |
| Cross-building OpenSSL and `cryptography` for the target | Removes the slower pure Python crypto path, but needs a Rust toolchain targeting `armv7-unknown-linux-musleabihf` plus a vendored OpenSSL build; deferred as a possible future improvement, not required for correct, adequately fast operation |
| Detecting the kernel version and only splitting `uinput` writes below 3.11 | Adds a runtime check for a write pattern that is correct unconditionally; the single-event-per-write form has no real downside on newer kernels either |
