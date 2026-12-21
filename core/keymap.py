"""Mapping from macOS virtual keycodes to Linux KEY_* codes.

macOS virtual keycodes are physical-position codes (Carbon Events.h, the
kVK_* constants). Linux codes are from linux/input-event-codes.h. Command maps
to Meta (the Linux Super key), Option to Alt, and Delete to Backspace.

ISO keyboards (macOS keyboard type 41) report the key left of Z as keycode 50
and the top-left key as keycode 10; ANSI keyboards report the top-left key
as keycode 50. ISO handling is in `mac_to_linux`.
"""

from typing import Dict, Optional

KEYBOARD_TYPE_ISO = 41

# Linux key names to codes (subset used by the table and the config chords).
LINUX = {
    "esc": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8,
    "8": 9, "9": 10, "0": 11, "minus": 12, "equal": 13, "backspace": 14,
    "tab": 15, "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21,
    "u": 22, "i": 23, "o": 24, "p": 25, "leftbrace": 26, "rightbrace": 27,
    "enter": 28, "leftctrl": 29, "a": 30, "s": 31, "d": 32, "f": 33,
    "g": 34, "h": 35, "j": 36, "k": 37, "l": 38, "semicolon": 39,
    "apostrophe": 40, "grave": 41, "leftshift": 42, "backslash": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    "comma": 51, "dot": 52, "slash": 53, "rightshift": 54, "kpasterisk": 55,
    "leftalt": 56, "space": 57, "capslock": 58,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64, "f7": 65,
    "f8": 66, "f9": 67, "f10": 68, "kp7": 71, "kp8": 72, "kp9": 73,
    "kpminus": 74, "kp4": 75, "kp5": 76, "kp6": 77, "kpplus": 78,
    "kp1": 79, "kp2": 80, "kp3": 81, "kp0": 82, "kpdot": 83, "102nd": 86,
    "f11": 87, "f12": 88, "kpenter": 96, "rightctrl": 97, "kpslash": 98,
    "rightalt": 100, "home": 102, "up": 103, "pageup": 104, "left": 105,
    "right": 106, "end": 107, "down": 108, "pagedown": 109, "insert": 110,
    "delete": 111, "kpequal": 117, "leftmeta": 125, "rightmeta": 126,
    "help": 138, "f13": 183, "f14": 184, "f15": 185, "f16": 186,
    "f17": 187, "f18": 188, "f19": 189, "f20": 190, "f21": 191,
    "f22": 192, "f23": 193, "f24": 194, "numlock": 69, "scrolllock": 70,
    "sysrq": 99, "pause": 119, "menu": 127,
}

# Generic chord names that match either side of a modifier.
MODIFIER_GROUPS = {
    "ctrl": (LINUX["leftctrl"], LINUX["rightctrl"]),
    "shift": (LINUX["leftshift"], LINUX["rightshift"]),
    "alt": (LINUX["leftalt"], LINUX["rightalt"]),
    "meta": (LINUX["leftmeta"], LINUX["rightmeta"]),
}

_MAC_TO_LINUX_NAME: Dict[int, str] = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x",
    8: "c", 9: "v", 11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y",
    17: "t", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5",
    24: "equal", 25: "9", 26: "7", 27: "minus", 28: "8", 29: "0",
    30: "rightbrace", 31: "o", 32: "u", 33: "leftbrace", 34: "i", 35: "p",
    36: "enter", 37: "l", 38: "j", 39: "apostrophe", 40: "k",
    41: "semicolon", 42: "backslash", 43: "comma", 44: "slash", 45: "n",
    46: "m", 47: "dot", 48: "tab", 49: "space", 51: "backspace",
    53: "esc", 54: "rightmeta", 55: "leftmeta", 56: "leftshift",
    57: "capslock", 58: "leftalt", 59: "leftctrl", 60: "rightshift",
    61: "rightalt", 62: "rightctrl",
    64: "f17", 65: "kpdot", 67: "kpasterisk", 69: "kpplus", 75: "kpslash",
    76: "kpenter", 78: "kpminus", 79: "f18", 80: "f19", 81: "kpequal",
    82: "kp0", 83: "kp1", 84: "kp2", 85: "kp3", 86: "kp4", 87: "kp5",
    88: "kp6", 89: "kp7", 90: "f20", 91: "kp8", 92: "kp9",
    96: "f5", 97: "f6", 98: "f7", 99: "f3", 100: "f8", 101: "f9",
    103: "f11", 105: "f13", 106: "f16", 107: "f14", 109: "f10", 111: "f12",
    113: "f15", 114: "help", 115: "home", 116: "pageup", 117: "delete",
    118: "f4", 119: "end", 120: "f2", 121: "pagedown", 122: "f1",
    123: "left", 124: "right", 125: "down", 126: "up",
}

