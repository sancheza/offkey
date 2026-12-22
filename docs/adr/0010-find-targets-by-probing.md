# ADR 0010: Find targets by probing the key port

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-22 |
| **Scope** | `offkey` repository |

## 1. Context

Pairing and connecting need the target's address, which a first-time user has to look up. The sender should find targets itself and offer a pick list.

## 2. Decision

| Topic | Decision |
|---|---|
| Method | The sender opens a connection to the key port on every address in a range and sends the first handshake message (the magic bytes and a nonce). `offkeyd` replies with its nonce; other services do not. No key is needed. |
| Range | This computer's /24, detected from the route to a documentation address (no packet is sent). `[scan] network` or `--scan-network` replaces it. Ranges above a /22 (1,024 addresses) are refused. |
| Speed | 64 parallel probes with a 0.5-second timeout: about 2 seconds for a /24. |
| Where | `offkey.py --scan`, the `s` key in the interface, and the first-run guide. |
| On pick | Check whether this computer's key works with the target. If so, ask before saving the target. If not, offer to pair first. One target and one key stay saved. |
| Names | Reverse DNS for the list, with a short time limit. |
| Daemon | A connection that hangs up during the handshake is logged at info level, not as a warning, so a scan does not fill the log with warnings. |

## 3. Consequences

- Every scan opens a connection to every address in the range; the documentation says to scan only networks you own.
- A device on the network can use the same probe to recognize `offkeyd` (SECURITY.md, limitation 6).
- A target on a different port or in another range is not found; the user sets the range or types the address.
- Picking a different target replaces the saved key.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Multicast DNS or a broadcast announcement | The target would need a new announcer, and routers often block multicast on Wi-Fi |
| Scan with the key (authenticated probe) | Cannot find a target that is not yet paired, which is the first-run case |
| A saved list of several targets | A larger change to the config, keys and pairing; not requested |
