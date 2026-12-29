# offkey usage

Install, configure and operate `offkey` (Mac or Windows) and `offkeyd` (Raspberry Pi). A Chromecast with Google TV needs no `offkeyd` (section 2, Part 3).

## 1. Prerequisites

| Item | Requirement | Check |
|---|---|---|
| 💻 Sender: Mac | macOS on Apple Silicon, Python 3.11+, Git | `python3 --version` |
| 🖥️ Sender: Windows (limited support) | Windows 10 or later, Python 3.11+ from python.org. The interface uses `windows-curses`, installed by `requirements.txt`. Not tested with a physical keyboard so far (see [requirements](requirements.md), P6). Steps: the 🖥️ Windows blocks in Part 2. | `py --version` |
| <img src="images/target-raspberry-pi.svg" width="18" height="18" alt="Raspberry Pi"> Target: Raspberry Pi, standard Raspberry Pi OS install | Raspberry Pi OS Bookworm or later, `sudo` access, internet access | `python3 --version` |
| 🎮 Target: Raspberry Pi running Batocera | Python 3.11+ (Batocera ships 3.12 or later; 3.14 on Batocera 44), root login over SSH. Steps: the 🎮 Batocera block in Part 1. | `python3 --version` |
| 🔗 Target: Steam Link (hardware, discontinued) | Root login over SSH, enabled once through a USB file; no package manager, no on-device Python or compiler. A build machine (macOS on Apple Silicon) with `zig`, `llvm-readelf` and `python@3.11` cross-builds the runtime. Steps: the 🔗 Steam Link block in Part 1. | `uname -a` on the Steam Link |
| 📺 Target: Chromecast with Google TV | On the same network as the sender; nothing to install. Steps: Part 2, Step 3, then Part 3. | none |
| Network | The sender reaches the Pi on TCP ports 7878 (keys) and 7879 (pairing); both can be changed (section 4, Ports) | `ping <pi host>` |

## 2. Getting started

The target runs `offkeyd` as a service. The sender pairs with it once using a 6-digit code; no key file is copied by hand.

> [!NOTE]
> **How to use this guide.** Do Part 1 on the target, then Part 2 on your computer. Once installed, you never type the `.venv` path: `./offkey` and `./offkeyd` (`.\offkey.cmd` and `.\offkeyd.cmd` on Windows) run the right Python for you. In Part 1, open the block for your target and follow it from top to bottom. In Part 2, steps are written for a 💻 Mac; a 🖥️ **Windows** block inside a step replaces that step's commands on Windows.

### Part 1. Set up the target

For Raspberry Pi OS (Bookworm or later) and Batocera, one command installs `offkeyd`, starts it, pairs and saves the target. Do Step 3 first, then:

**Starting Host & Directory:** your computer, `offkey/`.

```
./offkey --install <target host>
```

```
Installed and paired. Start it with: ./offkey <name>
To pair another computer, run on it: ./offkey --pair --host <target host>
It shows how to get a code from the target.
```

(Last lines; the install log precedes them.) Then continue at Step 5.

| To | Add |
|---|---|
| Log in as another account than `root` (needed on Raspberry Pi OS; it needs `sudo`) | `--ssh-user <account>` |
| Use a particular private key | `--ssh-key <file>` |
| Choose the saved name | `--name <name>` |
| See what would run | `--dry-run` |

> [!NOTE]
> Running it again repairs or refreshes the install. A working pairing is kept. Pairing a second computer this way replaces the target's key, so the first one must pair again.

To install by hand instead, or for a Steam Link, open the block that matches your target.

<details open>
<summary><b><img src="images/target-raspberry-pi.svg" width="18" height="18" alt=""> Raspberry Pi OS</b> (standard install)</summary>

#### Step 1. Install on the target

**Starting Host & Directory:** Pi, any directory.

```
sudo apt update
sudo apt install -y git python3-venv evtest
sudo git clone https://github.com/sancheza/offkey.git /opt/offkey
sudo chown -R "$USER" /opt/offkey
cd /opt/offkey
python3 scripts/ensure_env.py --repo .
./offkeyd -v
```

```
environment created
offkeyd 0.2.0
```

