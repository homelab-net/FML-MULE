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

import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import ftx_first
import ftx_lend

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
#: Where an access node's route to the host is written for the map sync
#: (ftx_setup.py host_bearer), which runs as user ftx-setup: batman-adv's
#: originator and translation table dumps need CAP_NET_ADMIN
#: (net/batman-adv/netlink.c, GENL_UNS_ADMIN_PERM). Read with ROUTE_MAX_AGE_S
#: there, three runs of this timer.
ROUTE_FILE = Path("/run/fml-ftx/route-to-host.json")
#: batctl translate sends one UDP packet to resolve the host's address and
#: waits up to five times 200 ms (batctl functions.c, resolve_mac).
BATCTL_TIMEOUT_S = 10.0
#: ip and systemctl answer over netlink and D-Bus in well under a second. The
#: limits only end a call that hangs, so the next timer run can try again:
#: subprocess.run(): "If the timeout expires, the child process will be killed
#: and waited for. The TimeoutExpired exception will be re-raised".
IP_TIMEOUT_S = 10.0
SYSTEMCTL_TIMEOUT_S = 10.0
#: What a radio link costs beside a cable, out of 255 (batctl hardif hop_penalty).
#: Program Owner, 2026-12-22: "if they are connected via physical LAN or
#: Ethernet that is the path that should be used". BATMAN_IV scores a link by
#: loss, not speed, so a clean radio link ties with a cable and either could
#: carry the traffic.
RADIO_PENALTY = 30
#: HaLow costs more, so the ALFA Wi-Fi link is used while it is sound: on
#: 2026-12-25 HaLow carried about 4 Mbit/s and the ALFA link about 100, and a tie
#: could have sent everything over HaLow. High enough to hold through some loss
#: on the ALFA link; HaLow takes over once that link loses much more.
HALOW_PENALTY = 120
#: The driver ftx_render.MESH_DRIVERS writes in node.json for a HaLow radio.
HALOW_DRIVER = "morse"
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
Inventory = list[dict[str, Any]]


def changes(configured: Sequence[str], links: Inventory) -> list[list[str]]:
    """Keep admin-down distinct from medium loss or an unknown state."""
    known = {
        link["ifname"]: link
        for link in links
        if link.get("ifname") in configured and isinstance(link.get("flags"), list)
    }
    # A dormant link has LOWER_UP and NO-CARRIER both: it is not running yet.
    # Read as ready, it joined bat0 and then, as its own survivor, left it.
    ready = {
        name
        for name, link in known.items()
        if {"UP", "LOWER_UP"}.issubset(link["flags"])
        and "NO-CARRIER" not in link["flags"]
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
    try:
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
            timeout=SYSTEMCTL_TIMEOUT_S,
        ).stdout
    except subprocess.TimeoutExpired:
        return None
    values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if values.get("ActiveState") != "active":
        return None
    started = int(values.get("ActiveEnterTimestampMonotonic") or 0)
    return time.clock_gettime(time.CLOCK_MONOTONIC) - started / 1e6


