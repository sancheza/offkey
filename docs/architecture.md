# offkey architecture

How the sender and the daemon work and what they put on the network and the disk.

## 1. Components

| Component | File | Role |
|---|---|---|
| Launchers | `offkey`, `offkeyd`, `offkey.cmd`, `offkeyd.cmd` | Run the script with the folder's `.venv`, through a symbolic link if needed, so no path has to be typed |
| Sender CLI | `scripts/offkey.py` | Parses configuration, wires the pieces, runs the capture loop |
| Capture (macOS) | `core/mac_capture.py` | `CGEventTap` on key down, key up and modifier changes; hides forwarded events from macOS. Modifier-change events for keys that are not modifiers pass through, and an error in the handler is logged and the key passed through, so the capture thread never ends |
| Capture (Windows) | `core/win_capture.py` | Low-level keyboard hook (`WH_KEYBOARD_LL`) through `ctypes`; hides forwarded events from Windows |
| Capture selection | `core/capture.py` | Chooses the capture class for the operating system |
| Paths | `core/paths.py` | Default configuration and key file locations |
| Target scan | `core/scan.py` | Probes the key port on each address in a range with the first handshake message; offkeyd answers with its nonce. Names come from reverse DNS; a target whose lookup takes over 4 seconds is listed without one |
| Target update | `core/update.py` | Runs the update script on a target through the system `ssh` client ([ADR 0014](adr/0014-update-targets-over-ssh.md)) |
| Sender setup | `core/sender_setup.py` | Pairing, scan, pick list, saving the chosen target, first-run guide |
| Interface | `core/tui.py` | Full-screen terminal interface (`curses`); screen content is built by a tested function |
| Help screen | `core/help_screen.py` | The `?` screen (dev ui-patterns section 42) |
| Log format | `core/log_format.py` | Console log format and colors (dev ADR 0020) |
| Pairing | `core/pairing.py` | 6-digit code pairing (SPAKE2) |
| Key map | `core/keymap.py` | macOS virtual keycode or Windows scan code to Linux `KEY_*` code |
| Controller | `core/controller.py` | Arm/disarm state, chord detection, which events are forwarded |
| Sounds | `core/chiptune.py` | Generates and plays the arm and disarm tunes (`afplay` on macOS, `winsound` on Windows) |
| Device list | `core/devices.py` | Named targets in `devices.toml`, one key file for each `offkeyd` device |
| Client | `core/client.py` | Connection, reconnect, send queue, heartbeat, latency samples |
| Chromecast link | `core/chromecast.py` | Android TV remote protocol: pairing, connection, key presses and text; same methods as the client ([ADR 0012](adr/0012-chromecast-target.md)) |
| Secure channel | `core/secure_channel.py` | Handshake, encryption, framing |
| Crypto fallback | `core/fallback_crypto.py` | Pure Python ChaCha20-Poly1305 and HKDF-SHA256, used automatically only where the compiled `cryptography` package cannot be installed (for example a cross-built target with no OpenSSL or Rust toolchain) |
| Protocol | `core/protocol.py` | 16-byte message format and validation |
| Environment repair | `scripts/ensure_env.py` | Standard library only; checks `.venv` and rebuilds it after a system Python change; run by the service before every start |
| Daemon CLI | `scripts/offkeyd.py` | Parses configuration, opens the virtual keyboard, runs the server |
| Daemon | `core/daemon.py` | Accepts connections, enforces one session, applies keys, releases held keys |
| Key tracker | `core/key_state.py` | Set of keys currently held |
| Virtual keyboard | `core/uinput_sink.py` | `/dev/uinput` device through `ioctl` and `write` (standard library). Falls back to the pre-4.5-kernel `uinput_user_dev` write-based setup, and always writes one `input_event` per `write()` call for kernels older than 3.11 ([ADR 0011](adr/0011-steam-link-target.md)) |

## 2. Data flow

