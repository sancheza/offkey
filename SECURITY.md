# Security Policy

## 1. Reporting a Vulnerability

Use GitHub private vulnerability reporting: **Security** tab → **Report a vulnerability** ([report](https://github.com/sancheza/offkey/security/advisories/new)).

Do not open a public issue for a vulnerability.

Include:

- Affected version (`offkey.py -v`, `offkeyd.py -v`) and operating systems
- Steps to reproduce
- Impact

## 2. Supported Versions

| Version | Supported |
|:--- |:--- |
| Latest release | Yes |
| Older releases | No. Upgrade to the latest release. |

## 3. Scope

| In scope | Out of scope |
|:--- |:--- |
| Handshake, encryption and framing (`core/secure_channel.py`), pairing (`core/pairing.py`) | Vulnerabilities in macOS, Windows, Linux or Python |
| Key handling in `offkeyd` (`core/daemon.py`, `core/uinput_sink.py`) | Attacks that require an already-compromised sender or Pi account |
| Pre-shared key file handling | A pre-shared key that its owner shared or leaked |

## 4. Security Model

| Property | Behavior |
|:--- |:--- |
| Authentication | A pre-shared key. A peer without it fails the first encrypted frame and the connection closes. |
| Confidentiality and integrity | Every frame is ChaCha20-Poly1305 with keys derived per session (HKDF-SHA256) from the pre-shared key and two fresh nonces. |
| Replay | The frame counter is the AEAD nonce; replayed, dropped or reordered frames fail authentication. |
| Pairing | A 6-digit code and SPAKE2 (a password-authenticated key exchange); 3 wrong codes or 2 minutes close the window. |
| Key file | Created with mode 600; both programs refuse a key file readable by group or others. |
| Privilege | `offkeyd` runs as a dedicated non-root account with access to `/dev/uinput` only. |
| Updates | `offkey --update` logs in with the system `ssh` client and installs the GitHub `main` branch on the target. `offkey` handles no password. |
| Logging | Key codes are never logged. |
| Chromecast | The link uses the Android TV remote protocol: TLS with certificates exchanged at pairing. The private key is stored with mode 600. Typed text is not logged. |

Details: [docs/architecture.md](docs/architecture.md).

## 5. Threat Model

| Assumption | Detail |
|:--- |:--- |
| Network | A home network. Ports 7878 (keys) and 7879 (pairing, open only while pairing) are reachable from the local network and are not forwarded from the internet. |
| Attacker | A device on the same network that can read, replay, change or inject traffic, and can open connections to the Pi. |
| Not covered | An attacker who holds the key file, or controls the Mac, Windows PC or Pi. |

## 6. Known Limitations

Status: **Deferred** means the owner decided not to change it now; **Accepted** means the behavior stays as designed. Decisions and reasons: [repo ADR 0007](docs/adr/0007-security-review-decisions.md).

| # | Limitation | Effect | Status |
|:--- |:--- |:--- |:--- |
| 1 | No forward secrecy: session keys derive only from the pre-shared key and two nonces. | Recorded traffic can be decrypted later by anyone who obtains the key file. | Deferred |
| 2 | No limit on unauthenticated connections: each uses a thread until the 5-second handshake timeout. | A device on the network can hold the Pi's threads and stall new connections while it keeps connecting. Keystrokes stay protected. | Deferred |
| 3 | Frame timing is visible: every frame is the same size, but frames are sent when keys are pressed. | An observer can see when and how fast typing happens, not which keys. | Accepted |
| 4 | Three wrong pairing codes close the pairing window. | A device on the network can block pairing; it cannot complete pairing without the code. | Accepted |
| 5 | The Windows sender does not check key file permissions. | The key file relies on the permissions of the user profile folder. | Accepted |
| 6 | `offkeyd` answers the first handshake message with its nonce before authenticating, which is how the scan recognizes it. | A device on the network can tell that a port is `offkeyd`; it learns nothing else, and the open port already shows a service. | Accepted |
