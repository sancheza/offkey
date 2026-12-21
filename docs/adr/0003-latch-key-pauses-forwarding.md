# ADR 0003: A latch key switches between the Pi and the Mac

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-21 |
| **Scope** | `offkey` repository |

## 1. Context

Arming with a four-key chord moves the whole keyboard to the Pi. Switching back and forth during a session is slow with a chord. A single key is quicker, but a key that also acts as a modifier must keep working with other keys.

## 2. Decision

| Topic | Decision |
|---|---|
| States | Disarmed, Armed, Paused. Paused is Armed with keys staying on the Mac. |
| Switch | A tap of the latch key (press and release with no other key between) switches between Armed and Paused. The latch key works only while armed. |
| Modifier use | The latch key held with another key is an ordinary modifier: sent to the Pi while Armed, kept on the Mac while Paused. While Armed its press is held back until it is known to be a tap or a modifier. |
| Default key | Right Option, set with `keys.latch`; `none` turns the feature off. |
| Pausing | Releases every key held on the Pi. |

## 3. Consequences

- The latch key is never sent to the Pi as a lone key.
- A modifier press on the Pi can arrive after the tap decision, which is the delay of the next key press.
- Existing configurations keep working; the toggle and panic chords are unchanged.

## 4. Alternatives considered

| Alternative | Why not |
|---|---|
| Latch only, no tap/modifier distinction | The key could not be used as a modifier |
| A fourth chord to pause | Slower than one key |
| Caps Lock as default | The effect on the Mac's own Caps Lock state is not verified |
| A function key above F12 as default | Not present on laptop keyboards |
