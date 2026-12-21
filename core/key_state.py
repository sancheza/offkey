"""Tracks which keys are currently held down."""

from typing import List


class KeyTracker:
    """Set of held Linux key codes, ordered by press time."""

    def __init__(self) -> None:
        self._held: List[int] = []

    def press(self, code: int) -> bool:
        """Record a press. Returns False if the key was already held."""
        if code in self._held:
            return False
        self._held.append(code)
        return True

    def release(self, code: int) -> bool:
        """Record a release. Returns False if the key was not held."""
        if code not in self._held:
            return False
        self._held.remove(code)
        return True

    def is_held(self, code: int) -> bool:
        """Returns True if the key is held."""
        return code in self._held

    def held(self) -> List[int]:
        """Returns held codes, oldest press first."""
        return list(self._held)

    def drain(self) -> List[int]:
        """Clear the set and return the codes that were held, newest first."""
        codes = list(reversed(self._held))
        self._held.clear()
        return codes
