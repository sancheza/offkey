# offkey usage

Install, configure and operate `offkey` (Mac) and `offkeyd` (Raspberry Pi).

## 1. Prerequisites

| Item | Requirement | Check |
|---|---|---|
| Sender: Mac | macOS on Apple Silicon, Python 3.11+, Git | `python3 --version` |
| Sender: Windows (limited support) | Windows 10 or later, Python 3.11+ from python.org, Git for Windows. The interface uses `windows-curses`, installed by `requirements.txt`. Tested without a physical keyboard so far (see [requirements](requirements.md), P6). | `py --version` |
| Target: Raspberry Pi, standard Raspberry Pi OS install | Raspberry Pi OS Bookworm or later, `sudo` access, internet access | `python3 --version` |
| Target: Raspberry Pi running Batocera | Python 3.11+ (Batocera ships 3.12), root login over SSH | `python3 --version` |
| Network | The sender reaches the Pi on TCP ports 7878 (keys) and 7879 (pairing); both can be changed (section 4, Ports) | `ping <pi host>` |

## 2. Getting started

The Pi runs `offkeyd` as a service. The sender pairs with it once using a 6-digit code; no key file is copied by hand.

### Step 1. Install on the Mac

**Starting Host & Directory:** Mac, the folder that will hold the repo.

```
git clone https://github.com/sancheza/offkey.git
cd offkey
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
.venv/bin/python scripts/offkey.py -v
```

```
offkey 0.1.0
```

> **Windows** (PowerShell). Without Git (verified 2026-12-21 on Windows 11 with Python 3.11):
>
> ```
> cd $env:USERPROFILE
> curl.exe -L -o offkey.zip https://github.com/sancheza/offkey/archive/refs/heads/main.zip
> tar -xf offkey.zip
> Rename-Item offkey-main offkey
> cd offkey
> python -m venv .venv
> .venv\Scripts\python -m pip install -r requirements.txt
> .venv\Scripts\python -m pip install -e .
> .venv\Scripts\python scripts\offkey.py -v
> ```
>
> With Git for Windows, replace the first five lines with `git clone https://github.com/sancheza/offkey.git` and `cd offkey` (Not verified).

### Step 2. Install on the Pi

**Starting Host & Directory:** Pi, any directory.

```
sudo apt update
sudo apt install -y git python3-venv evtest
sudo git clone https://github.com/sancheza/offkey.git /opt/offkey
sudo chown -R "$USER" /opt/offkey
cd /opt/offkey
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
.venv/bin/python scripts/offkeyd.py -v
```

```
offkeyd 0.1.0
```

> **Batocera** (root account; no `apt`; `git` may be absent). Verified 2026-12-21, including installing `spake2`:
>
> ```
> mkdir -p /userdata/system/offkey && cd /userdata/system/offkey
> curl -fsSL https://github.com/sancheza/offkey/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
> python3 -m venv .venv
> .venv/bin/python -m pip install cryptography spake2
> .venv/bin/python -m pip install --no-deps -e .
> .venv/bin/python scripts/offkeyd.py -v
> ```
>
> `/userdata` is a separate ext4 partition; the root filesystem is an overlay.

### Step 3. Start the Pi service

**Starting Host & Directory:** Pi, `/opt/offkey`.

| # | Task | Command |
|---|---|---|
| 1 | Create the service account | `sudo useradd --system --no-create-home --shell /usr/sbin/nologin offkey` |
| 2 | Load `uinput` at boot | `sudo cp systemd/offkey-uinput.conf /etc/modules-load.d/ && sudo modprobe uinput` |
| 3 | Grant device access | `sudo cp systemd/99-offkey-uinput.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger` |
| 4 | Install the configuration | `sudo install -d -o offkey -g offkey -m 750 /etc/offkey && sudo cp config/offkeyd.toml /etc/offkey/` |
| 5 | Start the service | `sudo cp systemd/offkeyd.service /etc/systemd/system/ && sudo systemctl enable --now offkeyd` |

Confirm:

```
systemctl is-active offkeyd
```

```
active
```