(Last two lines.)

#### Step 2. Start the service on the target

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

Before every start the unit runs `scripts/ensure_env.py`, which rebuilds `/opt/offkey/.venv` when an operating system update has replaced the system Python (Not verified on Raspberry Pi OS). A rebuild needs the network and retries for up to 10 minutes.

</details>

<details>
<summary><b>🎮 Batocera</b> (click to open; verified 2026-12-21, including start at boot)</summary>

Batocera runs everything as root, has no `apt`, `systemctl` or `git`, and keeps its files under `/userdata` (a separate ext4 partition; the root filesystem is an overlay). Run these commands over SSH as `root`.

#### Step 1. Install on the target

**Starting Host & Directory:** Batocera, any directory.

```
mkdir -p /userdata/system/offkey && cd /userdata/system/offkey
curl -fsSL https://github.com/sancheza/offkey/archive/refs/heads/main.tar.gz | tar xz --strip-components=1
python3 scripts/ensure_env.py --repo .
./offkeyd -v
```

```
environment created
offkeyd 0.2.0
```

(Last two lines.)

#### Step 2. Start the service on the target

**Starting Host & Directory:** Batocera, any directory. Stop any foreground `offkeyd` first (Control+C).

| # | Task | Command |
|---|---|---|
| 1 | Create the folders | `mkdir -p /userdata/system/offkey-config /userdata/system/services` |
| 2 | Install the service script | `cp /userdata/system/offkey/batocera/offkeyd /userdata/system/services/offkeyd && chmod +x /userdata/system/services/offkeyd` |
| 3 | Enable and start | `batocera-services enable offkeyd && batocera-services start offkeyd` |
| 4 | Confirm | `/userdata/system/services/offkeyd status` |

Expected output of the confirm step:

```
offkeyd is running
```

After `batocera-services stop offkeyd` it prints `offkeyd is stopped`. The service script runs `scripts/ensure_env.py` on every start: when a Batocera update has replaced the system Python and `.venv` no longer works, it rebuilds `.venv` in the background (about 20 seconds with a network; verified 2026-12-21) and then starts `offkeyd`. The status reads `offkeyd is running` while the rebuild runs; the log shows its progress. The log is `/userdata/system/logs/offkeyd.log`; `batocera-services list user` lists the service names.

To run in the foreground instead of as a service: `/userdata/system/offkey/offkeyd --psk-file /userdata/system/offkey-config/psk`. Expected output: `INFO:    listening on 0.0.0.0:7878`.

</details>

<details>
<summary><b>🔗 Steam Link</b> (hardware, discontinued; click to open; verified 2026-12-23)</summary>

The Steam Link has no package manager, no on-device Python and no compiler. A build machine cross-compiles a static Python interpreter and packages it with `offkeyd`; the Steam Link only unpacks and runs it. `--pair` cannot run on the Steam Link itself ([ADR 0011](adr/0011-steam-link-target.md)): a key file is copied to both sides instead of pairing interactively.

#### Step 1. Enable SSH and log in to the target

**Starting Host & Directory:** any computer, any directory.

| # | Task | How |
|---|---|---|
| 1 | Create the enable file | On a FAT32 USB drive, create an empty file at `/steamlink/config/system/enable_ssh.txt` |
| 2 | Apply it | Plug the drive into the Steam Link and power-cycle it |
| 3 | Log in | `ssh root@<steam link host>` — default password `steamlink123` |
| 4 | Change the password | `passwd` |

SSH stays enabled until the next factory reset.

> [!NOTE]
> The root filesystem is read-only; only `/mnt/scratch` and `/mnt/config` (and `/etc`, `/var` and `/usr/local` through an overlay) are writable. The runtime is unpacked under `/mnt/scratch`.

#### Step 2. Build the runtime

**Starting Host & Directory:** a macOS (Apple Silicon) build machine, the `offkey` repository.

```
brew install zig llvm python@3.11
python3 scripts/build_steamlink_runtime.py
```

```
Bundle ready: dist/steamlink.tar.gz
```

