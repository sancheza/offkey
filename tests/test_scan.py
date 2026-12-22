"""Network scan: range handling, probing, config update (loopback only)."""

import ipaddress
import socket
import threading

import pytest

from core import config, scan, secure_channel
from core.daemon import Daemon
from tests.fakes import FakeSink

PSK = secure_channel.hashlib.sha256(b"scan").digest()


@pytest.fixture
def daemon():
    d = Daemon(FakeSink(), PSK, timeout_s=1.0)
    d.listen("127.0.0.1", 0)
    threading.Thread(target=d.serve_forever, daemon=True).start()
    yield d
    d.stop()


def test_parse_network_sizes():
    assert str(scan.parse_network("192.168.0.77/24")) == "192.168.0.0/24"
    assert scan.parse_network("10.0.0.0/22").num_addresses == 1024
    with pytest.raises(ValueError):
        scan.parse_network("10.0.0.0/16")
    with pytest.raises(ValueError):
        scan.parse_network("not a network")
    with pytest.raises(ValueError):
        scan.parse_network("fe80::/64")


def test_probe_recognizes_the_daemon_and_nothing_else(daemon):
    assert scan.probe("127.0.0.1", daemon.port) is True
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(1)
    assert scan.probe("127.0.0.1", silent.getsockname()[1], timeout=0.3) is False
    silent.close()
    assert scan.probe("127.0.0.1", 1, timeout=0.3) is False  # nothing listening


def test_scan_finds_only_the_daemon(daemon):
    seen = []
    found = scan.scan(ipaddress.ip_network("127.0.0.0/30"), daemon.port, timeout=0.3,
                      progress=lambda done, total: seen.append((done, total)))
    assert [f.host for f in found] == ["127.0.0.1"]
    assert seen[-1] == (2, 2)


def test_a_slow_name_lookup_leaves_the_name_empty(daemon, monkeypatch):
    release = threading.Event()

    def slow_lookup(host):
        release.wait(30)
        return host, [], [host]

    monkeypatch.setattr(scan.socket, "gethostbyaddr", slow_lookup)
    monkeypatch.setattr(scan, "NAME_TIMEOUT_S", 0.1)
    try:
        found = scan.scan(ipaddress.ip_network("127.0.0.0/30"), daemon.port,
                          timeout=0.3)
    finally:
        release.set()
    assert found == [scan.Found("127.0.0.1", "")]


def test_scan_skips_the_given_address(daemon):
    found = scan.scan(ipaddress.ip_network("127.0.0.0/30"), daemon.port, timeout=0.3,
                      skip="127.0.0.1")
    assert found == []


def test_key_works_only_with_the_paired_key(daemon):
    assert scan.key_works("127.0.0.1", daemon.port, PSK) is True
    assert scan.key_works("127.0.0.1", daemon.port, b"\x09" * 32) is False
    assert scan.key_works("127.0.0.1", 1, PSK, timeout=0.3) is False


def test_detect_network_is_a_24_or_none():
    network = scan.detect_network()
    assert network is None or network.prefixlen == 24


def test_set_target_host_keeps_the_rest_of_the_file(tmp_path):
    path = tmp_path / "offkey.toml"
    path.write_text('[target]\nhost = "old"\nport = 7878\n\n[security]\npsk_file = "x"\n',
                    encoding="utf-8")
    config.set_target_host(str(path), "192.168.0.224")
    loaded = config.load(str(path))
    assert loaded["target"] == {"host": "192.168.0.224", "port": 7878}
    assert loaded["security"]["psk_file"] == "x"


def test_set_target_host_adds_a_missing_section(tmp_path):
    path = tmp_path / "offkey.toml"
    path.write_text('[keys]\nlatch = "rightalt"\n', encoding="utf-8")
    config.set_target_host(str(path), "pi")
    assert config.load(str(path))["target"]["host"] == "pi"
    path.write_text('[target]\nport = 1\n', encoding="utf-8")
    config.set_target_host(str(path), "pi2")
    assert config.load(str(path))["target"] == {"host": "pi2", "port": 1}
