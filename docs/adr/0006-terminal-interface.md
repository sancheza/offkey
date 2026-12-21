# ADR 0006: Full-screen terminal interface for the sender

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

The sender printed log lines. A first-time user cannot tell at a glance whether it is connected, which state it is in, or what to press. A menu-bar or tray icon (repo issue 1) needs a graphical library per operating system and a stable signed application identity.

## 2. Decision

| Topic | Decision |
|---|---|
| Interface | A full-screen terminal interface using `curses` (standard library; `windows-curses` on Windows). |
| Content | Connection, state (Disarmed, Armed, Paused), latency percentiles, the key list, a log. |
| Testing | The screen is built by a pure function from a snapshot, so tests need no terminal. |
| Plain mode | `--plain`, or any non-terminal output, prints log lines as before. |
| First run | With no settings and a terminal, `offkey` asks for the Pi address and pairs. |
| Log format | Console lines follow dev ADR 0020: level colors with amber for warnings, an 8-character label column, `NO_COLOR` and `FORCE_COLOR`. |
| Threads | Key capture runs on a background thread; the interface owns the main thread. |

## 3. Consequences

- The interface receives keys only while disarmed or paused; while armed they go to the Pi.
- One more Windows dependency (`windows-curses`).
- A menu-bar or tray icon is tracked in repo issue 1.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| A rich terminal library | More dependencies than `curses` for one screen |
| A local web page | A browser tab to keep open; more moving parts for a status screen |
| Log lines only | No at-a-glance state |