The build cross-compiles a statically linked CPython 3.11 for `arm-linux-musleabihf` with Zig as the C compiler (no separate cross toolchain needed) and packages it with `offkeyd` and its dependencies. It needs no network access to the Steam Link itself; `--output-dir` and `--build-dir` change where it writes, and `--dry-run` prints the steps without building.

#### Step 3. Install on the target

**Starting Host & Directory:** build machine, then the target.

```
scp dist/steamlink.tar.gz root@<steam link host>:/mnt/scratch/offkeyd-steamlink.tar.gz
ssh root@<steam link host>
cd /mnt/scratch && tar xzf offkeyd-steamlink.tar.gz && cd steamlink
export PYTHONHOME=/mnt/scratch/steamlink PYTHONPATH=/mnt/scratch/steamlink/Lib:/mnt/scratch/steamlink
./python.exe --version
```

```
Python 3.11.11
```

#### Step 4. Create a key and start the target

**Starting Host & Directory:** build machine for the first command, then the target.

Pairing cannot run on the Steam Link, so create a key directly and copy it to both sides:

```
./offkey --init-key /tmp/steamlink.psk
scp /tmp/steamlink.psk root@<steam link host>:/mnt/scratch/steamlink_psk.hex
ssh root@<steam link host> chmod 600 /mnt/scratch/steamlink_psk.hex
```

On the target (same session as Step 3, environment already exported):

```
./python.exe scripts/offkeyd.py --psk-file /mnt/scratch/steamlink_psk.hex
```

```
INFO:    listening on 0.0.0.0:7878
```

On the sender, point `offkey` at the same key file and the target's host instead of pairing:

```
./offkey --host <steam link host> --psk-file /tmp/steamlink.psk
```

