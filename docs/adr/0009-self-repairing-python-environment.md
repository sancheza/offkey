# ADR 0009: Rebuild the Python environment automatically

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

The daemon runs from a virtual environment tied to the system Python that created it. A system update that replaces the Python (Batocera went from 3.12 to 3.14; a Raspberry Pi OS release upgrade does the same) leaves the environment without its packages, and the service fails to start. People update their targets, so a manual rebuild after every update is not acceptable.

## 2. Decision

| Topic | Decision |
|---|---|
| Repair | `scripts/ensure_env.py` checks that the environment imports the packages `offkeyd` needs. When it does not, the script removes `.venv`, builds a new one and installs `requirements.txt` and the repo. |
| Where it runs | Under the system Python with the standard library only, so it works when the environment does not. It runs before every start of the daemon: the Batocera service script (in the background, so boot does not wait) and the systemd unit (`ExecStartPre=+`, with full privileges so it can write `.venv`). |
| Network | A rebuild needs the package index. The script retries every 10 seconds for up to 10 minutes, so a start at boot waits for the network. |
| One rebuild at a time | A lock directory; a lock older than 30 minutes is taken over. |
| Scope | Every target. |

## 3. Consequences

- After an update the keyboard is unavailable until the rebuild finishes: about 20 seconds with a network (measured on Batocera), up to 10 minutes of retries without one.
- The first start after an update needs internet access.
- A rebuild run by systemd leaves files in `/opt/offkey` owned by root.
- The repair logic is covered by unit tests; the systemd path is not verified on hardware.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Bundle a standalone Python (about 45 MB download) | Not chosen by the owner; it would also remove the need for the network after an update, so it remains an option if rebuilds prove unreliable |
| Rebuild by hand after each update | Fails silently for users who do not read the log |
| Make the packages independent of the Python version | `cffi`, a dependency of `cryptography`, ships a compiled file per Python version |
