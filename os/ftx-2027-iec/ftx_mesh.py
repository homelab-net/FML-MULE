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
import time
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
SYSTEMCTL = "/usr/bin/systemctl"
#: A supplicant that has run this long without its radio gaining carrier is
#: started again. A mesh point has carrier once it has joined, even alone.
STUCK_S = 60.0
#: batman-adv's per-interface hop penalty (0 to 255), by radio driver; every
#: other member keeps 0. BATMAN_IV ranks links by packet loss, not speed, so a
#: clean HaLow link beat a 5 GHz link that lost 5 %. The Program Owner's order
#: (2026-12-19) is 5 GHz, then HaLow. In virtual links on a Pi (batman-adv
#: 2025.4), 128 kept the fast link at 20 % loss and left it at 35 %; 64 left it
#: at 20 %. A bench value: no HaLow radio has run yet (O-15).
HOP_PENALTY = {"morse": 128}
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


def stuck(
    radios: Sequence[str], links: Inventory, age: Callable[[str], float | None]
) -> list[str]:
    """Return radios whose supplicant has run long enough but never joined.

    On 2026-12-18 NetworkManager took a joined radio. wpa_supplicant then
    logged "Avoiding join because we already joined a mesh group" for five
    hours. ``age`` is None while the supplicant is not running, so a radio
    somebody stopped stays stopped.
    """
    flags = {x.get("ifname"): x.get("flags") for x in links}
    return [
        name
        for name in radios
        if isinstance(flags.get(name), list)
        and "LOWER_UP" not in flags[name]
        and (age(name) or 0.0) >= STUCK_S
    ]


def supplicant_age(name: str) -> float | None:
    """Seconds since this radio's supplicant started; None if it is not active."""
    out = subprocess.run(  # noqa: S603
        [
            SYSTEMCTL,
            "show",
            f"wpa_supplicant@{name}.service",
            "-p",
            "ActiveState",
            "-p",
            "ActiveEnterTimestampMonotonic",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if values.get("ActiveState") != "active":
        return None
    started = int(values.get("ActiveEnterTimestampMonotonic") or 0)
    return time.clock_gettime(time.CLOCK_MONOTONIC) - started / 1e6


def restart(name: str) -> None:
    """Start one radio's supplicant again."""
    print(f"{name}: no mesh after {STUCK_S:.0f} s, restarting its supplicant")
    subprocess.run(  # noqa: S603
        [SYSTEMCTL, "restart", "--no-block", f"wpa_supplicant@{name}.service"],
        check=False,
    )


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


def hop_penalty(name: str) -> int | None:
    """Return the interface's hop penalty, or None when batctl cannot say."""
    result = subprocess.run(  # noqa: S603
        [BATCTL, "hardif", name, "hop_penalty"],
        capture_output=True,
        text=True,
        check=False,
    )
    text = result.stdout.strip()
    return int(text) if result.returncode == 0 and text.isdigit() else None


def set_hop_penalty(name: str, value: int) -> None:
    """Rank one mesh member; a refusal is printed and tried again next run."""
    result = subprocess.run(  # noqa: S603
        [BATCTL, "hardif", name, "hop_penalty", str(value)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"{name}: hop penalty {value} refused: {result.stderr.strip()}")


def rank(
    node: dict[str, Any],
    links: Inventory,
    read: Callable[[str], int | None] = hop_penalty,
    update: Callable[[str, int], None] = set_hop_penalty,
) -> None:
    """Give each radio in bat0 its place in the link order (HOP_PENALTY).

    The kernel forgets the value when an interface goes away, so every run
    checks it.
    """
    members = {x.get("ifname") for x in links if x.get("master") == MESH}
    drivers = node.get("mesh_drivers", {})
    for name in node.get("mesh_links", []):
        if name not in members:
            continue
        wanted = HOP_PENALTY.get(drivers.get(name, ""), 0)
        if read(name) not in (None, wanted):
            update(name, wanted)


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
    MANIFEST = Path(sys.argv[1] if len(sys.argv) > 1 else "/etc/fml-ftx/node.json")
    for radio in stuck(
        json.loads(MANIFEST.read_text()).get("mesh_links", []),
        inventory(),
        supplicant_age,
    ):
        restart(radio)
    reconcile(MANIFEST)
    rank(json.loads(MANIFEST.read_text()), inventory())
