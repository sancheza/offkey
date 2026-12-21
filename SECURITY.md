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
| Handshake, encryption and framing (`core/secure_channel.py`), pairing (`core/pairing.py`) | Vulnerabilities in macOS, Linux or Python |
| Key handling in `offkeyd` (`core/daemon.py`, `core/uinput_sink.py`) | Attacks that require an already-compromised Mac or Pi account |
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
| Logging | Key codes are never logged. |

Details: [docs/architecture.md](docs/architecture.md).
