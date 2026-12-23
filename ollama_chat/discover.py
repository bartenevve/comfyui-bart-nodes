"""Finding Ollama servers on the local network (the "Find servers" button of Easy Ollama).

Ollama does not announce itself (no mDNS, no broadcast), so the only way to find a server is to ask. This asks the
addresses of the machine's own private networks - and nothing else:

* the networks are the ones this computer is on (its own private IPv4 addresses, each taken as a /24); an address the
  caller names is never scanned, the route takes no address at all, so it cannot be used to probe another network;
* only private ranges (10/8, 172.16/12, 192.168/16): a computer with just a public address scans nothing;
* one question per address, `GET /api/tags` on Ollama's own port 11434, answered quickly or not at all; a machine counts
  as an Ollama server only when it answers 200 with a list of models (a router's web page does not);
* a limited number of questions at once and a deadline for the whole scan.

No torch, no ComfyUI: importable (and testable) alone.
"""
import concurrent.futures
import ipaddress
import socket
import time

from . import client

PORT = 11434
LOOK_TIMEOUT = 0.8  # seconds one address gets
AT_ONCE = 48
DEADLINE = 15.0  # seconds for the whole scan
MAX_NETWORKS = 4  # a computer with more private networks than this is not scanned beyond the first ones
# addresses to "connect" a UDP socket to (nothing is sent): the operating system then names the interface it would use
_ROUTE_PROBES = ("10.255.255.255", "172.31.255.255", "192.168.255.255")


def usable(ip):
    """A private, non-loopback, non-link-local IPv4 address: the only kind that is ever scanned."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return address.version == 4 and address.is_private and not (address.is_loopback or address.is_link_local or address.is_unspecified)


def own_addresses():
    """This computer's private IPv4 addresses, as far as the standard library can tell."""
    found = []
    for target in _ROUTE_PROBES:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((target, 9))
            found.append(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            sock.close()
    try:
        found.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    out = []
    for ip in found:
        if usable(ip) and ip not in out:
            out.append(ip)
    return out


def networks_of(addresses):
    """One /24 around each address, without doubles."""
    nets = []
    for ip in addresses:
        if not usable(ip):
            continue
        net = ipaddress.ip_network(f"{ip}/24", strict=False)
        if net not in nets:
            nets.append(net)
    return nets[:MAX_NETWORKS]


def candidates(nets, own):
    """The addresses to ask: every host of the networks except this computer's own (that one is `localhost`)."""
    skip = set(own)
    return [str(host) for net in nets for host in net.hosts() if str(host) not in skip]


def _sort_key(ip):
    return tuple(int(part) for part in ip.split("."))


def scan(local_ips=None, look=None, deadline=DEADLINE, at_once=AT_ONCE):
    """Look for Ollama servers. Returns {networks, scanned, found: [{address, detail, seconds}], seconds, complete}.

    `found` is in address order. `local_ips` and `look` are for the tests: `look(address) -> (state, detail)`.
    `complete` is False when the deadline came before every address had answered.
    """
    started = time.monotonic()
    own = own_addresses() if local_ips is None else list(local_ips)
    nets = networks_of(own)
    todo = candidates(nets, own)

    def ask(ip):
        began = time.monotonic()
        if look is not None:
            state, detail = look(ip)
        else:
            state, detail = client.probe(f"http://{ip}:{PORT}", "", LOOK_TIMEOUT)
        return ip, state, detail, round(time.monotonic() - began, 2)

    found, answered = [], 0
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=at_once, thread_name_prefix="easy_ollama_scan")
    try:
        futures = [pool.submit(ask, ip) for ip in todo]
        done, pending = concurrent.futures.wait(futures, timeout=max(0.1, deadline - (time.monotonic() - started)))
        for future in pending:
            future.cancel()
        for future in done:
            answered += 1
            try:
                ip, state, detail, seconds = future.result()
            except Exception:  # one odd address must not end the scan
                continue
            if state in ("ok", "busy", "missing"):  # it answered like an Ollama (a busy one is a server too)
                found.append({"address": ip, "detail": detail, "seconds": seconds})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    found.sort(key=lambda item: _sort_key(item["address"]))
    return {
        "networks": [str(net) for net in nets],
        "scanned": answered,
        "found": found,
        "seconds": round(time.monotonic() - started, 1),
        "complete": not pending,
    }
