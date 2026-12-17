"""Recover configured FTX radio membership on either node (B-24).

Leave link activation and association to networkd and wpa_supplicant.
Only detach a down member when a configured alternative has carrier.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mule.sysfs import network_modules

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


def matched_radios(
    node: dict[str, Any], modules: dict[str, str | None] | None
) -> list[str]:
    """Return only configured names backed by their expected driver module."""
    expected = node.get("mesh_drivers")
    names = node.get("mesh_links")
    if not isinstance(expected, dict) or not isinstance(names, list) or not modules:
        return []
    return [
        name
        for name in names
        if isinstance(name, str)
        and modules.get(name)
        and modules[name] == expected.get(name)
    ]


def reconcile(
    manifest: Path,
    read: Callable[[], Inventory] = inventory,
    update: Callable[[list[str]], None] = apply,
    *,
    read_modules: Callable[[], dict[str, str | None] | None] = network_modules,
) -> None:
    """Leave interfaces untouched if inventory fails."""
    node = json.loads(manifest.read_text())
    links = node.get("mesh_links")
    if isinstance(links, list) and len(links) >= 2:
        inventory_rows = read()
        configured = matched_radios(node, read_modules())
        for args in changes(configured, inventory_rows):
            update(args)


def main(args: list[str], manifest: Path = Path("/etc/fml-ftx/node.json")) -> int:
    """Check a supplicant instance without changing links, or run the timer."""
    if not args:
        reconcile(manifest)
        return 0
    if len(args) != 2 or args[0] != "--check-driver":
        raise SystemExit("usage: ftx_mesh.py [--check-driver INTERFACE]")
    node = json.loads(manifest.read_text())
    if args[1] not in matched_radios(node, network_modules()):
        print(
            "FTX driver mismatch or unavailable. Check the adapter and configuration."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
