"""Say how far each person has come in joining, for the people list (B-36).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). OpenTAKServer's own
``last_status`` is not used: four synthetic phones still read ``Connected`` a
minute after they had closed (Pi 4 host, 2026-12-18). The kernel's connection
table says which addresses hold a TAK connection now, ftx_presence.py which TAK
app sent a position from each address, and OpenTAKServer whose app that is.
"""

from __future__ import annotations

import ipaddress
import json
import urllib.parse
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import ftx_go
import ftx_where

NOT_JOINED = "not joined yet"
AWAY = "not connected now"
CONNECTED = "connected"
#: The order in the list: whoever may need help first.
ORDER = (NOT_JOINED, AWAY, CONNECTED)
#: Each node has addresses of its own in this much of the network, phones do not.
NODES_PREFIX = 24
#: The most the TAK server gives at once, in an order that holds between pages.
PAGE = {"per_page": 100, "sort_by": "uid"}
#: Stop reading the device list here: more pages than an exercise has devices.
MOST_PAGES = 50


def owners(get: Callable[[str], Any]) -> dict[str, str]:
    """Return whose each TAK app is, uid to user name, from every page of the list."""
    found: dict[str, str] = {}
    for page in range(1, MOST_PAGES + 1):
        # OTS 1.8.4 api.get_euds and extensions paginate(): 1-based pages.
        got = get("/api/eud?" + urllib.parse.urlencode({**PAGE, "page": page}))
        if not isinstance(got, dict) or not isinstance(got.get("results"), list):
            raise ValueError("the device list could not be read")
        for device in got["results"]:
            uid, name = device.get("uid"), device.get("username")
            if uid and name:
                found[str(uid)] = str(name)
        if page >= int(got.get("total_pages") or 1):
            break
    return found


def states(
    names: Iterable[str], owner: dict[str, str], online: Iterable[str]
) -> dict[str, str]:
    """Return each person's state; one connected device is enough."""
    joined = set(owner.values())
    now = {owner[uid] for uid in online if uid in owner}
    return {
        n: CONNECTED if n in now else AWAY if n in joined else NOT_JOINED for n in names
    }


def silent(peers: Iterable[str], known: Iterable[str], own: str) -> int:
    """Count the phones on TAK that have sent no position; the nodes are left out."""
    nodes = ipaddress.ip_network(f"{own}/{NODES_PREFIX}", strict=False)
    return sum(
        1
        for a in set(peers) - set(known)
        if not (ip := ipaddress.ip_address(a)).is_loopback and ip not in nodes
    )


def read(
    names: Iterable[str],
    get: Callable[[str], Any],
    node: Path = Path("/etc/fml-ftx/node.json"),
    table: Callable[[], str] = Path("/proc/net/tcp").read_text,
    users: Callable[[], dict[str, str]] = ftx_where.tak_users,
) -> tuple[dict[str, str], int]:
    """Return each person's state, and how many phones have sent no position."""
    own = str(json.loads(node.read_text("utf-8"))["address"])
    peers, here = ftx_go.connections(table())[1], users()
    online = [here[a] for a in peers if a in here]
    return states(names, owners(get), online), silent(peers, here, own)