```
Sender                                               Raspberry Pi
Capture    -> Controller -> Client -> TCP (encrypted) -> Daemon -> /dev/uinput -> kernel input
                 |                                        |
          arm / disarm                          held-key set, release on end
```

1. The capture reports each key transition: an event tap on macOS, a keyboard hook on Windows.
2. The key map converts it to a Linux code; keys without a Linux code pass through to the sender.
3. The controller forwards the event when armed and hides it from the sender.
4. The client queues the message; one writer thread assigns sequence numbers and sends.
5. The daemon decrypts, validates, updates the held-key set, writes `EV_KEY` and `SYN_REPORT`.

## 3. Wire protocol

**Handshake**

| Step | Direction | Content |
|---|---|---|
| 1 | Client to server | `OFK1` + 16-byte random nonce |
| 2 | Server to client | 16-byte random nonce |
| 3 | Both | Two 32-byte keys from HKDF-SHA256 (salt = both nonces, input = pre-shared key, info `offkey c2s` / `offkey s2c`) |
| 4 | Client to server | Encrypted `HELLO` (protocol version 1) |
| 5 | Server to client | Encrypted `HELLO` |

A wrong key fails the tag check at step 4 and the server closes the socket.

**Frame:** `u16` little-endian length, then ChaCha20-Poly1305 ciphertext. The AEAD nonce is a per-direction frame counter, so replayed, dropped or reordered frames fail authentication. Each frame carries one message.

**Message** (16 bytes, little-endian)

| Field | Type | Meaning |
|---|---|---|
| `type` | u8 | `HELLO` 0, `KEY` 1, `PING` 2, `PONG` 3, `RELEASE_ALL` 4, `BYE` 5, `KEYACK` 6 |
| `seq` | u32 | Starts at 1 per session; must increase |
| `code` | u16 | Linux key code, 1–248 |
| `state` | u8 | `UP` 0, `DOWN` 1 |
| `ts_us` | u64 | Sender high-resolution monotonic clock (`perf_counter`), microseconds; `PONG` echoes it |

TCP uses `TCP_NODELAY`. One event is one frame.

**Keystroke acknowledgement.** A sender that sets bit 0 of `state` in its `HELLO` (key acknowledgements) receives a `KEYACK` after the target writes each key. The `KEYACK` repeats the `KEY` message's fields, including `ts_us`, so the sender measures the round trip of a real key press: capture, queue, encrypt, network, decrypt, write to the virtual keyboard, reply. A key that is ignored (already held, already released) gets no `KEYACK`. A sender that does not set the bit gets none, and a target that does not know the bit never sends one, so old and new programs work together.

### 3.1 Pairing

Run by `offkeyd.py --pair` on the Pi and `offkey.py --pair` on the sender, on a separate TCP port (7879) that is open only during pairing.

| Step | Direction | Content |
|---|---|---|
| 1 | Sender to Pi | `OFKP` + SPAKE2 message (33 bytes), password = the 6-digit code |
| 2 | Pi to sender | SPAKE2 message (33 bytes) |
| 3 | Sender to Pi | HMAC confirmation (32 bytes) |
| 4 | Pi to sender | HMAC confirmation (32 bytes), sent only if step 3 matched |

Both sides derive the 32-byte pre-shared key from the SPAKE2 key with HKDF-SHA256 and write it to the key file (mode 600). A wrong code makes the Pi close the connection; 3 wrong codes or 2 minutes end the window. `offkeyd` reads the key file for every connection, so pairing needs no restart.

Security properties, the threat model and known limitations: [SECURITY.md](../SECURITY.md).

## 4. Sessions and key release

One session is active at a time. The daemon keeps one held-key set for the virtual keyboard.

| Trigger | Result |
|---|---|
| Socket closed or reset | Release all held keys |
| No frame for the timeout (3 s default) | Release all held keys |
| `BYE` | Release all held keys |
| `RELEASE_ALL` | Release all held keys; session continues |
| Authentication, protocol or key-range error | Release all held keys, close session |
| New authenticated connection | Close the old session, release its keys, then start the new one |
| Daemon shutdown | Close the session, release all held keys |
| `down` for a held key, `up` for a released key | Ignored |
| `seq` not greater than the last accepted | Dropped |

