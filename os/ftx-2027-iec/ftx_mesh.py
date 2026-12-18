"""Keep the FTX node's batman-adv members in order on either node (B-13, B-24).

networkd creates bat0 and its peerless anchor and adds only the anchor. This
script adds the Ethernet uplink and the radio mesh links once each has
carrier. Link activation and association stay with networkd and
wpa_supplicant. A member that goes down is detached only when another
configured member carries the mesh.

Why the anchor: a BATMAN_IV node's originator address is its primary
interface's MAC, and Linux net/batman-adv/hard-interface.c makes the primary
the first active member: "if (!primary_if)" then
"batadv_primary_if_select(bat_priv, hard_iface);". When that member goes
down the node takes a new originator address, and its peers keep the old one,
with its last link quality, until it is purged ("#define BATADV_PURGE_TIMEOUT
200000", net/batman-adv/main.h, in milliseconds). Clients behind the node can
be routed to the old address meanwhile and are lost: the WAN-independent data
flow test failed this way at "halow stopped", and the cable fallback in
mesh-hwsim.sh the same way. A dummy interface never loses carrier, so as the
first member it keeps the originator address fixed whichever radio drops.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

# FML-ADR-053 and FML-ADR-056. Preserve the existing BATMAN_IV device,
# its address and its bridge membership when a hard interface stops.
MESH = "bat0"
#: The peerless first member that holds the originator address
#: (templates/anchor.netdev).
ANCHOR = "bat0anchor"
IP = "/usr/sbin/ip"
BATCTL = "/usr/sbin/batctl"
Inventory = list[dict[str, Any]]


def changes(configured: Sequence[str], links: Inventory) -> list[list[str]]:
    """Keep admin-down distinct from medium loss or an unknown state."""
    known = {
        link["ifname"]: link
        for link in links
        if link.get("ifname") in configured and isinstance(link.get("flags"), list)
    }
    ready = {
        name
        for name, link in known.items()
        if {"UP", "LOWER_UP"}.issubset(link["flags"])
    }
    survivor = any(known[name].get("master") == MESH for name in ready)
    actions = []
    for name, link in known.items():
        if name in ready and link.get("master") is None:
            actions.append([name, "master", MESH])
        elif (
            survivor
            and link.get("master") == MESH
            and ("UP" not in link["flags"] or "NO-CARRIER" in link["flags"])
        ):
            actions.append([name, "nomaster"])
    return actions


def reorder(links: Inventory, primary: str | None) -> list[list[str]]:
    """Make the anchor primary: detach every other member, then add them back.

    Nothing to do while the anchor is primary, and nothing is done while it is
    absent or the primary is unknown (``None``).
    """
    members = [x["ifname"] for x in links if x.get("master") == MESH]
    if ANCHOR not in members or primary in (None, ANCHOR):
        return []
    others = [m for m in members if m != ANCHOR]
    return [[m, "nomaster"] for m in others] + [[m, "master", MESH] for m in others]


def inventory() -> Inventory:
    """Read flags and master in one iproute2 netlink dump in our namespace."""
    return json.loads(subprocess.check_output([IP, "-j", "link", "show"]))  # noqa: S603


def primary_interface() -> str | None:
    """Return bat0's primary interface, or None when batctl cannot say.

    batctl's originator table opens with "MainIF/MAC: <name>/<mac>", read over
    batman-adv's generic netlink. Package batctl. With no primary interface it
    prints an error instead.
    """
    result = subprocess.run(  # noqa: S603
        [BATCTL, "meshif", MESH, "originators"],
        capture_output=True,
        text=True,
        check=False,
    )
    head = result.stdout.split("\n", 1)[0]
    if result.returncode != 0 or "MainIF/MAC: " not in head:
        return None
    return head.split("MainIF/MAC: ", 1)[1].split("/", 1)[0] or None


def apply(args: list[str]) -> None:
    """Change only the configured interface membership."""
    subprocess.run([IP, "link", "set", "dev", *args], check=True)  # noqa: S603


def reconcile(
    manifest: Path,
    read: Callable[[], Inventory] = inventory,
    update: Callable[[list[str]], None] = apply,
    primary: Callable[[], str | None] = primary_interface,
) -> None:
    """Leave every interface untouched until the anchor is a member of bat0."""
    node = json.loads(manifest.read_text())
    configured = list(node.get("mesh_links", []))
    if node.get("uplink_interface"):
        configured.append(node["uplink_interface"])
    links = read()
    if not any(x.get("ifname") == ANCHOR and x.get("master") == MESH for x in links):
        return
    for args in reorder(links, primary()):
        update(args)
    for args in changes(configured, read()):
        update(args)


if __name__ == "__main__":
    reconcile(Path(sys.argv[1] if len(sys.argv) > 1 else "/etc/fml-ftx/node.json"))
