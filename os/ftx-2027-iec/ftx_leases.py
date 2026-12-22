"""Keep one address record for each phone across the nodes (BB-83).

Every node runs its own DHCP server. A phone that walks over keeps its address,
because each node accepts the others' addresses (templates/dnsmasq.conf, BB-75).
But when its request is lost on the air it asks as a new phone, and gets a second
address from the node it is on. Both nodes then hold a record for it, and dnsmasq
refuses any address but the one in its own record. From then on every walk
changed the phone's address and cut its TAK connection.

So the nodes compare records. Each sends its own to the others when they change,
and again every REPEAT_S in case a message was lost. For a phone with two
addresses, the node with the older record drops it, by sending its own dnsmasq the
message a phone sends when it gives an address back (RFC 2131, DHCPRELEASE).
dnsmasq needs no restart and no other setting. The message never crosses the
mesh: batman-adv drops DHCP messages to another node when its link is much worse
than this node's own (net/batman-adv/gateway_client.c, batadv_gw_out_of_range).

A record's age is taken from the time it has left, so the nodes' clocks need not
agree. The messages hold hardware and network addresses, which anyone on this
Wi-Fi can already see, and no names. Someone on the Wi-Fi could send a false one
and have a record dropped, as they could with a DHCPRELEASE of their own: neither
gives access to anything.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import socket
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

PORT = 8094
DHCP_PORT = 67
POLL_S = 1.0
REPEAT_S = 30.0
#: Records closer in age than this are left alone: each node rounds to a second,
#: and both must never think theirs is the newer.
MARGIN_S = 3
#: Records in one message, which then fits in one frame (1500 bytes).
BATCH = 25
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
#: RFC 2131, section 3: the first four octets of the options field.
COOKIE = bytes([99, 130, 83, 99])


@dataclass(frozen=True)
class Lease:
    """One phone's address, and how many seconds its record has left."""

    address: str
    left: int


def _lease(mac: object, address: object, left: object) -> tuple[str, Lease]:
    """Return one checked record; ValueError if it is not one."""
    if not (isinstance(mac, str) and MAC.fullmatch(mac)):
        raise ValueError("not a hardware address")
    return mac, Lease(str(ipaddress.IPv4Address(str(address))), int(str(left)))


def read_leases(text: str, now: float) -> dict[str, Lease]:
    """Read dnsmasq's lease file: expiry, hardware address, address, name, id."""
    found: dict[str, Lease] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 or not fields[0].isdigit():
            continue
        try:
            mac, lease = _lease(fields[1], fields[2], int(fields[0]) - int(now))
        except ValueError:
            continue
        found[mac] = lease
    return found


def messages(leases: Mapping[str, Lease]) -> list[bytes]:
    """Return the records as messages of at most BATCH each."""
    rows = [[m, x.address, x.left] for m, x in sorted(leases.items())]
    return [
        json.dumps(rows[i : i + BATCH], separators=(",", ":")).encode()
        for i in range(0, len(rows), BATCH)
    ]


def read_message(data: bytes) -> dict[str, Lease]:
    """Read another node's message; ValueError if it is not one."""
    rows = json.loads(data)
    if not isinstance(rows, list) or not all(
        isinstance(r, list) and len(r) == 3 for r in rows
    ):
        raise ValueError("not a list of records")
    return dict(_lease(*r) for r in rows)


def compare(
    mine: Mapping[str, Lease], theirs: Mapping[str, Lease]
) -> tuple[dict[str, str], dict[str, Lease]]:
    """Return (my older records, to drop; my newer ones, to tell them about)."""
    drop: dict[str, str] = {}
    tell: dict[str, Lease] = {}
    for mac, other in theirs.items():
        own = mine.get(mac)
        if own is None or own.address == other.address:
            continue
        if other.left >= own.left + MARGIN_S:
            drop[mac] = own.address
        elif own.left >= other.left + MARGIN_S:
            tell[mac] = own
    return drop, tell


def release(mac: str, address: str, server: str) -> bytes:
    """Build the DHCPRELEASE for this phone's address (RFC 2131, table 5)."""
    head = bytes([1, 1, 6, 0]) + bytes(8)
    who = ipaddress.IPv4Address(address).packed + bytes(12)
    hardware = bytes.fromhex(mac.replace(":", "")) + bytes(10)
    options = bytes([53, 1, 7, 54, 4]) + ipaddress.IPv4Address(server).packed
    return head + who + hardware + bytes(192) + COOKIE + options + b"\xff"


class Leases:
    """This node's records, and what it does with another node's."""

    def __init__(
        self,
        address: str,
        everyone: str,
        send: Callable[[bytes, tuple[str, int]], object],
    ) -> None:
        """Take this node's address and the network's broadcast address."""
        self.address, self.everyone, self.send = address, everyone, send
        self.mine: dict[str, Lease] = {}
        self._sent_at = float("-inf")

    def update(self, text: str, wall: float, clock: float) -> None:
        """Take the lease file as it is now; tell the others if that is due."""
        before = {m: x.address for m, x in self.mine.items()}
        old = self.mine
        self.mine = read_leases(text, wall)
        renewed = any(
            m in old and x.left > old[m].left + MARGIN_S for m, x in self.mine.items()
        )
        changed = before != {m: x.address for m, x in self.mine.items()}
        if changed or renewed or clock - self._sent_at >= REPEAT_S:
            self._sent_at = clock
            for message in messages(self.mine):
                self.send(message, (self.everyone, PORT))

    def heard(self, data: bytes, sender: str) -> None:
        """Compare another node's records with this node's."""
        if sender == self.address:
            return
        drop, tell = compare(self.mine, read_message(data))
        for mac, address in drop.items():
            print(f"dropped {address}: {sender} has a newer record", flush=True)
            self.send(release(mac, address, self.address), (self.address, DHCP_PORT))
        for message in messages(tell):
            self.send(message, (sender, PORT))


def run(node: Path, file: Path) -> None:
    """Compare records until stopped."""
    settings = json.loads(node.read_text())
    network = ipaddress.IPv4Network(settings["network"])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", PORT))
        s.settimeout(POLL_S)
        leases = Leases(settings["address"], str(network.broadcast_address), s.sendto)
        due = float("-inf")
        while True:
            try:
                if time.monotonic() >= due:
                    due = time.monotonic() + POLL_S
                    text = file.read_text() if file.exists() else ""
                    leases.update(text, time.time(), time.monotonic())
                data, (sender, _) = s.recvfrom(2048)
                leases.heard(data, sender)
            except TimeoutError:
                continue
            except (OSError, ValueError, RecursionError) as e:
                print(f"records not compared: {e}", flush=True)
                time.sleep(POLL_S)


def main() -> None:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description="One address record for each phone")
    p.add_argument("--node", type=Path, default=Path("/etc/fml-ftx/node.json"))
    p.add_argument("--leases", type=Path, default=Path("/var/lib/misc/dnsmasq.leases"))
    a = p.parse_args()
    run(a.node, a.leases)


if __name__ == "__main__":
    main()
