"""Recover configured FTX radio membership on either node (B-24).

Leave link activation and association to networkd and wpa_supplicant.
Only detach a down member when a configured alternative has carrier.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

# FML-ADR-053 and FML-ADR-056. Preserve the existing BATMAN_IV device,
# its address and its bridge membership when a hard interface stops.
MESH = "bat0"
IP = "/usr/sbin/ip"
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


def inventory() -> Inventory:
    """Read flags and master in one iproute2 netlink dump in our namespace."""
    return json.loads(subprocess.check_output([IP, "-j", "link", "show"]))  # noqa: S603


def apply(args: list[str]) -> None:
    """Change only the configured interface membership."""
    subprocess.run([IP, "link", "set", "dev", *args], check=True)  # noqa: S603


def reconcile(
    manifest: Path,
    read: Callable[[], Inventory] = inventory,
    update: Callable[[list[str]], None] = apply,
) -> None:
    """Leave interfaces untouched if inventory fails."""
    configured = json.loads(manifest.read_text()).get("mesh_links", [])
    if len(configured) >= 2:
        for args in changes(configured, read()):
            update(args)


if __name__ == "__main__":
    reconcile(Path("/etc/fml-ftx/node.json"))
