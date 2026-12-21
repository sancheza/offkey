# ADR 0004: Windows sender with a low-level keyboard hook

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

The protocol and the daemon do not depend on the sender's operating system. Only key capture and the key map do. A Windows sender needs a way to see every key system-wide, hide forwarded keys from Windows, and map keys to Linux codes.

## 2. Decision

| Topic | Decision |
|---|---|
| Capture | A low-level keyboard hook (`WH_KEYBOARD_LL`) installed through `ctypes`; no new dependency. The hook runs on a background thread with its own message loop. |
| Interface | `core/capture.py` chooses `mac_capture` or `win_capture`. Both start on a background thread and report errors as `CaptureError`. |
| Key map | By hardware scan code (physical key position). Extended keys use a separate table; F13–F24 and Pause map by virtual key. |
| AltGr | The Left Control event that AltGr layouts add before Right Alt (scan-code bit `0x200`) is ignored. |
| Auto-repeat | The Windows capture drops repeats for keys it already saw as down, and hides them only while the key goes to the Pi. |
| Injected input | Events marked as injected are passed through unchanged. |
| Locations | `%APPDATA%\offkey` on Windows, `~/.config/offkey` elsewhere. |

## 3. Consequences

- The hook cannot see windows that run as administrator unless `offkey` does too, and Windows reserves Ctrl+Alt+Del and Windows+L.
- The hook callback must return quickly; it only maps the key and queues the event.
- The Windows capture is not covered by automated tests; the key map is.
- The macOS capture also moved to a background thread, which leaves the main thread free for the interface.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Raw Input | Cannot hide keys from other applications |
| A third-party keyboard library | An extra dependency for about 150 lines of `ctypes` |
| Map by virtual key | Depends on the keyboard layout; the Pi expects physical positions |
