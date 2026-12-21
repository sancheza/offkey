# ADR 0007: Security review decisions

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

A review of the connection (authentication and encryption of keystrokes in transit) tested the daemon over loopback with recorded, replayed, tampered, dropped and reflected traffic (`tests/test_security.py`). Authentication, confidentiality, integrity, replay protection and the pairing limits held. Five limitations were found. Keystroke latency is the highest priority, and the system runs on home networks.

## 2. Decision

| # | Limitation | Decision | Reason | Cost to fix | Revisit when |
|---|---|---|---|---|---|
| 1 | No forward secrecy | Deferred | Home use; the key file is the only way to read recorded traffic | One X25519 exchange per session, mixed into the key derivation (58 microseconds for both sides on a Mac; not measured on a Pi). Per-key encryption is unchanged, so key latency is the same. The protocol version changes, so the Pi and every sender update together. | The key file is shared, stored off the computers, or traffic crosses an untrusted network |
| 2 | Unlimited unauthenticated connections | Deferred | Reachable only from the home network; stalls clear after the 5-second handshake timeout | A counter and a limit on connections that have not authenticated; no per-key cost | The Pi is reachable from an untrusted network |
| 3 | Frame timing visible | Accepted | Padding or batching frames would add latency | Added latency per key | Never, unless latency stops being the priority |
| 4 | Pairing window can be used up | Accepted | Needs a device on the home network during the 2-minute window; pairing is run by the owner | Rate limits per source address | Pairing is offered on an untrusted network |
| 5 | No key file permission check on Windows | Accepted | The key file sits in the user profile folder | A check of the file's access control list | Shared Windows accounts |

## 3. Consequences

- Traffic recorded on the network can be decrypted by anyone who later obtains a key file.
- A device on the network can hold the Pi's connection threads for 5 seconds at a time.
- `SECURITY.md` lists the limitations; `docs/requirements.md` rows S9 and S10 track the deferred items.
- Re-pairing replaces the key and ends the exposure of past recordings only for future sessions.

## 4. Alternatives considered

| Alternative | Why not now |
|---|---|
| Implement items 1 and 2 immediately | Not needed for the home network the system targets; the owner prefers to keep the protocol unchanged |
| Run over a VPN or SSH tunnel | Adds a layer that increases latency and setup steps |
