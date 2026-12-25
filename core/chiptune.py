"""Short square-wave tunes played on the sender: rising when forwarding is
armed, falling when it is disarmed.

The tunes are generated with the standard library and played by `afplay` on
macOS and `winsound` on Windows. A tune that cannot be played is logged and
skipped; it never stops the sender.
"""

import logging
import os
import struct
import subprocess
import sys
import wave

from core import paths

LOG = logging.getLogger("offkey")

RATE = 22050
VOLUME = 6000  # of 32767
NOTE_S = 0.07
FADE_S = 0.005  # at each end of a note, so it does not click

_C5, _E5, _G5, _C6 = 523.25, 659.25, 783.99, 1046.50
TUNES = {"arm": (_C5, _E5, _G5, _C6), "disarm": (_C6, _G5, _E5, _C5)}


def samples(notes) -> bytes:
    """16-bit mono square wave of `notes` (frequencies in Hz), played in turn."""
    count, fade = int(RATE * NOTE_S), int(RATE * FADE_S)
    values = []
    for frequency in notes:
        for i in range(count):
            level = VOLUME * min(1.0, i / fade, (count - 1 - i) / fade)
            values.append(int(level if (i * frequency / RATE) % 1 < 0.5 else -level))
    return struct.pack(f"<{len(values)}h", *values)


def tune_file(name: str) -> str:
    """Path of the WAV file for `name`, written on first use."""
    path = os.path.join(paths.config_dir(), f"{name}.wav")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with wave.open(path, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(samples(TUNES[name]))
    return path


def play(name: str) -> None:
    """Start the `arm` or `disarm` tune without waiting for it to finish."""
    try:
        path = tune_file(name)
        if sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/afplay", path],  # pylint: disable=consider-using-with
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif sys.platform == "win32":
            import winsound  # pylint: disable=import-outside-toplevel,import-error
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except (OSError, RuntimeError) as error:
        LOG.warning("could not play the %s sound: %s", name, error)
