# ADR 0013: A saved list of named devices

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-25 |
| **Scope** | `offkey` repository |

## 1. Context

A sender uses several targets: more than one `offkeyd` device and a Chromecast. A single saved target and key ([ADR 0010](0010-find-targets-by-probing.md)) means pairing one `offkeyd` device breaks the one paired before.

## 2. Decision

| Topic | Decision |
|---|---|
| Storage | `devices.toml` in the sender's configuration folder, written whole by `offkey`, with one default |
| Identifier | A name chosen at pairing: up to 32 lowercase letters, digits, `-` or `_`, unique on this computer |
| Keys | One key file for each `offkeyd` device, `keys/<name>.psk`. Chromecasts share the sender's certificate |
| Choosing | `offkey <name>`; in the interface, arrows and Enter or a number. `--host` and `--config` bypass the list |
| Existing setups | The target in the default `offkey.toml` is imported once, keeping its key file |
| Same device | A saved name and a scanned address that resolve to the same IPv4 address are one device |

This replaces the "one target and one key" rule in ADR 0010.

## 3. Consequences

- After the import, `[target]` in the default `offkey.toml` no longer chooses the target.
- Comments in `devices.toml` are not kept.
- A device whose address changes needs its `host` edited, so a hostname is the better choice.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| `[devices]` tables in `offkey.toml` | Rewriting a hand-edited file risks its other settings |
| One config file for each device with `--config` | No list, no switching in the interface |
