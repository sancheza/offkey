"""Test doubles shared by the offkey tests."""

import threading


class FakeSink:
    """Records the events a daemon writes."""

    def __init__(self):
        self.events = []
        self.lock = threading.Lock()

    def key(self, code, down):
        with self.lock:
            self.events.append(("down" if down else "up", code))

    def release(self, codes):
        with self.lock:
            for code in codes:
                self.events.append(("up", code))

    def close(self):
        pass


class FakeSender:
    """Records what a controller sends."""

    def __init__(self, connected=True):
        self.connected = connected
        self.sent = []
        self.release_all_calls = 0

    def key(self, code, down):
        self.sent.append(("down" if down else "up", code))

    def release_all(self):
        self.release_all_calls += 1

    def is_connected(self):
        return self.connected
