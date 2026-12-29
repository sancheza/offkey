# ADR 0015: Install targets over SSH

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-29 |
| **Scope** | `offkey` repository |

## 1. Context

Installing a target takes several commands on it, then pairing from two computers. An unsupported operating system fails partway, with a message that does not name the cause.

## 2. Decision

| Topic | Decision |
|---|---|
| Command | `offkey --install <host>` |
| Transport and source | As in [ADR 0014](0014-update-targets-over-ssh.md): the system `ssh` client, and the `main` branch downloaded by the target |
| Checks | Supported system and Python 3.11 or later, before any change |
| Environment | `scripts/ensure_env.py`, the same script used for manual installs and repairs |
| Pairing | Started in the same SSH session; the sender reads the code from it and completes the pairing |
| Repeat runs | Allowed; a working pairing and an existing configuration file are kept |

## 3. Consequences

- The target needs SSH, `sudo` or `root`, and access to GitHub and the package index.
- The pairing port must be reachable from the sender.
- A Steam Link is still built and copied by hand.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Send a key over SSH | Needs the key kept off the command line and a second session |
| Print the code for the user to type | A manual step with no added protection: the SSH login already controls the target |
