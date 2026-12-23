"""uinput_sink writes the documented ioctls and events (no real device)."""

import struct

from core import uinput_sink


class FakeKernel:
    """Records ioctl and write calls made by the sink."""

    def __init__(self):
        self.ioctls = []
        self.writes = []


def make(monkeypatch):
    kernel = FakeKernel()
    monkeypatch.setattr(uinput_sink.os, "open", lambda path, flags: 7)
    monkeypatch.setattr(uinput_sink.os, "close", lambda fd: None)
    monkeypatch.setattr(uinput_sink.os, "write",
                        lambda fd, data: kernel.writes.append(data))
    fake = type("FakeFcntl", (), {})()
    fake.ioctl = lambda fd, req, arg=0: kernel.ioctls.append((req, arg))
    monkeypatch.setattr(uinput_sink, "fcntl", fake)
    return kernel, uinput_sink.UInputSink()


def events(blob):
    size = uinput_sink._EVENT.size  # pylint: disable=protected-access
    out = []
    for i in range(0, len(blob), size):
        _s, _u, etype, code, value = struct.unpack("@llHHi", blob[i:i + size])
        out.append((etype, code, value))
    return out


def test_ioctl_numbers_match_linux_headers():
    # Values for the generic ioctl encoding (x86, ARM).
    assert uinput_sink.UI_DEV_CREATE == 0x5501
    assert uinput_sink.UI_DEV_DESTROY == 0x5502
    assert uinput_sink.UI_SET_EVBIT == 0x40045564
    assert uinput_sink.UI_SET_KEYBIT == 0x40045565
    assert uinput_sink.UI_DEV_SETUP == 0x405C5503


def test_setup_sequence(monkeypatch):
    kernel, _sink = make(monkeypatch)
    requests = [r for r, _ in kernel.ioctls]
    assert requests[0] == uinput_sink.UI_SET_EVBIT
    assert (uinput_sink.UI_SET_EVBIT, uinput_sink.EV_REP) in kernel.ioctls
    keybits = [a for r, a in kernel.ioctls if r == uinput_sink.UI_SET_KEYBIT]
    assert keybits == list(range(1, 249))
    assert requests[-2:] == [uinput_sink.UI_DEV_SETUP, uinput_sink.UI_DEV_CREATE]


def test_key_press_and_release_each_end_with_syn(monkeypatch):
    # Pre-3.11 kernels (commit cbf0541374e2) process only one input_event
    # per write() call, so each event is its own write(), never batched.
    kernel, sink = make(monkeypatch)
    sink.key(30, True)
    sink.key(30, False)
    assert [events(w)[0] for w in kernel.writes] == [
        (1, 30, 1), (0, 0, 0), (1, 30, 0), (0, 0, 0),
    ]
    assert all(len(w) == uinput_sink._EVENT.size for w in kernel.writes)  # pylint: disable=protected-access


def test_release_batches_codes_with_one_syn(monkeypatch):
    kernel, sink = make(monkeypatch)
    sink.release([42, 29])
    assert [events(w)[0] for w in kernel.writes] == [
        (1, 42, 0), (1, 29, 0), (0, 0, 0),
    ]
    before = len(kernel.writes)
    sink.release([])
    assert len(kernel.writes) == before


def test_close_destroys_device(monkeypatch):
    kernel, sink = make(monkeypatch)
    sink.close()
    assert kernel.ioctls[-1][0] == uinput_sink.UI_DEV_DESTROY