Release writes `EV_KEY` value 0 for every held key, newest first, then one `SYN_REPORT`.

## 5. Arming and the local keyboard

| State | Behavior |
|---|---|
| Disarmed | Nothing is forwarded; every key reaches the sender's applications |
| Armed | Every key except the toggle chord, the panic chord and the latch key goes to the Pi and is hidden from the sender |
| Paused | Armed, with keys staying on the sender. A tap of the latch key switches between Armed and Paused. Pausing releases every key held on the Pi. The toggle chord disarms from either state |
| Latch key tap | Press and release with no other key between. While Armed the press is held back from both the sender and the Pi until it is known to be a tap or a modifier. While Paused it passes to the sender |
| Latch key with another key | While Armed, the sender sends the latch key press to the Pi, then the other key. While Paused, both stay on the sender |
| Keys already held when arming or resuming | Their release reaches the sender, so it never sees an unmatched press |
| Chord keys | The final chord key (press and release) is consumed; modifiers pressed first are forwarded while armed and released on disarm |
| Link lost | The controller disarms immediately; the client reconnects in the background and stays disarmed |
| Auto-repeat | The sender's repeat events for forwarded keys are dropped; the Pi's kernel repeats because the virtual keyboard enables `EV_REP` |
| Caps Lock (macOS) | macOS reports one event per toggle; the sender sends a press and release |

The client sends a heartbeat `PING` every second. It treats five missed intervals as a lost link.

## 6. Key mapping

Defined in `core/keymap.py`. On macOS, Command maps to Meta (Linux Super), Option to Alt, Delete to Backspace, Forward Delete to Delete.

| Case | Mapping |
|---|---|
| ANSI keyboard, keycode 50 | `KEY_GRAVE` |
| ISO keyboard (type 41), keycode 10 | `KEY_GRAVE` |
| ISO keyboard, keycode 50 | `KEY_102ND` |
| Fn, media keys | Not forwarded |

Windows keys map by hardware scan code (the physical key position); extended keys (E0 prefix) use a separate table, and F13–F24 and Pause map by virtual key. The Left Control event that AltGr layouts add before Right Alt is ignored.

## 7. Threads

| Program | Thread | Work |
|---|---|---|
| `offkey` | Main | Runs the terminal interface (or waits for a signal with `--plain`) |
| `offkey` | Capture | macOS: event tap run loop (wakes every 0.2 s). Windows: keyboard hook message loop |
| `offkey` | Connection | Connect, reconnect, receive `PONG`s |
| `offkey` | Connection (Chromecast) | An `asyncio` loop that replaces the Connection, Writer and Heartbeat threads |
| `offkey` | Writer | Assign `seq`, encrypt, send |
| `offkey` | Heartbeat | Queue `PING` |
| `offkeyd` | Accept | Accept sockets |
| `offkeyd` | Session (one per connection) | Handshake and message loop; the active one writes to the device under a lock |

## 8. Files and network

| Item | Detail |
|---|---|
| Key file (both hosts) | Hex pre-shared key, mode 600 |
| Configuration | `offkey.toml` and `devices.toml` (sender), `offkeyd.toml` (Pi) |
| Saved device keys | `keys/<name>.psk` in the sender's configuration folder |
| Sounds | `arm.wav`, `disarm.wav` in the sender's configuration folder |
| Network | TCP port 7878 (configurable), sender to Pi |
| Chromecast | TCP ports 6466 (keys) and 6467 (pairing), sender to Chromecast; certificate and private key in `chromecast-cert.pem` and `chromecast-key.pem` in the sender's configuration folder |
| Device | `/dev/uinput`, virtual keyboard named `offkeyd virtual keyboard` |
| Logs | Standard output (journal under systemd); key codes are not logged |