MAC_TO_LINUX: Dict[int, int] = {
    mac: LINUX[name] for mac, name in _MAC_TO_LINUX_NAME.items()
}


def mac_to_linux(mac_code: int, keyboard_type: int = 0) -> Optional[int]:
    """Map a macOS virtual keycode to a Linux key code.

    Args:
        mac_code: macOS virtual keycode.
        keyboard_type: macOS keyboard type; 41 selects ISO handling.

    Returns:
        The Linux code, or None if the key has no Linux equivalent.
    """
    if keyboard_type == KEYBOARD_TYPE_ISO:
        if mac_code == 10:
            return LINUX["grave"]
        if mac_code == 50:
            return LINUX["102nd"]
    elif mac_code == 50:
        return LINUX["grave"]
    return MAC_TO_LINUX.get(mac_code)


def resolve_chord(names):
    """Convert chord names to a list of code groups.

    Each element is a tuple of acceptable Linux codes; a chord is held when at
    least one code from every group is held.

    Raises:
        ValueError: On an unknown key name.
    """
    groups = []
    for name in names:
        key = name.lower()
        if key in MODIFIER_GROUPS:
            groups.append(MODIFIER_GROUPS[key])
        elif key in LINUX:
            groups.append((LINUX[key],))
        else:
            raise ValueError(f"unknown key name: {name}")
    return groups


def resolve_key(name: str) -> int:
    """Convert one key name (for example `rightalt`) to a Linux code.

    Raises:
        ValueError: On an unknown name. Generic modifier names such as `alt`
            are not accepted because they match two keys.
    """
    key = name.lower()
    if key not in LINUX:
        raise ValueError(f"unknown key name: {name}")
    return LINUX[key]


# Windows hardware scan codes (set 1) for extended keys, which the keyboard
# sends with an E0 prefix. Non-extended keys 0x01-0x59 map to the Linux code
# with the same number.
_WIN_EXTENDED = {
    0x1C: LINUX["kpenter"], 0x1D: LINUX["rightctrl"], 0x35: LINUX["kpslash"],
    0x37: LINUX["sysrq"], 0x38: LINUX["rightalt"], 0x45: LINUX["numlock"],
    0x47: LINUX["home"], 0x48: LINUX["up"], 0x49: LINUX["pageup"],
    0x4B: LINUX["left"], 0x4D: LINUX["right"], 0x4F: LINUX["end"],
    0x50: LINUX["down"], 0x51: LINUX["pagedown"], 0x52: LINUX["insert"],
    0x53: LINUX["delete"], 0x5B: LINUX["leftmeta"], 0x5C: LINUX["rightmeta"],
    0x5D: LINUX["menu"],
}
_WIN_PLAIN_MAX = 0x59
_VK_PAUSE = 0x13
_VK_NUMLOCK = 0x90
_VK_F13 = 0x7C
_VK_F24 = 0x87
_LINUX_CODES = set(LINUX.values())


def windows_to_linux(scan_code: int, extended: bool, vk_code: int = 0) -> Optional[int]:
    """Map a Windows keyboard hook event to a Linux key code.

    Args:
        scan_code: `scanCode` from the low-level keyboard hook.
        extended: True when the hook flags the key as extended (E0 prefix).
        vk_code: `vkCode`, used for keys whose scan code is ambiguous.

    Returns:
        The Linux code, or None if the key has no Linux equivalent.
    """
    if vk_code == _VK_PAUSE:
        return LINUX["pause"]
    if vk_code == _VK_NUMLOCK:
        return LINUX["numlock"]
    if _VK_F13 <= vk_code <= _VK_F24:
        return LINUX["f13"] + (vk_code - _VK_F13)
    if extended:
        return _WIN_EXTENDED.get(scan_code)
    if scan_code == 0x59:
        return LINUX["kpequal"]
    if 1 <= scan_code <= _WIN_PLAIN_MAX and scan_code in _LINUX_CODES:
        return scan_code
    return None
