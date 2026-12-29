# offkey overview

offkey sends the keyboard of a Mac or Windows PC to a headless Linux device over Wi-Fi: a Raspberry Pi, a Raspberry Pi running Batocera, or a Steam Link. It also types on a Chromecast with Google TV, which needs nothing installed ([ADR 0012](adr/0012-chromecast-target.md)). The Linux target receives each key as if it came from a physical USB keyboard, so consoles, login prompts and evdev programs work without a desktop environment.

## 1. Parts

| Part | Runs on | Role |
|---|---|---|
| `offkey` | macOS (Apple Silicon) or Windows | Captures keys system-wide, maps them to Linux key codes, sends them over an encrypted connection |
| `offkeyd` | Raspberry Pi, Batocera, or Steam Link | Authenticates the sender, writes the keys to a virtual keyboard in `/dev/uinput`, releases held keys when the sender goes away |

Design details: [architecture.md](architecture.md). Requirements and their status: [requirements.md](requirements.md). Setup and daily use: [usage.md](usage.md).

## 2. Scenarios

| # | Scenario | What offkey provides |
|---|---|---|
| 1 | Operate the Pi's local console from your computer | Login, VT switching and console applications receive real key press and release events |
| 2 | Chords and held modifiers | Modifiers stay held across multi-key actions; no escape-sequence translation |
| 3 | Keep your computer usable | A hotkey arms and disarms forwarding; unarmed, every key stays on your computer |
| 4 | Network drop or sender crash | The Pi releases every held key within 3 seconds |
| 5 | Shared or multi-VLAN Wi-Fi | Every frame is encrypted and authenticated with a pre-shared key, set up by pairing with a 6-digit code |
| 6 | Play vintage computer games on a TV (Batocera and other emulation systems) | Your laptop is the game's keyboard, from the couch, with no keyboard attached to the Pi |

### Retro computing from the couch

**This is where OffKey gets fun.** A game console in the living room meets a gamepad's limits the moment
you load a computer classic: those games want typed commands, names and single-letter controls.
OffKey turns the laptop already on your knees into the keyboard of the emulated machine. No second
keyboard, no dongle, no walking to the TV.

> [!NOTE]
> Tried with Apple II games on Batocera 44 from a Mac. Emulator settings can keep keys for menus and
> hotkeys; check them if a game ignores the keyboard.

## 3. Comparison with other tools

| Tool | What it does | Gap for this use |
|---|---|---|
| Deskflow, Lan Mouse, Synergy, Barrier, Input Leap | Share a keyboard and pointer between desktops through X11, Wayland or portal APIs | The Pi has no desktop session to attach to |
| SSH shell or PTY | Sends characters and escape sequences | No key-up timing, no simultaneous chords, no input to the local console |
| VNC, RDP, browser KVM | Stream the screen and send input through a desktop session | Needs a desktop stack; screen encoding dominates latency |
| Raspberry Pi Connect | Remote screen and shell access | Not a raw keyboard device |
| KeyMimePi, USB gadget HID tools | Make the Pi a USB keyboard for another computer | Target is an external host, not the Pi's own input stack |
| `netevent`, `rkvm`, `remote-uinput-rs`, `inputpipe`, `hoip`, `vkeyboard` | Forward Linux evdev events into `/dev/uinput` on another machine | Capture is Linux-only (`vkeyboard` lists macOS capture as unfinished); most send plain TCP; no documented key release on disconnect |
| `pi-keyboard-bridge` | macOS sender with TLS to a Pi that emulates a USB keyboard for another host | Output goes to an external host through gadget mode |
| `rpi-hub` | Forwards a Pi-attached keyboard to a Mac over Bluetooth HID | Opposite direction |
| Raw `uinput` or `libevdev` | Create a virtual keyboard on Linux | Only the Pi-side primitive; no capture, transport, encryption or key release |

No listed tool combines system-wide key capture on macOS and Windows, an encrypted and authenticated link, `/dev/uinput` injection and key release on disconnect.

## 4. Operating limits

| Limit | Detail |
|---|---|
| Wi-Fi jitter | Power-save polling, beacon intervals, channel contention and roaming add occasional latency spikes. Disable Wi-Fi power saving on the Pi (`sudo iw dev wlan0 set power_save off`) |
| Latency floor | Serialization, kernel scheduling, Wi-Fi delays and evdev dispatch add a fixed minimum. `offkey` reports round-trip percentiles |
| macOS permissions | Key capture and suppression need Input Monitoring and Accessibility. A rebuilt or unsigned interpreter can lose the grant |
| Windows capture | A hook does not see windows that run as administrator unless `offkey` does too; Ctrl+Alt+Del and Windows+L cannot be forwarded |
| Input privilege | Access to `/dev/uinput` equals physical keyboard access. `offkeyd` runs as the dedicated `offkey` account with a scoped udev rule |
| Layout | Command (macOS) and the Windows key map to Linux Super; macOS ISO and ANSI keyboards differ. The mapping is in [architecture.md](architecture.md#6-key-mapping) |
| Keys without a Linux code | Fn and media keys are not forwarded |