The service runs before pairing and refuses every sender until a key exists. If the state is `failed`, read the reason with `journalctl -u offkeyd -n 20`.

> [!WARNING]
> Keep ports 7878 and 7879 on the home network; do not forward them from the internet. The threat model assumes a local network ([SECURITY.md](../SECURITY.md)).

> [!NOTE]
> Disable Wi-Fi power saving to reduce latency spikes: `sudo iw dev wlan0 set power_save off`.

> **Batocera** has no `systemctl`, `apt`, `useradd` or udev setup; the daemon runs as root and starts through `batocera-services`. Stop any foreground `offkeyd` first (Control+C), then run these as root. Verified 2026-12-21 (install, enable, start, status, restart, stop, start at boot).
>
> | # | Task | Command |
> |---|---|---|
> | 1 | Create the folders | `mkdir -p /userdata/system/offkey-config /userdata/system/services` |
> | 2 | Install the service script | `cp /userdata/system/offkey/batocera/offkeyd /userdata/system/services/offkeyd && chmod +x /userdata/system/services/offkeyd` |
> | 3 | Enable and start | `batocera-services enable offkeyd && batocera-services start offkeyd` |
> | 4 | Confirm | `/userdata/system/services/offkeyd status` |
>
> Expected output of the confirm step: `offkeyd is running`; after `batocera-services stop offkeyd` it prints `offkeyd is stopped`. The log is `/userdata/system/logs/offkeyd.log`; the service names are listed by `batocera-services list user`.
>
> To test in the foreground instead (verified 2026-12-21), run `cd /userdata/system/offkey && .venv/bin/python scripts/offkeyd.py --psk-file /userdata/system/offkey-config/psk`. Expected output: `INFO listening on 0.0.0.0:7878`.

### Step 4. Pair the sender with the Pi

Pairing agrees on the key from a 6-digit code. The Pi accepts 3 wrong codes and closes the window after 2 minutes.

**Starting Host & Directory:** Pi, any directory (run this first).

```
sudo -u offkey /opt/offkey/.venv/bin/python /opt/offkey/scripts/offkeyd.py --pair --psk-file /etc/offkey/psk
```

```
Pairing code: 123456
Enter it on the other computer within 120 seconds (port 7879).
```

(Format; the code differs each time.) **Starting Host & Directory:** Mac, `offkey/`.

```
.venv/bin/python scripts/offkey.py --pair --host <pi host>
```

```
Enter the 6-digit code shown on the Pi: 123456
Paired. Key saved to /Users/<you>/.config/offkey/psk
Settings saved to /Users/<you>/.config/offkey/offkey.toml
Start the sender with: offkey.py
```

The Pi prints `paired with <Mac address>; key written to /etc/offkey/psk`.

> **Batocera** (verified 2026-12-21): run `cd /userdata/system/offkey && .venv/bin/python scripts/offkeyd.py --pair --psk-file /userdata/system/offkey-config/psk` as the first command (root). The running service picks up the new key without a restart.

> **Windows** (verified 2026-12-21): `.venv\Scripts\python scripts\offkey.py --pair --host <pi host>`. The key and settings are saved under `%APPDATA%\offkey`.

> **Without pairing** (scripted setups): create a key with `offkey.py --init-key <path>`, copy it to the Pi (mode 600) as the file named by `psk_file`, and pass `--psk-file` to the sender.

### Step 5. Grant macOS permissions

Add the terminal (or app) that runs `offkey` to **System Settings > Privacy & Security > Input Monitoring** and **Accessibility**. Restart `offkey` afterwards.

> **Windows**: no permission is needed (verified 2026-12-21 that the hook installs from a normal session). Run `offkey` in a normal desktop terminal. A hook does not see keys typed into windows that run as administrator; to forward those, start the terminal with **Run as administrator**.

### Step 6. Run the sender

**Starting Host & Directory:** Mac, `offkey/`.

```
.venv/bin/python scripts/offkey.py
```

The sender opens a full-screen interface:

```
offkey 0.1.0

Pi        <pi host>:7878  connected
State     DISARMED  keys stay on this computer
Latency   waiting for samples
...
Log
12:00:00 INFO:    connected to <pi host>:7878
12:00:00 INFO:    ready: press the toggle chord to arm
```

