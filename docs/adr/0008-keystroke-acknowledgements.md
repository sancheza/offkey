# ADR 0008: Acknowledge each key so the sender can measure keystroke latency

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

The sender measured the round trip of a heartbeat frame sent once a second. That figure leaves out the path a real key takes: capture, the send queue, encryption, and the write to the virtual keyboard. Keystroke latency is the highest priority, so the sender should measure real keys.

## 2. Decision

| Topic | Decision |
|---|---|
| Measurement | The target replies with a `KEYACK` after it writes a key. The reply repeats the key message's timestamp, so the sender times the whole round trip with one clock. |
| Opt-in | A sender sets bit 0 in the `state` field of its `HELLO` to ask for acknowledgements. A target that does not know the bit ignores it, and a target never sends a `KEYACK` to a sender that did not ask. |
| Order | The `KEYACK` is sent after the key is written and after the write lock is released, so it cannot delay the key it acknowledges. |
| Ignored keys | A key that is already held or already released is not acknowledged. |
| Display | The interface shows the last key and p50, p95, p99 over the last 200 keys. |

## 3. Consequences

- One extra small frame per key from the target. Measured cost: about 17 µs per key on a Mac (loopback), about 7 µs per frame on the Batocera target; the key round trip over Wi-Fi (p50 7.5 ms) equals the heartbeat round trip.
- Old and new senders and targets work together; the keystroke line stays empty when the target is older.
- The frame length and encryption are unchanged, so traffic analysis learns no more than before (repo ADR 0007, item 3).

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Keep the heartbeat round trip | Misses capture, queuing and the virtual-keyboard write |
| Sender-side processing time only | Misses the network and the target |
| Acknowledge every key to every sender | Breaks older senders that do not expect the frame |
