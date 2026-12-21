"""Console log formatting for the sender and the daemon (dev ADR 0020).

Levels are colored when writing to a terminal, labels are padded to an
8-character column, and a leading tag that repeats the level is removed.
Colors are off for pipes and files and when NO_COLOR is set; FORCE_COLOR
turns them on.
"""

import logging
import os
import re
import sys

RESET = "\033[0m"
COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[38;5;214m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[1;31m",
}
_LEADING_TAG = re.compile(r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL):\s*")
_BODY_WORD = re.compile(r"\b(WARNING|ERROR)\b")


def use_color(stream) -> bool:
    """True when `stream` should receive ANSI colors."""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return bool(getattr(stream, "isatty", lambda: False)())


def label(levelname: str) -> str:
    """The padded `LEVEL:` prefix without color."""
    return f"{levelname}:" + " " * max(1, 8 - len(levelname))


def clean(message: str) -> str:
    """Remove a leading severity tag that repeats the level."""
    return _LEADING_TAG.sub("", message, count=1)


class ConsoleFormatter(logging.Formatter):
    """`INFO:     message` with optional color."""

    def __init__(self, color: bool) -> None:
        super().__init__()
        self._color = color

    def format(self, record: logging.LogRecord) -> str:
        message = clean(record.getMessage())
        prefix = label(record.levelname)
        if self._color:
            color = COLORS.get(record.levelname, "")
            prefix = f"{color}{record.levelname}{RESET}:" + prefix[len(record.levelname) + 1:]
            message = _BODY_WORD.sub(
                lambda m: f"{COLORS[m.group(1)]}{m.group(1)}{RESET}", message)
        text = f"{prefix}{message}"
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        return text


def setup(level: str, stream=None) -> None:
    """Send log records to `stream` (default standard output)."""
    stream = stream or sys.stdout
    handler = logging.StreamHandler(stream)
    handler.setFormatter(ConsoleFormatter(use_color(stream)))
    logging.captureWarnings(True)
    logging.basicConfig(level=level, handlers=[handler], force=True)
