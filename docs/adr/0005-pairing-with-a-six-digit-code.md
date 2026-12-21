# ADR 0005: Pair with a 6-digit code

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

Setup required creating a key file on one machine, copying it to the other and setting its permissions. First-time users are most likely to get that step wrong. A short code is easy to type, but a 6-digit code is guessable unless the exchange limits guesses to the live connection.

## 2. Decision

| Topic | Decision |
|---|---|
| Method | SPAKE2 (a password-authenticated key exchange, library `spake2`) with the 6-digit code as the password. An eavesdropper cannot test guesses offline. |
| Confirmation | Both sides exchange HMACs of the shared key; the Pi sends its confirmation only after the sender's matches. |
| Limits | 3 wrong codes or 2 minutes, then the pairing window closes. Connections that are not pairing clients do not use an attempt. |
| Port | A separate TCP port (7879), open only while `offkeyd.py --pair` runs. |
| Key | Derived from the exchange with HKDF-SHA256 and written to the key file (mode 600) by both sides. |
| Daemon | Reads the key file for every connection and may start before pairing. |
| Manual key | `--init-key` and copying a file stay available for scripted setups. |

## 3. Consequences

- One more dependency (`spake2`, pure Python).
- A person on the same network who sees the pairing window open has three guesses at one in a million each.
- Re-pairing replaces the key; sessions already open keep working until they end.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Copy the key file | The step first-time users get wrong most often |
| Pasting a long connect string | Long to read and type; the code is short |
| Diffie-Hellman authenticated by the code | Allows offline guessing of a 6-digit code |
| Writing a custom key exchange | Cryptographic code should come from a reviewed library |
