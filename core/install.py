"""Install offkeyd on a target over SSH and pair with it (`offkey.py --install`).

One SSH session installs the service, then starts pairing on the target. The
6-digit code is read from that session, so nobody has to type it. Success is
reported only when offkeyd answers after the session ends.
"""

import os
import re
import shlex
import subprocess
import sys
import time
from typing import List, Optional

from core import devices, pairing, scan, secure_channel, update

PORT = scan.DEFAULT_PORT
CONNECT_TRIES = 20
CHECK_TRIES = 30
_CODE = re.compile(rb"Pairing code: (\d{6})\D")

# Runs on the target. Every check comes before the first change.
REMOTE_SCRIPT = r"""
set -eu
umask 022
url=https://github.com/sancheza/offkey/archive/refs/heads/main.tar.gz
if command -v batocera-services >/dev/null 2>&1; then
    system=batocera dir=/userdata/system/offkey
    service=/userdata/system/services/offkeyd
    config=/userdata/system/offkey-config
    saved=$config/offkeyd.service.old
elif command -v systemctl >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then
    system=systemd dir=/opt/offkey
    service=/etc/systemd/system/offkeyd.service
    config=/etc/offkey
    saved=$config/offkeyd.service.old
else
    echo "error: --install supports Raspberry Pi OS and Batocera only." >&2
    echo "For other targets see docs/usage.md." >&2
    exit 1
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    found=$(python3 --version 2>&1 || true)
    echo "error: offkeyd needs Python 3.11 or later; this target has: ${found:-no python3}." >&2
    echo "Install Raspberry Pi OS Bookworm or later (or a current Batocera), then retry." >&2
    echo "Nothing was changed on the target." >&2
    exit 1
fi

if [ "$(id -u)" = 0 ]; then as_root=""; else as_root=sudo; fi

echo "Installing offkeyd in $dir ($system)"
if [ "$system" = systemd ]; then
    $as_root apt-get update -q
    $as_root apt-get install -y -q python3-venv curl evtest
fi
if [ ! -d "$dir" ]; then
    $as_root mkdir -p "$dir"
    $as_root chown "$(id -un)" "$dir"
fi

# Change the folder as its owner, so no file in it ends up owned by root.
owner=$(stat -c %U "$dir")
as_owner() {
    if [ "$(id -un)" = "$owner" ]; then "$@"; else sudo -u "$owner" "$@"; fi
}

cd "$dir"
if [ -d .git ]; then
    as_owner git pull --ff-only
else
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    curl -fsSL "$url" -o "$work/offkey.tar.gz"
    chmod 755 "$work"
    as_owner tar xzf "$work/offkey.tar.gz" --strip-components=1 -C "$dir"
fi
as_owner python3 scripts/ensure_env.py --repo "$dir" --wait 60

if [ "$system" = batocera ]; then
    mkdir -p "$config" /userdata/system/services
    new_service=batocera/offkeyd
else
    id offkey >/dev/null 2>&1 ||
        $as_root useradd --system --no-create-home --shell /usr/sbin/nologin offkey
    $as_root cp systemd/offkey-uinput.conf /etc/modules-load.d/
    $as_root modprobe uinput
    $as_root cp systemd/99-offkey-uinput.rules /etc/udev/rules.d/
    $as_root udevadm control --reload
    $as_root udevadm trigger
    $as_root install -d -o offkey -g offkey -m 750 "$config"
    $as_root test -f "$config/offkeyd.toml" || $as_root cp config/offkeyd.toml "$config/"
    new_service=systemd/offkeyd.service
fi

if [ -f "$service" ] && ! cmp -s "$new_service" "$service"; then
    $as_root cp "$service" "$saved"
    echo "The service file changed. The previous one is saved as $saved"
fi
$as_root cp "$new_service" "$service"

if [ "$system" = batocera ]; then
    chmod +x "$service"
    batocera-services enable offkeyd
    batocera-services stop offkeyd
    batocera-services start offkeyd
    sleep 2
    "$service" status
else
    $as_root systemctl daemon-reload
    $as_root systemctl enable offkeyd
    $as_root systemctl restart offkeyd
    sleep 2
    systemctl is-active offkeyd
fi
./offkeyd -v

[ -n "$pair_port" ] || exit 0
if $as_root test -f "$config/psk"; then
    echo "Replacing the target's key: a computer paired earlier must pair again."
fi
echo "Pairing with this computer automatically. There is no code to type."
set -o pipefail
if [ "$system" = batocera ]; then
    ./offkeyd --pair --psk-file "$config/psk" --pair-port "$pair_port"
elif [ -z "$as_root" ]; then
    runuser -u offkey -- "$dir/offkeyd" --pair --psk-file "$config/psk" --pair-port "$pair_port"
else
    sudo -u offkey "$dir/offkeyd" --pair --psk-file "$config/psk" --pair-port "$pair_port"
fi | while IFS= read -r line; do
    # The code is read from this output, so nobody is asked to enter it.
    case "$line" in "Enter it on"*) ;; *) printf '%s\n' "$line" ;; esac
done
"""


