"""Update offkey on a target over SSH (`offkey.py --update`).

Uses the system `ssh` client, so keys, `~/.ssh/config`, host key checks and
password prompts behave as they do for `ssh`. The sender never sees a password.
"""

import shlex
import subprocess
from typing import List, Optional

from core import devices

DEFAULT_USER = "root"

# Runs on the target. The download goes to a temporary folder first, so a failed
# download leaves the installed copy as it was.
REMOTE_SCRIPT = r"""
set -eu
url=https://github.com/sancheza/offkey/archive/refs/heads/main.tar.gz
if [ "$(id -u)" = 0 ]; then as_root=""; else as_root=sudo; fi
if [ -d /userdata/system/offkey ]; then
    system=batocera dir=/userdata/system/offkey
    service=/userdata/system/services/offkeyd
    saved=/userdata/system/offkey-config/offkeyd.service.old
elif [ -d /opt/offkey ]; then
    system=systemd dir=/opt/offkey
    service=/etc/systemd/system/offkeyd.service
    saved=/etc/offkey/offkeyd.service.old
else
    echo "error: no offkey install in /userdata/system/offkey or /opt/offkey." >&2
    echo "A Steam Link is updated by rebuilding and copying it (docs/usage.md)." >&2
    exit 1
fi

# Change the folder as its owner, so no file in it ends up owned by root.
owner=$(stat -c %U "$dir")
as_owner() {
    if [ "$(id -un)" = "$owner" ]; then "$@"; else sudo -u "$owner" "$@"; fi
}

cd "$dir"
echo "Updating $dir ($system)"
if [ -d .git ]; then
    as_owner git pull --ff-only
else
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    curl -fsSL "$url" -o "$work/offkey.tar.gz"
    chmod 755 "$work"
    as_owner tar xzf "$work/offkey.tar.gz" --strip-components=1 -C "$dir"
fi

if [ "$system" = batocera ]; then
    as_owner .venv/bin/python -m pip install -q cryptography spake2
    as_owner .venv/bin/python -m pip install -q --no-deps -e .
    new_service=batocera/offkeyd
else
    as_owner .venv/bin/python -m pip install -q -r requirements.txt
    as_owner .venv/bin/python -m pip install -q -e .
    new_service=systemd/offkeyd.service
fi

if [ -f "$service" ] && ! cmp -s "$new_service" "$service"; then
    $as_root cp "$service" "$saved"
    echo "The service file changed. The previous one is saved as $saved"
fi
$as_root cp "$new_service" "$service"

if [ "$system" = batocera ]; then
    chmod +x "$service"
    batocera-services stop offkeyd
    batocera-services start offkeyd
    sleep 2
    "$service" status
else
    $as_root systemctl daemon-reload
    $as_root systemctl restart offkeyd
    sleep 2
    systemctl is-active offkeyd
fi
./offkeyd -v
"""


def ssh_command(host: str, user: str = DEFAULT_USER, key: Optional[str] = None,
                terminal: bool = True, script: str = REMOTE_SCRIPT) -> List[str]:
    """The `ssh` command that runs `script` on `host`.

    Args:
        host: The target's name or address.
        user: The account to log in as.
        key: A private key file; None leaves the choice to `ssh`.
        terminal: Ask for a terminal, which `sudo` needs to prompt.
        script: The bash script to run; the update script by default.
    """
    command = ["ssh", "-l", user]
    if key:
        command += ["-i", key, "-o", "IdentitiesOnly=yes"]
    if terminal:
        command.append("-t")
    return command + ["--", host, f"bash -c {shlex.quote(script)}"]


def update(name: str, user: str = DEFAULT_USER, key: Optional[str] = None,
           dry_run: bool = False, terminal: bool = True) -> int:
    """Update the saved device `name`. Returns an exit status.

    Raises:
        ValueError: If there is no such device or it does not run offkeyd.
        OSError: If `ssh` cannot be started.
    """
    devices.import_config_target()
    device = devices.get(name)
    if device.kind != "offkeyd":
        raise ValueError(f"{name} is a {device.kind}; there is nothing to update on it")
    command = ssh_command(device.host, user, key, terminal)
    if dry_run:
        print(f"dry run: would run {shlex.join(command[:-1])} with this script:")
        print(REMOTE_SCRIPT)
        return 0
    print(f"Connecting to {user}@{device.host} ...", flush=True)
    status = subprocess.run(command, check=False).returncode
    if status:
        print(f"error: the update of {name} did not finish (exit status {status})")
        return 1
    print(f"Updated {name}.")
    return 0
