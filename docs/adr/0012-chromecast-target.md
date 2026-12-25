# ADR 0012: Chromecast with Google TV as a target without a daemon

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-25 |
| **Scope** | `offkey` repository |

## 1. Context

A Chromecast with Google TV runs Android TV. It gives no root access and no way to run `offkeyd` with `/dev/uinput`. It does run the Android TV remote service, which accepts key presses and text from a paired client.

## 2. Decision

| Topic | Decision |
|---|---|
| Protocol | The sender speaks the Android TV remote protocol (port 6466, pairing on 6467) through `androidtvremote2`. Nothing is installed on the device. |
| Printable characters | Sent as text, with Shift applied on the sender using the US layout. The device ignores letter and space key presses. |
| Navigation and editing keys | Sent as key presses, held from key down to key up. |
| Control, Option, Command chords | Type nothing. |
| Pairing | The device's 6-character code. The sender keeps a certificate and private key in its configuration folder. |
| Recognition | A device whose certificate on port 6467 is named `atvremote/...` is treated as a Chromecast. `[target] type` or `--type` overrides. |
| Dependency | Installed on macOS and Windows only; imported when a Chromecast is used. |

## 3. Consequences

- Text reaches standard Android text boxes. Apps that draw their own keyboard may ignore it.
- The protocol has no acknowledgement, so the interface shows no latency for this target.
- Characters follow the US layout whatever the sender's layout is.
- Other Android TV devices speak the same protocol; they are untested.
- A scan probes two ports on each address, with 128 parallel probes to keep a /24 at about 2 seconds.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| ADB with a virtual HID keyboard | Behaves like a physical keyboard, but needs developer options and network debugging on the device; untested |
| `offkeyd` on the device | Needs root |