def remote_script(pair_port: Optional[int]) -> str:
    """The script to run on the target; no `pair_port` means no pairing."""
    return f"pair_port={int(pair_port) if pair_port else ''}\n{REMOTE_SCRIPT}"


def _pair(host: str, port: int, code: str) -> bytes:
    """`pairing.pair_with`, retried while the target is still opening the port."""
    tries = 1
    while True:
        try:
            return pairing.pair_with(host, port, code)
        except pairing.PairingError as error:
            if not isinstance(error.__cause__, ConnectionRefusedError) or tries >= CONNECT_TRIES:
                raise
        tries += 1
        time.sleep(0.5)


def _answers(host: str, port: int, psk_file: str) -> bool:
    """True once the service on `host` accepts this computer's key. Retried,
    as the service may still be starting."""
    psk = secure_channel.load_psk_file(psk_file)
    for attempt in range(CHECK_TRIES):
        if attempt:
            time.sleep(1)
        if scan.key_works(host, port, psk):
            return True
    return False


def _run(command: List[str], host: str, pair_port: Optional[int]):
    """Run `command`, showing its output as it arrives, and answer the pairing
    code it prints. Returns (exit status, key or None)."""
    psk = None
    seen = b""
    answered = False
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        # read1, not lines: a password prompt has no newline.
        while chunk := process.stdout.read1(4096):
            sys.stdout.write(chunk.decode("utf-8", "replace"))
            sys.stdout.flush()
            if answered or not pair_port:
                continue
            seen = (seen + chunk)[-4096:]
            match = _CODE.search(seen)
            if match:
                answered = True
                try:
                    psk = _pair(host, pair_port, match.group(1).decode("ascii"))
                except pairing.PairingError as error:
                    # ssh may hold the terminal in raw mode, which needs CR LF.
                    print(f"\r\nerror: {error}\r", flush=True)
    return process.returncode, psk


def install(host: str, user: str = update.DEFAULT_USER, key: Optional[str] = None,
            name: Optional[str] = None, pair_port: int = pairing.DEFAULT_PORT,
            dry_run: bool = False, terminal: bool = True) -> int:
    """Install offkeyd on `host`, pair with it and save it. Returns an exit status.

    Running it again on the same target repairs or refreshes the install. A
    working pairing is kept.

    Raises:
        ValueError: If the name cannot be used or belongs to another target.
        OSError: If `ssh` cannot be started or the key cannot be written.
    """
    devices.import_config_target()
    known = devices.find_host(host)
    saved = devices.load()[1]
    if name:
        devices.check_name(name)
        if name in saved and (not known or known.name != name):
            raise ValueError(f"{name} is {saved[name].host}; choose another --name")
    name = name or (known.name if known else devices.name_for(host, saved))
    psk_file = (known.psk_file if known else "") or devices.key_file(name)
    port = known.port if known else PORT

    paired = False
    if known and os.path.exists(psk_file):
        try:
            paired = scan.key_works(host, port, secure_channel.load_psk_file(psk_file))
        except (OSError, ValueError):
            paired = False
    port_to_pair = None if paired else pair_port
    script = remote_script(port_to_pair)
    command = update.ssh_command(host, user, key, terminal, script)

    if dry_run:
        print(f"dry run: would run {shlex.join(command[:-1])} with this script:")
        print(script)
        action = "keep the current pairing" if paired else "pair"
        print(f"dry run: would {action} and save the target as {name}")
        return 0

    print(f"Connecting to {user}@{host} ...", flush=True)
    status, psk = _run(command, host, port_to_pair)
    if psk:
        pairing.write_psk_file(psk_file, psk)
    if psk or (paired and not status):
        devices.save(devices.Device(name, host, "offkeyd", port, psk_file))
    if status or not (psk or paired):
        print(f"error: the install on {host} did not finish (exit status {status})")
        if status == 255 and user == update.DEFAULT_USER:
            print("If ssh refused the login: Raspberry Pi OS does not let root log in. "
                  "Add --ssh-user <account>.")
        return 1
    # Checked after the SSH session has closed, which can stop a service.
    if not _answers(host, port, psk_file):
        print(f"error: paired, but offkeyd on {host} does not answer on port {port}. "
              "See its log (docs/usage.md, Troubleshooting).")
        return 1
    print(f"Installed and paired. Start it with: ./offkey {name}")
    print(f"To pair another computer, run on it: ./offkey --pair --host {host}\n"
          "It shows how to get a code from the target.")
    return 0