(Format; abbreviated.) If no settings exist, `offkey.py` asks for the Pi address and the pairing code first, so Step 4 on the Mac side can also happen here.

The sender reads `~/.config/offkey/offkey.toml`, which pairing created. Use `--config <file>` for another file, or `--host <pi host> --psk-file <file>` to run without one.

> **Windows** (connection verified 2026-12-21; the full-screen interface and the physical keyboard are Not verified): `.venv\Scripts\python scripts\offkey.py`

### Step 7. Verify on the Pi

**Starting Host & Directory:** Pi, any directory.

```
sudo evtest
```

Select `offkeyd virtual keyboard`. Press Control+Option+Command+K on the Mac, then type. Each key shows `value 1` (press) and `value 0` (release).

> **Batocera:** press Control+Option+Command+K on the Mac, then use the arrow keys and Enter. The selection in the on-screen menu moves on the Batocera display. Press the chord again to return the keyboard to the Mac.

## 3. Daily use

The interface shows the Pi address and connection, the state (DISARMED, ARMED, PAUSED), round-trip latency and a log. The interface receives keys only while disarmed or paused; while armed they go to the Pi.

| Key (default) | Effect |
|---|---|
| Control+Option+Command+K | Arm or disarm forwarding |
| Control+Option+Command+Esc | Disarm and release every key on the Pi |
| Tap Right Option (while armed) | Switch between Armed (keys go to the Pi) and Paused (keys stay on the Mac) |

On Windows, "Command" is the Windows key and "Option" is Alt, so the default toggle chord is Control+Alt+Windows+K. Windows reserves Ctrl+Alt+Del and Windows+L; they cannot be forwarded.

A tap is a press and release with no other key between. Right Option held with another key is an ordinary modifier. The latch key is set in `offkey.toml` (section 4).

| Status line | Meaning |
|---|---|
| `ARMED: keyboard forwarded to the Pi` | Keys go to the Pi and are hidden from the Mac |
| `PAUSED: keyboard is local; tap the latch key to send to the Pi` | Armed, with keys on the Mac until the next tap |
| `DISARMED: keyboard is local` | Keys stay on the Mac |
| `DISARMED: connection lost` | The link dropped; `offkey` reconnects and stays disarmed |
| `not connected; cannot arm` | No session to the Pi |

Quit with `q` or Control+C (disarmed or paused); `offkey` disarms and releases the Pi's keys. Plain log lines are printed instead of the interface with `--plain`, or automatically when the output is not a terminal (for example when started from a script).

### 3.1 Measuring latency

The interface shows the 50th, 95th and 99th percentile round-trip time of the heartbeat frames. With `--plain`, `offkey` logs the same figures every `--stats-interval` seconds and on exit:

```
INFO:    rtt ms: {'count': 60, 'p50_ms': 3.1, 'p95_ms': 8.4, 'p99_ms': 14.0, 'max_ms': 21.3}
```

(Format; values depend on the network.) One-way latency is about half of a round trip.

## 4. Configuration

Command-line flags override the file.

**`offkey.toml` (Mac)**

| Section | Key | Default | Meaning |
|---|---|---|---|
| `target` | `host` | none (required) | Pi host name or address |
| `target` | `port` | `7878` | `offkeyd` port |
| `security` | `psk_file` | none (required) | Key file path |
| `keys` | `toggle` | `["ctrl","alt","meta","k"]` | Arm/disarm chord |
| `keys` | `panic` | `["ctrl","alt","meta","esc"]` | Disarm-and-release chord |
| `keys` | `latch` | `"rightalt"` | Key whose tap switches between Armed and Paused; `"none"` turns the feature off |
| `timing` | `heartbeat_s` | `1.0` | Seconds between heartbeats |

**Ports.** Both ports are configurable. The sender and the Pi must use the same key port.

| Port | Default | Used for | Pi setting | Sender setting |
|---|---|---|---|---|
| Keys | 7878 | Encrypted key traffic | `server.port`, `--port` | `target.port`, `--port` |
| Pairing | 7879 | Pairing only; open while `offkeyd.py --pair` runs | `server.pair_port`, `--pair-port` | `--pair-port` (no config key) |

