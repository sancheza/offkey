# offkey usage

Install, configure and operate `offkey` (Mac) and `offkeyd` (Raspberry Pi).

## 1. Prerequisites

| Item | Requirement | Check |
|---|---|---|
| 💻 Sender: Mac | macOS on Apple Silicon, Python 3.11+, Git | `python3 --version` |
| 🖥️ Sender: Windows (limited support) | Windows 10 or later, Python 3.11+ from python.org. The interface uses `windows-curses`, installed by `requirements.txt`. Not tested with a physical keyboard so far (see [requirements](requirements.md), P6). Steps: [Windows guide](#guide-windows). | `py --version` |
| <img src="images/target-raspberry-pi.svg" width="18" height="18" alt="Raspberry Pi"> Target: Raspberry Pi, standard Raspberry Pi OS install | Raspberry Pi OS Bookworm or later, `sudo` access, internet access | `python3 --version` |
| 🎮 Target: Raspberry Pi running Batocera | Python 3.11+ (Batocera ships 3.12), root login over SSH. Steps: [Batocera guide](#guide-batocera). | `python3 --version` |
| Network | The sender reaches the Pi on TCP ports 7878 (keys) and 7879 (pairing); both can be changed (section 4, Ports) | `ping <pi host>` |

## 2. Getting started

The target runs `offkeyd` as a service. The sender pairs with it once using a 6-digit code; no key file is copied by hand.

> [!NOTE]
> **How to use this guide.** The steps are written for a 💻 Mac sender and a <img src="images/target-raspberry-pi.svg" width="18" height="18" alt="Raspberry Pi"> Raspberry Pi with a standard Raspberry Pi OS install. For anything else, jump to your platform guide when a step says so, then return to the step. The guides are at the end of this section.
>
> | At | 🖥️ Windows sender | 🎮 Batocera target |
> |---|---|---|
> | Step 1 | [Windows guide, Part 1](#guide-windows-1) | |
> | Step 2 | | [Batocera guide, Part 1](#guide-batocera-1) |
> | Step 3 | | [Batocera guide, Part 2](#guide-batocera-2) |
> | Step 4, target side | | [Batocera guide, Part 3](#guide-batocera-3) |
> | Step 4, sender side | [Windows guide, Part 2](#guide-windows-2) | |
> | Step 5 | Not needed | |
> | Step 6 | [Windows guide, Part 3](#guide-windows-3) | |
> | Step 7 | | [Batocera guide, Part 4](#guide-batocera-4) |
>
> Every guide part ends with a **Return** link. The browser Back button also works, and the outline button at the top right of this page lists every step and guide.

<a id="step-1"></a>

### Step 1. Install on the sender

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

> **🖥️ Windows sender?** Do [Windows guide, Part 1](#guide-windows-1) instead of the commands above.

<a id="step-2"></a>

### Step 2. Install on the target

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

> **🎮 Batocera target?** Do [Batocera guide, Part 1](#guide-batocera-1) instead of the commands above.

<a id="step-3"></a>

### Step 3. Start the service on the target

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

> **🎮 Batocera target?** There is no `systemctl` on Batocera. Do [Batocera guide, Part 2](#guide-batocera-2) instead of the steps above.

<a id="step-4"></a>

### Step 4. Pair the sender with the target

Pairing agrees on the key from a 6-digit code. The target accepts 3 wrong codes and closes the window after 2 minutes.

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

> **🎮 Batocera target?** Run the target-side command from [Batocera guide, Part 3](#guide-batocera-3), then the sender command above.

> **🖥️ Windows sender?** Run the sender command from [Windows guide, Part 2](#guide-windows-2).

> **Without pairing** (scripted setups): create a key with `offkey.py --init-key <path>`, copy it to the target (mode 600) as the file named by `psk_file`, and pass `--psk-file` to the sender.

<a id="step-5"></a>

### Step 5. Grant macOS permissions

Add the terminal (or app) that runs `offkey` to **System Settings > Privacy & Security > Input Monitoring** and **Accessibility**. Restart `offkey` afterwards.

> **🖥️ Windows sender?** No permission is needed. Skip to Step 6.

<a id="step-6"></a>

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

(Format; abbreviated.) If no settings exist, `offkey.py` asks for the Pi address and the pairing code first, so the sender side of Step 4 can also happen here.

The sender reads `~/.config/offkey/offkey.toml`, which pairing created. Use `--config <file>` for another file, or `--host <pi host> --psk-file <file>` to run without one.

> **🖥️ Windows sender?** Do [Windows guide, Part 3](#guide-windows-3).

<a id="step-7"></a>

### Step 7. Verify on the target

**Starting Host & Directory:** Pi, any directory.

```
sudo evtest
```

Select `offkeyd virtual keyboard`. Press Control+Option+Command+K on the Mac, then type. Each key shows `value 1` (press) and `value 0` (release).

> **🎮 Batocera target?** Do [Batocera guide, Part 4](#guide-batocera-4).

<a id="platform-guides"></a>

### Platform guides

Each guide lists only what differs from the steps above. A guide's heading stays visible; its steps can be collapsed.

<a id="guide-windows"></a>

#### 🖥️ Platform guide: Windows sender

**Status:** limited support. Install, pairing, the connection and the keyboard hook (with injected keys) are verified 2026-12-21 on Windows 11 with Python 3.11. Not verified: the physical keyboard, the full-screen interface, windows that run as administrator.

<details open>
<summary>Windows sender steps (click to collapse)</summary>

| What differs | On Windows |
|---|---|
| Shell | PowerShell |
| Key and settings location | `%APPDATA%\offkey` |
| Permissions | None. To forward keys typed into windows that run as administrator, start the terminal with **Run as administrator** |
| Toggle chord | Control+Alt+Windows+K (the Windows key is "Command") |
| Reserved keys | Ctrl+Alt+Del and Windows+L cannot be forwarded |

<a id="guide-windows-1"></a>

**Part 1. Install** (replaces the commands in Step 1). Without Git (verified):

```
cd $env:USERPROFILE
curl.exe -L -o offkey.zip https://github.com/sancheza/offkey/archive/refs/heads/main.zip
tar -xf offkey.zip
Rename-Item offkey-main offkey
cd offkey
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python scripts\offkey.py -v
```

With Git for Windows, replace the first five lines with `git clone https://github.com/sancheza/offkey.git` and `cd offkey` (Not verified).

[↩ Return to Step 2](#step-2)

<a id="guide-windows-2"></a>

**Part 2. Pair** (the sender command in Step 4; verified):

```
.venv\Scripts\python scripts\offkey.py --pair --host <pi host>
```

The key and settings are saved under `%APPDATA%\offkey`.

[↩ Return to Step 4](#step-4), then continue at Step 6.

<a id="guide-windows-3"></a>

**Part 3. Run** (replaces the command in Step 6; connection verified):

```
.venv\Scripts\python scripts\offkey.py
```

[↩ Return to Step 6](#step-6), then continue at Step 7.

</details>

<a id="guide-batocera"></a>

#### 🎮 Platform guide: Batocera

**Status:** verified 2026-12-21, including start at boot after a reboot. The target runs as root, has no `apt`, `systemctl` or `git`, and keeps its files under `/userdata` (a separate ext4 partition; the root filesystem is an overlay).

<details open>
<summary>Batocera target steps (click to collapse)</summary>

| What differs | On Batocera |
|---|---|
| Account | root; no service account, udev rule or module file |
| Packages | No `apt`; `git` may be absent, so the code is downloaded with `curl` |
| Service manager | `batocera-services`, not `systemctl` |
| Install folder | `/userdata/system/offkey` |
| Pairing key file | `/userdata/system/offkey-config/psk` |

<a id="guide-batocera-1"></a>

**Part 1. Install** (replaces the commands in Step 2):

```
mkdir -p /userdata/system/offkey && cd /userdata/system/offkey
curl -fsSL https://github.com/sancheza/offkey/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
python3 -m venv .venv
.venv/bin/python -m pip install cryptography spake2
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python scripts/offkeyd.py -v
```

[↩ Return to Step 2](#step-2), then continue at Part 2 (Step 3).

<a id="guide-batocera-2"></a>

**Part 2. Start the service** (replaces Step 3). Stop any foreground `offkeyd` first (Control+C), then run these as root:

| # | Task | Command |
|---|---|---|
| 1 | Create the folders | `mkdir -p /userdata/system/offkey-config /userdata/system/services` |
| 2 | Install the service script | `cp /userdata/system/offkey/batocera/offkeyd /userdata/system/services/offkeyd && chmod +x /userdata/system/services/offkeyd` |
| 3 | Enable and start | `batocera-services enable offkeyd && batocera-services start offkeyd` |
| 4 | Confirm | `/userdata/system/services/offkeyd status` |

Expected output of the confirm step: `offkeyd is running`; after `batocera-services stop offkeyd` it prints `offkeyd is stopped`. The log is `/userdata/system/logs/offkeyd.log`; `batocera-services list user` lists the service names.

<details>
<summary>Test in the foreground instead</summary>

```
cd /userdata/system/offkey && .venv/bin/python scripts/offkeyd.py --psk-file /userdata/system/offkey-config/psk
```

Expected output: `INFO:    listening on 0.0.0.0:7878`

</details>

[↩ Return to Step 3](#step-3), then continue at Step 4.

<a id="guide-batocera-3"></a>

**Part 3. Pair** (the target-side command in Step 4; run it first):

```
cd /userdata/system/offkey && .venv/bin/python scripts/offkeyd.py --pair --psk-file /userdata/system/offkey-config/psk
```

The running service picks up the new key without a restart.

[↩ Return to Step 4](#step-4) for the sender command.

<a id="guide-batocera-4"></a>

**Part 4. Verify** (replaces Step 7): press Control+Option+Command+K on the sender, then use the arrow keys and Enter. The selection in the on-screen menu moves on the Batocera display. Press the chord again to return the keyboard to the sender.

[↩ Return to Step 7](#step-7)

</details>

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
| `cannot open /dev/uinput` | Module not loaded or no device access | Step 3, tasks 2–3; run as user `offkey` |
| `systemctl: command not found` | The target is not Raspberry Pi OS (for example Batocera) | Use your [platform guide](#platform-guides) |
| `connect ... failed` repeating | Pi unreachable, wrong port, or different key | `systemctl status offkeyd`; compare the key files |
| `... is readable by others` | Key file permissions | `chmod 600 <file>` |
| `the code was wrong or the pairing window has closed` | Wrong digits, 3 wrong codes, or 2 minutes passed | Run `offkeyd.py --pair` on the Pi again and enter the new code |
| `cannot reach <pi host>:7879` | `--pair` not running on the Pi, or port 7879 blocked | Start `offkeyd.py --pair` first |
| `no usable key ... pair with offkeyd.py --pair` in the daemon log | The Pi has no key file yet | Step 4 |
| `not connected; cannot arm` | No session | Wait for the `connected` line |
| A key does nothing while armed | Paused state | Tap the latch key; the status line shows `ARMED` |
