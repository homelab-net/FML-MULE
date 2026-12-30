"""Ask for a .local name by multicast DNS, as a phone does, and print the answers.

Usage: python3 mdns_ask.py NAME FROM_ADDRESS [SECONDS]

Sends one standard query (RFC 6762 section 5.2, from port 5353 to 224.0.0.251)
for NAME's IPv4 address from FROM_ADDRESS, listens for SECONDS (default 3), and
prints one line per distinct address answered, sorted. Used by bridge-filter.sh
in a phone's network namespace. Test tooling: answers nothing for a node.
"""

from __future__ import annotations

import socket
import struct
import sys
import time

GROUP, PORT = "224.0.0.251", 5353
TYPE_A, CLASS_IN = 1, 1


def query(name: str) -> bytes:
    """Return a one-question query for name's A record."""
    labels = b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
    return (
        struct.pack("!6H", 0, 0, 1, 0, 0, 0)
        + labels
        + b"\0"
        + struct.pack("!2H", TYPE_A, CLASS_IN)
    )


def read_name(msg: bytes, at: int) -> tuple[str, int]:
    """Return the name at offset at, following compression, and the next offset."""
    parts, end, hops = [], None, 0
    while True:
        n = msg[at]
        if n & 0xC0 == 0xC0:
            end = at + 2 if end is None else end
            at = ((n & 0x3F) << 8) | msg[at + 1]
            hops += 1
            if hops > 20:
                raise ValueError("loop")
            continue
        if n == 0:
            return ".".join(parts), (at + 1 if end is None else end)
        parts.append(msg[at + 1 : at + 1 + n].decode())
        at += 1 + n


def answers(msg: bytes, name: str) -> list[str]:
    """Return the IPv4 addresses that a response gives for name."""
    _, flags, qd, an, ns, ar = struct.unpack("!6H", msg[:12])
    if not flags & 0x8000:
        return []  # a query, maybe our own
    at = 12
    for _ in range(qd):
        _, at = read_name(msg, at)
        at += 4
    out = []
    for _ in range(an + ns + ar):
        owner, at = read_name(msg, at)
        rtype, rclass, _, size = struct.unpack("!2HIH", msg[at : at + 10])
        at += 10
        if owner.lower() == name.lower() and rtype == TYPE_A and rclass & 0x7FFF == 1:
            out.append(socket.inet_ntoa(msg[at : at + 4]))
        at += size
    return out


def main(argv: list[str]) -> int:
    """Ask once and print what came back."""
    name, source = argv[0], argv[1]
    wait = float(argv[2]) if len(argv) > 2 else 3.0
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", PORT))
    member = socket.inet_aton(GROUP) + socket.inet_aton(source)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, member)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(source))
    s.sendto(query(name), (GROUP, PORT))
    seen: set[str] = set()
    end = time.monotonic() + wait
    while (left := end - time.monotonic()) > 0:
        s.settimeout(left)
        try:
            msg, _ = s.recvfrom(9000)
        except TimeoutError:
            break
        try:
            seen.update(answers(msg, name))
        except (ValueError, IndexError, struct.error, UnicodeDecodeError):
            continue
    for a in sorted(seen):
        print(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
