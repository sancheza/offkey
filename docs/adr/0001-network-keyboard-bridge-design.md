# ADR 0001: Network keyboard bridge design

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

A Mac must drive the local input stack of a headless Raspberry Pi with no extra hardware. Keys need exact press and release timing, a fail-safe against stuck modifiers, and protection on shared Wi-Fi.

## 2. Decision

| # | Topic | Decision |
|---|---|---|
| 1 | Transport and authentication | Built-in pre-shared key; a handshake derives per-session ChaCha20-Poly1305 keys; `offkeyd` may listen on a LAN interface |
| 2 | Keymap authority | `offkey` maps macOS keycodes to Linux codes; the wire carries Linux codes only |
| 3 | Auto-repeat | Pi kernel repeat (`EV_REP`); `offkey` drops macOS repeats and sends only `down` and `up` |
| 4 | Local keys | While armed, every key is forwarded except the toggle and panic chords |
| 5 | Multi-client policy | A new authenticated connection replaces the old one after its keys are released |
| 6 | Language | Python 3 for both programs: `pyobjc-framework-Quartz` (Mac), `python-evdev` (Pi), `cryptography` (both) |

## 3. Consequences

- Both hosts hold the same key file; rotating it means replacing both files.
- The wire protocol is layout-neutral; layout changes touch only `core/keymap.py`.
- Key repeat timing follows the Pi's kernel settings.
- Python on the Pi adds an interpreter and three packages to the deployment.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| SSH port forward | TCP inside SSH adds head-of-line delay on Wi-Fi; needs a tunnel process per session |
| WireGuard or Tailscale only | `offkeyd` would have no authentication of its own |
| Daemon-side keymap | Layout knowledge on the Pi; protocol tied to macOS keycodes |
| Client-sent repeats | Double repeat risk; more traffic |
| Reject a second connection | A crashed client holding the lease blocks the next |
| Swift sender | Separate toolchain; the Pi side is Python |
| Rust on both sides | Departs from the repo's Python standards |