The Batocera service script (`batocera/offkeyd`) starts `offkeyd` with the default key port; to change it, add `--port <number>` to the command in that script.

**Latch key options.** The latch key is never sent to the Pi, so choose a key you do not need there. Any single key name from `core/keymap.py` is accepted; `alt`, `ctrl`, `shift` and `meta` (either side) are not, because they match two keys.

| Value | Key | Notes |
|---|---|---|
| `rightalt` (default) | Right Option | Held with another key it stays a modifier. Not verified on a real keyboard. |
| `rightmeta` | Right Command | Same behavior as Right Option. |
| `rightctrl` | Right Control | Not on most Mac laptops. |
| `capslock` | Caps Lock | macOS reports one event per press, so each press is a tap. Not verified whether the Mac's own Caps Lock state stays unchanged. |
| `f1`–`f12` | Function keys | On a Mac laptop the top row sends brightness and volume controls by default; not verified that the sender sees them as function keys. |
| `f13`–`f20` | Extended-keyboard function keys | Only on keyboards that have them. |
| `esc`, `tab`, `grave` | Escape, Tab, backtick | Needed on the Pi; not recommended. |
| `none` | | Turns the latch off. |

Chord names: `ctrl`, `shift`, `alt`, `meta` (either side), or a key from `core/keymap.py` (`k`, `esc`, `f12`, `leftctrl`).

**`offkeyd.toml` (Pi)**

| Section | Key | Default | Meaning |
|---|---|---|---|
| `server` | `listen` | `0.0.0.0` | Bind address |
| `server` | `port` | `7878` | TCP port |
| `server` | `pair_port` | `7879` | TCP port used while pairing |
| `server` | `timeout_s` | `3.0` | Silence before held keys are released |
| `server` | `device_name` | `offkeyd virtual keyboard` | Virtual keyboard name |
| `security` | `psk_file` | none (required) | Key file path |

## 5. Command line

| Program | Flag | Meaning |
|---|---|---|
| both | `-h`, `-v` | Help, version |
| both | `--config`, `--port`, `--psk-file`, `--log-level` | Configuration overrides and log level |
| `offkey` | `--host` | Pi address |
| `offkey` | `--pair`, `--pair-port` | Pair with the Pi using the 6-digit code; pairing port |
| `offkey` | `--plain` | Print log lines instead of the full-screen interface |
| `offkey` | `--init-key PATH`, `--dry-run` | Create a key file; preview |
| `offkey` | `--stats-interval N` | Seconds between latency summaries (default 60, 0 disables) |
| `offkeyd` | `--listen`, `--timeout` | Bind address; silence timeout |
| `offkeyd` | `--pair`, `--pair-port` | Show a 6-digit code and wait for one pairing; pairing port |

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Cannot create the keyboard event tap` | Missing Input Monitoring or Accessibility grant | Step 5; restart `offkey` |
| `Windows refused the keyboard hook` | The hook could not be installed | Start `offkey` from a normal desktop terminal, not a service or SSH session |
| `cannot open /dev/uinput` | Module not loaded or no device access | Step 4, tasks 2–3; run as user `offkey` |
| `connect ... failed` repeating | Pi unreachable, wrong port, or different key | `systemctl status offkeyd`; compare the key files |
| `... is readable by others` | Key file permissions | `chmod 600 <file>` |
| `the code was wrong or the pairing window has closed` | Wrong digits, 3 wrong codes, or 2 minutes passed | Run `offkeyd.py --pair` on the Pi again and enter the new code |
| `cannot reach <pi host>:7879` | `--pair` not running on the Pi, or port 7879 blocked | Start `offkeyd.py --pair` first |
| `no usable key ... pair with offkeyd.py --pair` in the daemon log | The Pi has no key file yet | Step 4 |
| `not connected; cannot arm` | No session | Wait for the `connected` line |
| A key does nothing while armed | Paused state | Tap the latch key; the status line shows `ARMED` |
