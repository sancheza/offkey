# offkey usage

Install, configure and operate `offkey` (Mac) and `offkeyd` (Raspberry Pi).

## 1. Prerequisites

| Item | Requirement |
|---|---|
| Mac | macOS on Apple Silicon, Python 3.11+ |
| Pi | Raspberry Pi OS with Python 3.11+, `sudo` access |
| Network | Mac reaches the Pi on TCP port 7878 |

## 2. Getting started

### Step 1. Install on both hosts

**Starting Host & Directory:** Mac and Pi, repo root (on the Pi: `/opt/offkey`).

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
```

Expected output: pip finishes without errors; `.venv/bin/python scripts/offkey.py -v` prints `offkey 0.1.0` (`offkeyd 0.1.0` for the daemon script).

### Step 2. Create the shared key

**Starting Host & Directory:** Mac, repo root.

```
.venv/bin/python scripts/offkey.py --init-key ~/.config/offkey/psk
```

```
wrote /Users/<you>/.config/offkey/psk. Copy the same file to the Pi (mode 600).
```

Copy the file to the Pi as `/etc/offkey/psk` (owner `offkey`, mode 600).

> [!NOTE]
> `--dry-run` shows the target path without writing. An existing file is never overwritten.

### Step 3. Set up the Pi

**Starting Host & Directory:** Pi, `/opt/offkey`.

| # | Task | Command |
|---|---|---|
| 1 | Create the service account | `sudo useradd --system --no-create-home --shell /usr/sbin/nologin offkey` |
| 2 | Load `uinput` at boot | `sudo cp systemd/offkey-uinput.conf /etc/modules-load.d/ && sudo modprobe uinput` |
| 3 | Grant device access | `sudo cp systemd/99-offkey-uinput.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger` |
| 4 | Install the configuration | `sudo mkdir -p /etc/offkey && sudo cp config/offkeyd.toml /etc/offkey/` |
| 5 | Install the key | `sudo install -o offkey -g offkey -m 600 <key file> /etc/offkey/psk` |
| 6 | Start the service | `sudo cp systemd/offkeyd.service /etc/systemd/system/ && sudo systemctl enable --now offkeyd` |

Confirm:

```
systemctl is-active offkeyd
```

```
active
```

> [!NOTE]
> Disable Wi-Fi power saving to reduce latency spikes: `sudo iw dev wlan0 set power_save off`.

### Step 4. Grant macOS permissions

Add the terminal (or app) that runs `offkey` to **System Settings > Privacy & Security > Input Monitoring** and **Accessibility**. Restart `offkey` afterwards.

### Step 5. Run the sender

**Starting Host & Directory:** Mac, repo root.

```
.venv/bin/python scripts/offkey.py --config config/offkey.toml
```

```
INFO connected to pi.local:7878
INFO ready: press the toggle chord to arm
```

### Step 6. Verify on the Pi

**Starting Host & Directory:** Pi, any directory.

```
sudo evtest
```

Select `offkeyd virtual keyboard`. Press Control+Option+Command+K on the Mac, then type. Each key shows `value 1` (press) and `value 0` (release).

## 3. Daily use

| Chord (default) | Effect |
|---|---|
| Control+Option+Command+K | Arm or disarm forwarding |
| Control+Option+Command+Esc | Disarm and release every key on the Pi |

| Status line | Meaning |
|---|---|
| `ARMED: keyboard forwarded to the Pi` | Keys go to the Pi and are hidden from the Mac |
| `DISARMED: keyboard is local` | Keys stay on the Mac |
| `DISARMED: connection lost` | The link dropped; `offkey` reconnects and stays disarmed |
| `not connected; cannot arm` | No session to the Pi |

Stop `offkey` with Control+C; it disarms and releases the Pi's keys.

### 3.1 Measuring latency

`offkey` logs round-trip percentiles every `--stats-interval` seconds and on exit:

```
INFO rtt ms: {'count': 60, 'p50_ms': 3.1, 'p95_ms': 8.4, 'p99_ms': 14.0, 'max_ms': 21.3}
```

(Format; values depend on the network.) The figures are round trips for heartbeat frames; one-way latency is about half.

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
| `timing` | `heartbeat_s` | `1.0` | Seconds between heartbeats |

Chord names: `ctrl`, `shift`, `alt`, `meta` (either side), or a key from `core/keymap.py` (`k`, `esc`, `f12`, `leftctrl`).

**`offkeyd.toml` (Pi)**

| Section | Key | Default | Meaning |
|---|---|---|---|
| `server` | `listen` | `0.0.0.0` | Bind address |
| `server` | `port` | `7878` | TCP port |
| `server` | `timeout_s` | `3.0` | Silence before held keys are released |
| `server` | `device_name` | `offkeyd virtual keyboard` | Virtual keyboard name |
| `security` | `psk_file` | none (required) | Key file path |

## 5. Command line

| Program | Flag | Meaning |
|---|---|---|
| both | `-h`, `-v` | Help, version |
| both | `--config`, `--port`, `--psk-file`, `--log-level` | Configuration overrides and log level |
| `offkey` | `--host` | Pi address |
| `offkey` | `--init-key PATH`, `--dry-run` | Create a key file; preview |
| `offkey` | `--stats-interval N` | Seconds between latency summaries (default 60, 0 disables) |
| `offkeyd` | `--listen`, `--timeout` | Bind address; silence timeout |

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Cannot create the keyboard event tap` | Missing Input Monitoring or Accessibility grant | Step 4; restart `offkey` |
| `cannot open /dev/uinput` | Module not loaded or no device access | Step 3, tasks 2–3; run as user `offkey` |
| `connect ... failed` repeating | Pi unreachable, wrong port, or different key | `systemctl status offkeyd`; compare the key files |
| `... is readable by others` | Key file permissions | `chmod 600 <file>` |
| `not connected; cannot arm` | No session | Wait for the `connected` line |
