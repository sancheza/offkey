# ADR 0014: Update targets over SSH

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-28 |
| **Scope** | `offkey` repository |

## 1. Context

Updating a target meant logging in to it and typing several commands. An older copy can lack files the sender's instructions name.

## 2. Decision

| Topic | Decision |
|---|---|
| Command | `offkey --update <name>`, for a saved `offkeyd` device |
| Transport | The system `ssh` client, as `root` unless `--ssh-user` names another account. `ssh` handles keys, host key checks and password prompts; `offkey` handles no password |
| Source | The `main` branch on GitHub, downloaded by the target (`git pull` where the install is a clone) |
| Targets | Raspberry Pi OS and Batocera, told apart by their install folder |
| Service file | Replaced; a changed one is saved first |
| Protocol | Unchanged: `offkeyd` gains no way to change its own code |

## 3. Consequences

- The target needs SSH and access to GitHub.
- Edits to the service file must be copied into the new one.
- A Steam Link is still updated by rebuilding and copying it.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Push the sender's copy of the code | Sends uncommitted changes to the target |
| Update through `offkeyd` | Anyone with the pairing key could run code on the target |
