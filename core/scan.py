"""Find offkeyd targets on the local network.

Each address in the range is probed on the key port with the first message of
the offkey handshake. offkeyd answers with its 16-byte nonce; other services do
not, so no key is needed to recognize a target.

A Chromecast with Google TV (or another Android TV device) is recognized by the
certificate it presents on its pairing port.
"""

import concurrent.futures
import ipaddress
import os
import socket
import ssl
import threading
import time
import warnings
from typing import Callable, List, NamedTuple, Optional

from core import protocol, secure_channel

MAX_ADDRESSES = 1024  # a /22
DEFAULT_PORT = 7878
ANDROID_TV_PAIR_PORT = 6467
PROBE_TIMEOUT_S = 0.5
WORKERS = 128  # an address takes up to two probes
NAME_TIMEOUT_S = 4.0  # for all names together
# Android TV certificate names are longer than the X.509 limit.
warnings.filterwarnings("ignore", message="Attribute's length must be")


class Found(NamedTuple):
    """A device that answered the offkeyd probe."""

    host: str
    name: str


def local_address() -> Optional[str]:
    """This computer's address on the default route, or None without a network.

    Uses a UDP socket "connected" to a documentation address (RFC 5737) only to
    learn which local address would be used; no packet is sent.
    """
    probe_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe_sock.connect(("192.0.2.1", 9))
        address = probe_sock.getsockname()[0]
    except OSError:
        return None
    finally:
        probe_sock.close()
    return None if address.startswith("127.") else address


def detect_network() -> Optional[ipaddress.IPv4Network]:
    """The /24 around this computer's address, or None without a network."""
    address = local_address()
    if address is None:
        return None
    return ipaddress.ip_network(f"{address}/24", strict=False)


def parse_network(text: str) -> ipaddress.IPv4Network:
    """Parse and size-check a range such as `192.168.0.0/24`.

    Raises:
        ValueError: If the text is not an IPv4 range or covers more than
            1,024 addresses.
    """
    network = ipaddress.ip_network(text.strip(), strict=False)
    if network.version != 4:
        raise ValueError("only IPv4 ranges are supported")
    if network.num_addresses > MAX_ADDRESSES:
        raise ValueError(f"{network} has {network.num_addresses} addresses; "
                         f"the largest range allowed is /22 ({MAX_ADDRESSES})")
    return network


def probe(host: str, port: int = DEFAULT_PORT, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """True when `host` answers the offkeyd handshake on `port`."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(protocol.MAGIC + os.urandom(secure_channel.NONCE_SIZE))
            return len(secure_channel.recv_exact(sock, secure_channel.NONCE_SIZE)) == \
                secure_channel.NONCE_SIZE
    except (OSError, secure_channel.ChannelClosed):
        return False


def android_tv_model(host: str, port: int = ANDROID_TV_PAIR_PORT,
                     timeout: float = PROBE_TIMEOUT_S) -> Optional[str]:
    """The model of the Android TV device at `host`, or None for anything else.

    The device's certificate names it `atvremote/<build>/<board>/<model>/<MAC>`.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # self-signed; only its name is read
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock) as tls:
                der = tls.getpeercert(binary_form=True)
    except OSError:
        return None
    return model_in_certificate(der)


def model_in_certificate(der: Optional[bytes]) -> Optional[str]:
    """The model named by an Android TV certificate (DER), else None."""
    if not der:
        return None
    try:
        from cryptography import x509  # pylint: disable=import-outside-toplevel
        names = x509.load_der_x509_certificate(der).subject.get_attributes_for_oid(
            x509.oid.NameOID.COMMON_NAME)
    except (ImportError, ValueError):
        return None
    parts = str(names[0].value).split("/") if names else []
    if len(parts) < 2 or parts[0] != "atvremote":
        return None
    return parts[-2]


def _name_of(host: str) -> str:
    """Reverse DNS name, or an empty string."""
    try:
        return socket.gethostbyaddr(host)[0]
    except OSError:
        return ""


def _names_of(hosts: List[str], timeout: float) -> List[str]:
    """Names of `hosts`, in order; empty for any not resolved within `timeout`.

    A reverse DNS lookup cannot be interrupted, so each runs on a daemon thread
    that is left behind when it is too slow.
    """
    names = {}

    def look_up(host: str) -> None:
        names[host] = _name_of(host)

    threads = [threading.Thread(target=look_up, args=(h,), daemon=True)
               for h in hosts]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    return [names.get(h, "") for h in hosts]


def scan(network: ipaddress.IPv4Network, port: int = DEFAULT_PORT,
         timeout: float = PROBE_TIMEOUT_S,
         progress: Optional[Callable[[int, int], None]] = None,
         skip: Optional[str] = None) -> List[Found]:
    """Probe every address in `network`. Returns the targets, sorted by address.

    Args:
        network: The range to scan.
        port: The key port.
        timeout: Seconds to wait per address.
        progress: Called with (addresses done, total) as the scan advances.
        skip: An address to leave out (this computer).
    """
    hosts = [str(h) for h in network.hosts() if str(h) != skip]
    found: List[str] = []
    models = {}

    def look(host: str) -> bool:
        if probe(host, port, timeout):
            return True
        model = android_tv_model(host, timeout=timeout)
        if model:
            models[host] = model
        return bool(model)

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(look, h): h for h in hosts}
        for future in concurrent.futures.as_completed(futures):
            done += 1
            if future.result():
                found.append(futures[future])
            if progress:
                progress(done, len(hosts))
    found.sort(key=ipaddress.ip_address)
    return [Found(h, f"{n} ({models[h]}, Android TV)".strip() if h in models else n)
            for h, n in zip(found, _names_of(found, NAME_TIMEOUT_S))]


def key_works(host: str, port: int, psk: bytes, timeout: float = 3.0) -> bool:
    """True when the key completes the handshake with `host` (it is paired)."""
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return False
    try:
        channel = secure_channel.connect_handshake(sock, psk)
    except (OSError, socket.timeout, secure_channel.ChannelClosed,
            secure_channel.AuthenticationError, protocol.ProtocolError):
        sock.close()
        return False
    channel.close()
    return True