def restart(name: str) -> None:
    """Start one radio's supplicant again."""
    print(f"{name}: no mesh after {STUCK_S:.0f} s, restarting its supplicant")
    try:
        subprocess.run(  # noqa: S603
            [SYSTEMCTL, "restart", "--no-block", f"wpa_supplicant@{name}.service"],
            check=False,
            timeout=SYSTEMCTL_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        print(f"{name}: restart not confirmed in {SYSTEMCTL_TIMEOUT_S:.0f} s")


def inventory() -> Inventory:
    """Read flags and master in one iproute2 netlink dump in our namespace."""
    return json.loads(
        subprocess.check_output([IP, "-j", "link", "show"], timeout=IP_TIMEOUT_S)  # noqa: S603
    )


def primary_interface() -> str | None:
    """Return bat0's primary interface, or None when batctl cannot say.

    batctl's originator table opens with "MainIF/MAC: <name>/<mac>", read over
    batman-adv's generic netlink. Package batctl. With no primary interface it
    prints an error instead.
    """
    try:
        result = subprocess.run(  # noqa: S603
            [BATCTL, "meshif", MESH, "originators"],
            capture_output=True,
            text=True,
            check=False,
            timeout=BATCTL_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return None
    head = result.stdout.split("\n", 1)[0]
    if result.returncode != 0 or "MainIF/MAC: " not in head:
        return None
    return head.split("MainIF/MAC: ", 1)[1].split("/", 1)[0] or None


def apply(args: list[str]) -> None:
    """Change only the configured interface membership."""
    subprocess.run(  # noqa: S603
        [IP, "link", "set", "dev", *args], check=True, timeout=IP_TIMEOUT_S
    )


def _hardif(name: str, *args: str) -> str | None:
    """Return batctl's answer about one member's hop penalty, or None."""
    try:
        result = subprocess.run(  # noqa: S603
            [BATCTL, "hardif", name, "hop_penalty", *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=BATCTL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def radio_penalties(node: dict[str, Any]) -> dict[str, int]:
    """Return each mesh radio's penalty, by its driver in the manifest."""
    drivers = node.get("mesh_drivers") or {}
    return {
        name: HALOW_PENALTY if drivers.get(name) == HALOW_DRIVER else RADIO_PENALTY
        for name in node.get("mesh_links", [])
    }


def prefer_faster(
    penalties: dict[str, int],
    links: Inventory,
    batctl: Callable[..., str | None] = _hardif,
) -> list[str]:
    """Give each radio in bat0 its penalty; return those that refused it.

    Checked every run: a member that left bat0 comes back with none.
    """
    members = {x.get("ifname") for x in links if x.get("master") == MESH}
    return [
        name
        for name, penalty in penalties.items()
        if name in members
        and batctl(name) != str(penalty)
        and batctl(name, str(penalty)) is None
    ]


def reconcile(
    manifest: Path,
    read: Callable[[], Inventory] = inventory,
    update: Callable[[list[str]], None] = apply,
    primary: Callable[[], str | None] = primary_interface,
) -> list[list[str]]:
    """Leave every interface untouched until the anchor is a member of bat0.

    Return the changes that failed. A change that fails is reported and the
    rest still run: stopping there left the members the reorder had already
    detached out of bat0 until the next run. The second pass reads the links
    again, so it puts back a member whose return failed once it is ready.
    """
    node = json.loads(manifest.read_text())
    configured = list(node.get("mesh_links", []))
    if node.get("uplink_interface"):
        configured.append(node["uplink_interface"])
    # A link lent for internet stays out of the mesh until it is given back.
    configured = [name for name in configured if name != ftx_lend.lent()]
    links = read()
    if not any(x.get("ifname") == ANCHOR and x.get("master") == MESH for x in links):
        return []
    failed: list[list[str]] = []

    def run(actions: list[list[str]]) -> None:
        for args in actions:
            try:
                update(args)
            except (OSError, subprocess.SubprocessError) as e:
                print(f"ip link set dev {' '.join(args)}: {e}", file=sys.stderr)
                failed.append(args)

    run(reorder(links, primary()))
    run(changes(configured, read()))
    return failed


def originator_interface(table: str, originator: str) -> str | None:
    """Return the interface of the best route to originator, or None.

    table is `batctl meshif bat0 originators`: one line per originator and
    neighbour, the best marked "*", the outgoing interface last in brackets
    (batctl originators.c: " %c <originator> <last seen> (<quality>)
    <next hop> [%10s]").
    """
    for line in table.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] != "*" or parts[1].lower() != originator:
            continue
        tail = line.rstrip()
        if tail.endswith("]") and "[" in tail:
            return tail[tail.rindex("[") + 1 : -1].strip() or None
    return None


def _batctl(*args: str) -> str | None:
    """Return batctl's output for bat0, or None when it cannot answer."""
    try:
        result = subprocess.run(  # noqa: S603
            [BATCTL, "meshif", MESH, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=BATCTL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def route_interface(
    host: str, batctl: Callable[..., str | None] = _batctl
) -> str | None:
    """Return the interface the best route to host leaves by, or None.

    batctl translate names the originator that announces host's address;
    the originator table names the interface of the best route to it. Only
    the first hop: the path beyond the next hop is not known here.
    """
    words = (batctl("translate", host) or "").split()
    originator = words[0].lower() if words else ""
    if not MAC.fullmatch(originator):
        return None
    return originator_interface(batctl("originators") or "", originator)


def publish_route(
    node: dict[str, Any],
    path: Path = ROUTE_FILE,
    find: Callable[[str], str | None] = route_interface,
    now: Callable[[], float] = lambda: time.clock_gettime(time.CLOCK_BOOTTIME),
) -> None:
    """Write an access node's route to the host for the map sync to read."""
    if node.get("role") != "access" or not node.get("authority"):
        return
    reading = {"interface": find(node["authority"]), "boottime": now()}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(reading) + "\n")
    tmp.chmod(0o644)
    os.replace(tmp, path)


def node_network(node: dict[str, Any]) -> str:
    """Return the first 256 addresses, which only nodes have; "" when not known.

    The same range as ftx_render.py's node_addresses.
    """
    try:
        network = ipaddress.IPv4Network(node["network"])
    except (KeyError, ValueError):
        return ""
    return f"{network.network_address}/24"


if __name__ == "__main__":
    MANIFEST = Path(sys.argv[1] if len(sys.argv) > 1 else "/etc/fml-ftx/node.json")
    for radio in stuck(
        json.loads(MANIFEST.read_text()).get("mesh_links", []),
        inventory(),
        supplicant_age,
    ):
        restart(radio)
    FAILED = reconcile(MANIFEST)
    PENALTIES = radio_penalties(json.loads(MANIFEST.read_text()))
    for radio in prefer_faster(PENALTIES, inventory()):
        print(f"{radio}: hop penalty not set, a faster link may not be preferred")
    NODES = node_network(json.loads(MANIFEST.read_text()))
    for name in ftx_first.mark(inventory(), nodes=NODES):
        print(f"{name}: chat is not sent ahead of downloads here", file=sys.stderr)
    try:
        publish_route(json.loads(MANIFEST.read_text()))
    except OSError as e:  # the sync then reads an old or no route, and waits
        print(f"route to the host not written: {e}", file=sys.stderr)
    # The unit shows failed, as it did when the first failed change stopped it.
    sys.exit(1 if FAILED else 0)