> [!WARNING]
> `offkeyd` does not survive a reboot: no `systemd` or `batocera-services` equivalent has been found on this device yet, so it is started by hand over SSH each session (Step 4's last command).

> [!NOTE]
> The device's Wi-Fi radio ships with power management on, adding tens of milliseconds of latency. Disable it each session: `iwconfig mlan0 power off` (this device has `iwconfig`, not `iw`).

#### Step 5. Verify

There is no `evtest` on this device. Arm the sender (Control+Option+Command+K) and navigate the Steam Link's own on-screen menu with the arrow keys; the selection should move once per key press.

</details>

> [!WARNING]
> Keep ports 7878 and 7879 on the home network; do not forward them from the internet. The threat model assumes a local network ([SECURITY.md](../SECURITY.md)).

> [!NOTE]
> On Raspberry Pi OS, disable Wi-Fi power saving to reduce latency spikes: `sudo iw dev wlan0 set power_save off`.

### Part 2. Set up the sender

#### Step 3. Install on the sender

**Starting Host & Directory:** Sender, the folder that will hold the repo.

```
git clone https://github.com/sancheza/offkey.git
cd offkey
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
./offkey -v
```

```
offkey 0.2.0
```

> **🖥️ Windows** (PowerShell; limited support). Without Git (verified 2026-12-21 on Windows 11 with Python 3.11):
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
> .\offkey.cmd -v
> ```
>
> With Git for Windows, replace the first five lines with `git clone https://github.com/sancheza/offkey.git` and `cd offkey` (Not verified).

#### Step 4. Pair the sender with the target

Pairing agrees on the key from a 6-digit code. The target accepts 3 wrong codes and closes the window after 2 minutes. Run the target command first.

**On the target:**

| Target | Command |
|---|---|
| Raspberry Pi OS | `sudo -u offkey /opt/offkey/offkeyd --pair --psk-file /etc/offkey/psk` |
| 🎮 Batocera (verified 2026-12-21) | `/userdata/system/offkey/offkeyd --pair --psk-file /userdata/system/offkey-config/psk` |

```
Pairing code: 123456
Enter it on the other computer within 120 seconds (port 7879).
```

(Format; the code differs each time.) The running service picks up the new key without a restart.

**On the sender** (`offkey/`):

```
./offkey --pair --host <target host>
```

Don't know the target's address? Run `./offkey --scan` instead: it lists the targets running `offkeyd` on your network, you pick one, and it offers to pair (section 3, Finding a target).

```
Enter the 6-digit code shown on the Pi: 123456
Name for this device (Enter for <name>):
Paired. Key saved to /Users/<you>/.config/offkey/keys/<name>.psk
Saved as <name>. Start it with: ./offkey <name>
```

The target prints `paired with <sender address>; key written to <key file>`.

> **🖥️ Windows** (verified 2026-12-21): `.\offkey.cmd --pair --host <target host>`. The key and settings are saved under `%APPDATA%\offkey`.

> **Without pairing** (scripted setups): create a key with `offkey.py --init-key <path>`, copy it to the target (mode 600) as the file named by `psk_file`, and pass `--psk-file` to the sender.

#### Step 5. Grant macOS permissions

Add the terminal (or app) that runs `offkey` to **System Settings > Privacy & Security > Input Monitoring** and **Accessibility**. Restart `offkey` afterwards.

> **🖥️ Windows:** no permission is needed (verified 2026-12-21 that the hook installs from a normal session). Run `offkey` in a normal desktop terminal. A hook does not see keys typed into windows that run as administrator; to forward those, start the terminal with **Run as administrator**.

#### Step 6. Run the sender

**Starting Host & Directory:** Sender, `offkey/`.

```
./offkey
```

The sender opens a full-screen interface:

```
offkey 0.2.0    ? help

Pi        <target host>:7878  connected
State     DISARMED  keys stay on this computer
Latency   waiting for samples
...
Log
12:00:00 INFO:    connecting to <target host>
12:00:00 INFO:    connected to <target host>:7878
```

(Format; abbreviated.) If no settings exist, `offkey.py` offers to scan the network for targets (or you type an address) and asks for the pairing code, so Step 4 can also happen here.

The sender uses the default saved device, and reads other settings from `~/.config/offkey/offkey.toml` if it exists. Use `--config <file>` for another file, or `--host <target host> --psk-file <file>` to run without one.

> **🖥️ Windows** (connection verified 2026-12-21; the full-screen interface and the physical keyboard are Not verified): `.\offkey.cmd`.

#### Step 7. Verify

Press Control+Option+Command+K on the sender to arm, then type.

| Target | How to check |
|---|---|
| Raspberry Pi OS | On the Pi run `sudo evtest`, select `offkeyd virtual keyboard`. Each key shows `value 1` (press) and `value 0` (release). |
| 🎮 Batocera | Use the arrow keys and Enter; the selection in the on-screen menu moves on the Batocera display. |
| 🔗 Steam Link | Use the arrow keys; the selection in the on-screen menu moves on the Steam Link display. |

Press the chord again to return the keyboard to the sender.

### Part 3. Chromecast with Google TV

No `offkeyd` and no Part 1: do Step 3 and Step 5, then pair and run.

**Starting Host & Directory:** Sender, `offkey/`. Turn the TV on and select the Chromecast's input.

```
./offkey --pair --host <chromecast host>
```

```
The TV will show a 6-character code. Turn it on and select the Chromecast's input.
Enter the code shown on the TV: <code>
Paired.
```

Run:

```
./offkey --host <chromecast host>
```

```
Chromecast <chromecast host>:6466  connected
```

(Format; abbreviated.) `--host` is not needed when the Chromecast is the saved target. Arm with Control+Option+Command+K.

| You press | The Chromecast gets |
|---|---|
| Letters, digits, punctuation, space | The character as text (US layout). Needs a text box on screen |
| Arrows, Enter, Tab, Page Up, Page Down, Home | The same key |
| Delete, Forward Delete | Delete, forward delete |
| Esc | Back |
| Control, Option or Command with a key | Nothing |
| Caps Lock, function keys | Nothing |

> [!NOTE]
> Text goes to standard Android text boxes, such as Google TV search. An app that draws its own keyboard, such as YouTube, may ignore it.

## 3. Daily use

The interface shows the target address and connection, the state (DISARMED, ARMED, PAUSED), the heartbeat round trip, the keystroke round trip and a log. The interface receives keys only while disarmed or paused; while armed they go to the Pi.

| Key (default) | Effect |
|---|---|
| Control+Option+Command+K | Arm or disarm forwarding |
| Control+Option+Command+Esc | Disarm and release every key on the Pi |
| `?` (while disarmed or paused) | Help screen; any key closes it |
| Up/Down or `k`/`j`, then Enter (while disarmed) | Switch to the marked saved device |
| `1`-`9` (while disarmed or paused) | Switch to that saved device |
| `s` (while disarmed or paused) | Scan the network for targets and pick one |
| Tap Right Option (while armed) | Switch between Armed (keys go to the Pi) and Paused (keys stay on your computer) |

Key names here are macOS names. On Windows, Command is the Windows key and Option is Alt, so the default toggle chord is Control+Alt+Windows+K, and the interface shows the Windows names. Windows reserves Ctrl+Alt+Del and Windows+L; they cannot be forwarded.

A tap is a press and release with no other key between. Right Option held with another key is an ordinary modifier. The latch key is set in `offkey.toml` (section 4).

| Status line | Meaning |
|---|---|
| `ARMED: keyboard forwarded to the Pi` | Keys go to the Pi and are hidden from your computer |
| `PAUSED: keyboard is local; tap the latch key to send to the Pi` | Armed, with keys on your computer until the next tap |
| `DISARMED: keyboard is local` | Keys stay on your computer |
| `DISARMED: connection lost` | The link dropped; `offkey` reconnects and stays disarmed |
| `not connected; cannot arm` | No session to the Pi |

Quit with `q` or Control+C (disarmed or paused); `offkey` disarms and releases the Pi's keys. Plain log lines are printed instead of the interface with `--plain`, or automatically when the output is not a terminal (for example when started from a script).

### 3.1 Saved devices

Pairing saves the target in `devices.toml` under a name you choose. Each `offkeyd` device gets its own key, so pairing one leaves the others working.

```
./offkey --pair --host <target host> --name kitchen-pi
./offkey --list
```

```
* 1  pi                   offkeyd     pi.local
  2  kitchen-pi           offkeyd     kitchen.local
* = default
```

| Task | How |
|---|---|
| Connect to a device | `./offkey <name>` |
| Switch while running | Disarm, then choose it under `Devices` with Up/Down and Enter, or press its number |
| Change the default | `./offkey --default <name>` |
| Forget a device | `./offkey --remove <name>` (`--dry-run` previews) |

**Editing a saved device.** Quit `offkey`, then edit `~/.config/offkey/devices.toml` (`%APPDATA%\offkey\devices.toml` on Windows):

| To change | Edit |
|---|---|
| Address | `host` under `[devices.<name>]` |
| Name | The `[devices.<name>]` line, and `default` if it names this device. Leave `psk_file` |

`offkey` rewrites this file when a device is added, removed or made the default, so comments are not kept.

The target in an existing `offkey.toml` is added to the list the first time, with its current key. After that the list decides which device is used; `[target]` in `offkey.toml` applies only with `--config`.

### 3.2 Finding a target

`offkey.py --scan`, the `s` key in the full-screen interface, and the first-run guide all scan the network the same way: the sender tries the key port (7878, or `target.port`) on every address in the range and lists the ones that answer as `offkeyd`, plus Android TV devices (recognized on port 6467). A scan of a /24 takes about 2 seconds.

| Where | What happens |
|---|---|
| `offkey.py --scan` | Prints the targets as a numbered list; choose one, or `0` to type an address. Without a terminal it prints the list and exits. |
| `s` in the interface | A progress screen, then a pick list: Up/Down, Enter to pick, `r` to scan again, Esc to cancel. Works while disarmed or paused. |
| First run | Asks whether to scan, then shows the list. |

Picking a saved device connects to it. Picking any other target offers to pair and save it under a name. With `--config`, the target is saved in that file instead, with one key.

The range is this computer's /24 unless `[scan] network` in `offkey.toml` or `--scan-network` names another (section 4). Ranges larger than a /22 (1,024 addresses) are refused. Scan only networks you own: the sender opens a connection to every address in the range.

### 3.3 Measuring latency

The interface shows two round trips: the heartbeat (a frame sent every second) and the keystroke (each real key press, measured until the target has written it to the virtual keyboard: the last key, and the 50th, 95th and 99th percentile over the last 200 keys). The keystroke line reads "send a key to measure" until a key is sent, and stays that way when the target runs an older version. With `--plain`, `offkey` logs the same figures every `--stats-interval` seconds and on exit:

```
INFO:    rtt ms: {'count': 60, 'p50_ms': 3.1, 'p95_ms': 8.4, 'p99_ms': 14.0, 'max_ms': 21.3}
```

(Format; values depend on the network.) One-way latency is about half of a round trip.

### 3.4 Updating a target

**Starting Host & Directory:** your computer, the offkey folder.

```
./offkey --update <name>
```

```
Updated <name>.
```

`offkey` logs in with `ssh` as `root`, installs the latest code from GitHub and restarts the service. The pairing key is kept. Raspberry Pi OS and Batocera are supported; update a Steam Link by rebuilding it (Part 1).

| To | Add |
|---|---|
| Log in as another account (it needs `sudo`) | `--ssh-user <account>` |
| Use a particular private key | `--ssh-key <file>` |
| Log in with a password | Nothing; `ssh` asks for it when no key is accepted |
| See what would run | `--dry-run` |

> [!NOTE]
> A changed service file is replaced. The previous one is saved and its path printed; copy any edits (such as `--port`) into the new file.

## 4. Configuration

Command-line flags override the file.

**`offkey.toml` (sender)**

| Section | Key | Default | Meaning |
|---|---|---|---|
| `target` | `host` | none | Target host name or address; used with `--config`, and imported once into the device list |
| `target` | `port` | `7878` | `offkeyd` port |
| `target` | `type` | `offkeyd` | `offkeyd` or `chromecast`; `port` and `psk_file` are not used for a Chromecast |
| `security` | `psk_file` | `~/.config/offkey/psk` | Key file path; saved devices have their own |
| `keys` | `toggle` | `["ctrl","alt","meta","k"]` | Arm/disarm chord |
| `keys` | `panic` | `["ctrl","alt","meta","esc"]` | Disarm-and-release chord |
| `keys` | `latch` | `"rightalt"` | Key whose tap switches between Armed and Paused; `"none"` turns the feature off |
| `timing` | `heartbeat_s` | `1.0` | Seconds between heartbeats |
| `sound` | `enabled` | `true` | Rising tune on arm, falling tune on disarm |
| `scan` | `network` | this computer's /24 | Range to scan, for example `"192.168.0.0/24"`; at most a /22 |

**Ports.** Both ports are configurable. The sender and the Pi must use the same key port.

| Port | Default | Used for | Pi setting | Sender setting |
|---|---|---|---|---|
| Keys | 7878 | Encrypted key traffic | `server.port`, `--port` | `target.port`, `--port` |
| Pairing | 7879 | Pairing only; open while `offkeyd.py --pair` runs | `server.pair_port`, `--pair-port` | `--pair-port` (no config key) |

The Batocera service script (`batocera/offkeyd`) starts `offkeyd` with the default key port; to change it, add `--port <number>` to the command in that script.

**Latch key options.** The latch key is never sent to the Pi, so choose a key you do not need there. Any single key name from `core/keymap.py` is accepted; `alt`, `ctrl`, `shift` and `meta` (either side) are not, because they match two keys.

| Value | Key | Notes |
|---|---|---|
| `rightalt` (default) | Right Option | Held with another key it stays a modifier. Verified on a Mac keyboard ([requirements](requirements.md), F9 and F10). |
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

`./offkey` runs `scripts/offkey.py` and `./offkeyd` runs `scripts/offkeyd.py`, each with the `.venv` in its own folder; every option below goes after the launcher name. To run `offkey` from any folder, link it into a folder on your PATH: `ln -s "$PWD/offkey" ~/.local/bin/offkey` (macOS and Linux).

| Program | Flag | Meaning |
|---|---|---|
| both | `-h`, `-v` | Help, version |
| both | `--config`, `--port`, `--psk-file`, `--log-level` | Configuration overrides and log level |
| `offkey` | `--host` | Target address |
| `offkey` | `<name>`, `--list`, `--default NAME`, `--remove NAME`, `--name` | Saved devices (section 3) |
| `offkey` | `--install HOST` | Install `offkeyd` on a target and pair with it (Part 1) |
| `offkey` | `--update NAME` | Update offkey on a target (section 3.4) |
| `offkey` | `--ssh-user`, `--ssh-key` | Account and private key for `--install` and `--update` |
| `offkey` | `--type` | `offkeyd` or `chromecast`; detected when not given |
| `offkey` | `--pair`, `--pair-port` | Pair with the Pi using the 6-digit code; pairing port |
| `offkey` | `--scan`, `--scan-network CIDR` | Scan for targets and pick one; range to scan |
| `ensure_env.py` | `--repo`, `--check`, `--wait` | Folder to repair; check only; seconds to retry while the network is down |
| `offkey` | `--plain` | Print log lines instead of the full-screen interface |
| `offkey` | `--init-key PATH`, `--dry-run` | Create a key file; preview |
| `offkey` | `--stats-interval N` | Seconds between latency summaries (default 60, 0 disables) |
| `offkeyd` | `--listen`, `--timeout` | Bind address; silence timeout |
| `offkeyd` | `--pair`, `--pair-port` | Show a 6-digit code and wait for one pairing; pairing port |

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Cannot create the keyboard event tap` | Missing Input Monitoring or Accessibility grant | Step 5; restart `offkey` |
| `offkeyd on <host> does not answer` after `--install`, or `Connection refused` on port 7878 | `offkeyd` is not running on the target | Batocera: `batocera-services start offkeyd`, log in `/userdata/system/logs/offkeyd.log`. Raspberry Pi OS: `sudo systemctl restart offkeyd`, then `journalctl -u offkeyd -n 20` |
| `Windows refused the keyboard hook` | The hook could not be installed | Start `offkey` from a normal desktop terminal, not a service or SSH session |
| `cannot open /dev/uinput` | Module not loaded or no device access | Part 1, Raspberry Pi OS, Step 2, tasks 2–3; run as user `offkey` |
| `offkeyd is stopped` after an update, and the log ends with `error: could not install the packages` | The system Python changed and the rebuild could not reach the package index | Restore the network, then run `python3 scripts/ensure_env.py --repo <install folder>` (Batocera: `/userdata/system/offkey`; Raspberry Pi OS: `/opt/offkey`) and restart the service |
| `No offkeyd targets found` | The service is not running, the key port is blocked, the target is in another range, or it uses a different port | Check `systemctl is-active offkeyd` (Batocera: `offkeyd status`); set `[scan] network` or `target.port` |
| `offkeyd needs Python 3.11 or later` | The target's operating system is too old | Install Raspberry Pi OS Bookworm or later, or a current Batocera |
| `TomlError ... heterogenous_array` or `File 'setup.py' not found` from `pip` | Same: an old system Python and `pip` | Same |
| `systemctl: command not found` | The target is not Raspberry Pi OS (for example Batocera) | Use the 🎮 Batocera block in Part 1 |
| `connect ... failed` repeating | Pi unreachable, wrong port, or different key | `systemctl status offkeyd`; compare the key files |
| `... is readable by others` | Key file permissions | `chmod 600 <file>` |
| `the code was wrong or the pairing window has closed` | Wrong digits, 3 wrong codes, or 2 minutes passed | Run `offkeyd.py --pair` on the Pi again and enter the new code |
| `cannot reach <pi host>:7879` | `--pair` not running on the Pi, or port 7879 blocked | Start `offkeyd.py --pair` first |
| `no usable key ... pair with offkeyd.py --pair` in the daemon log | The Pi has no key file yet | Step 4 |
| `not connected; cannot arm` | No session | Wait for the `connected` line |
| A key does nothing while armed | Paused state | Tap the latch key; the status line shows `ARMED` |
| Typing does nothing on a Chromecast | No text box is focused, or the app draws its own keyboard | Select a standard text box, for example in Google TV search |
| `not paired with a Chromecast` | This computer has no certificate | `./offkey --pair --host <chromecast host>` |
| `does not accept this computer` | The Chromecast forgot the pairing | `./offkey --pair --host <chromecast host>` |
