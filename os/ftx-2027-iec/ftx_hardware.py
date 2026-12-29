#!/usr/bin/env python3
"""Find a node's radios and ports, and suggest a job for each (FTX backlog B-28).

Until this, setup knew our own parts by name: phones on ``wlan0``, the cable on
``eth0``, the link between nodes on one chip's driver. Now an ordinary Wi-Fi adapter
is judged by what Linux says it can do. HaLow is still known by its driver: it needs
its own programs and packet size (ftx_render.MESH_MTU), which no ability list shows.

    ftx_hardware.py show      say what is here and what it would be used for
    ftx_hardware.py phones    print the adapter for phones; exit 1 with the reason
    ftx_hardware.py cable     print the network port

"Should work" means the driver offers the job. Only a part in TESTED has done it on a
bench. EXPERIMENTAL TRACK, docs/experiments/ftx-2027-iec/.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import ftx_render  # noqa: E402

from mule.sysfs import NETWORK_ROOT, network_modules  # noqa: E402

IW = "/usr/sbin/iw"
IW_TIMEOUT_S = 5
HALOW = ftx_render.MESH_DRIVERS["halow"]
MESH_WIFI = ftx_render.MESH_DRIVERS["wifi"]
#: Driver -> the job it has done on our bench, for "tested" and for the order in which
#: adapters are suggested. docs/experiments/ftx-2027-iec/HARDWARE.md has the evidence.
TESTED = {"brcmfmac": "phones", MESH_WIFI: "mesh", HALOW: "halow"}
#: The kernel's name for an Ethernet-like interface (if_arp.h, ARPHRD_ETHER).
ETHERNET = "1"
#: The access point's channel must be one the adapter has; 2.4 GHz has these three.
PHONE_CHANNELS = frozenset(ftx_render.CHANNELS_24)

_CHANNEL = re.compile(r"^\s+\* [\d.]+ MHz \[(\d+)\](.*)$", re.M)
_MODES = re.compile(r"^\tSupported interface modes:\n((?:\t\t \* .+\n?)+)", re.M)


class ChoiceError(ValueError):
    """A job was given to a part that cannot do it; the message is for the page."""


@dataclass(frozen=True)
class Ability:
    """What Linux says one adapter can do."""

    phones: bool
    mesh: bool
    channels: frozenset[int]


@dataclass(frozen=True)
class Radio:
    """One Wi-Fi or HaLow adapter. ``can`` is None when Linux did not say."""

    name: str
    driver: str
    address: str
    bus: str
    can: Ability | None

    @property
    def halow(self) -> bool:
        """Whether this is the HaLow radio."""
        return self.driver == HALOW

    def can_host_phones(self) -> bool:
        """Whether it can make the phones' Wi-Fi network."""
        if self.halow:
            return False
        if self.can is None:
            return TESTED.get(self.driver) is not None or self.name == "wlan0"
        return self.can.phones and bool(self.can.channels & PHONE_CHANNELS)

    def can_mesh(self, channel: int | None = None) -> bool:
        """Whether it can link to another node by ordinary Wi-Fi on this channel."""
        if self.halow:
            return False
        if self.can is None:
            return self.driver == MESH_WIFI
        return self.can.mesh and (channel is None or channel in self.can.channels)


@dataclass(frozen=True)
class Found:
    """Everything a node has that setup can give a job."""

    radios: tuple[Radio, ...]
    ports: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    """A job for each part, in the node file's own terms."""

    phones: str | None
    cable: str | None
    links: tuple[dict[str, str], ...]
    notes: tuple[str, ...]


def parse_iw(text: str) -> Ability:
    """Read ``iw phy NAME info``.

    Only the list under "Supported interface modes" counts. The same words also
    stand under "software interface modes" and in the combinations.
    """
    found = _MODES.search(text)
    modes = {m.strip()[2:] for m in found[1].splitlines()} if found else set()
    channels = {int(n) for n, rest in _CHANNEL.findall(text) if "disabled" not in rest}
    return Ability("AP" in modes, "mesh point" in modes, frozenset(channels))


def ask_iw(phy: str) -> str | None:
    """Return what ``iw`` says about one adapter, or None if it cannot say."""
    try:
        done = subprocess.run(  # noqa: S603
            [IW, "phy", phy, "info"],
            capture_output=True,
            text=True,
            check=False,
            timeout=IW_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 and done.stdout else None


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""  # unplugged between two reads, or not a file this kernel has


def _driver(here: Path) -> str | None:
    """Name the driver behind an interface that has no module, or None without one.

    A driver built into the kernel has no module: the Pi 4's own network port. An
    interface with no driver at all is one that software made, such as a bridge.
    """
    try:
        return (here / "device/driver").readlink().name
    except OSError:
        return None


def scan(
    root: Path = NETWORK_ROOT, ask: Callable[[str], str | None] = ask_iw
) -> Found | None:
    """List this node's radios and network ports, or None if they cannot be read."""
    modules = network_modules(root)
    if modules is None:
        return None
    radios, ports = [], []
    for name, driver in modules.items():
        here = root / name
        driver = driver or _driver(here)
        if driver is None or _read(here / "type") not in ("", ETHERNET):
            continue
        phy = _read(here / "phy80211/name")
        # Without phy80211 the kernel does not call it a radio, but a known driver is.
        if phy or driver in TESTED:
            said = ask(phy) if phy else None
            radios.append(
                Radio(
                    name=name,
                    driver=driver,
                    address=_read(here / "phy80211/macaddress"),
                    bus=(here / "device/subsystem").resolve().name,
                    can=parse_iw(said) if said else None,
                )
            )
        else:
            ports.append(name)
    return Found(tuple(radios), tuple(sorted(ports, key=_port_order)))


def _port_order(name: str) -> tuple[bool, str]:
    # A USB port's name holds its address (enx...): the built-in one comes first.
    return name.startswith("enx"), name


def link_for(radio: Radio, found: Found) -> dict[str, str]:
    """Return the node file's entry for this radio as a link between nodes.

    The known adapter keeps the entry it always had, so a node already set up
    renders the same files. Any other, or one of two on the same driver (B-38),
    is tied to its own address: the driver no longer tells which one is meant.
    """
    if radio.halow:
        return {"interface": radio.name, "bearer": "halow"}
    alone = sum(r.driver == radio.driver for r in found.radios) == 1
    # With no address to go by, the driver is still what a node used before B-38.
    if radio.driver == MESH_WIFI and (alone or not radio.address):
        return {"interface": radio.name, "bearer": "wifi"}
    return {
        "interface": ftx_render.MESH_NAMES["wifi"],
        "bearer": "wifi",
        "driver": radio.driver,
        "address": radio.address,
    }


def _best_phones(radios: list[Radio], channel: int | None) -> Radio | None:
    able = [r for r in radios if r.can_host_phones()]
    # Keep an adapter that can also link nodes free for that, if another can host.
    return min(
        able,
        key=lambda r: (
            r.can_mesh(channel),
            TESTED.get(r.driver) != "phones",
            r.bus == "usb",
            r.name,
        ),
        default=None,
    )


def suggest(found: Found, mesh_channel: int | None = None) -> Plan:
    """Give each part the job that fits it best, and say what has none."""
    notes = []
    wifi = [r for r in found.radios if not r.halow]
    phones = _best_phones(wifi, mesh_channel)
    if phones is None:
        notes.append(
            "No adapter here can make a Wi-Fi network for phones."
            if not wifi
            else f"{wifi[0].name} cannot make a Wi-Fi network for phones."
        )
    spare = [r for r in wifi if r is not phones and r.can_mesh(mesh_channel)]
    spare.sort(key=lambda r: (TESTED.get(r.driver) != "mesh", r.address, r.name))
    links = []
    halow = [r for r in found.radios if r.halow]
    if len(halow) == 1:
        links.append(link_for(halow[0], found))
    elif halow:
        notes.append("Two HaLow radios are plugged in. Leave one, then look again.")
    if spare:
        links.append(link_for(spare[0], found))
    if not found.ports:
        notes.append("No network port was found. Nodes can link by radio only.")
    return Plan(
        phones=phones.name if phones else None,
        cable=found.ports[0] if found.ports else None,
        links=tuple(links),
        notes=tuple(notes),
    )


def choose(
    found: Found,
    *,
    phones: str = "",
    mesh: str = "",
    cable: str = "",
    mesh_channel: int | None = None,
) -> Plan:
    """Turn a person's choice into a plan, or say why it cannot work.

    An empty job is left without a part. HaLow is not a choice: a HaLow radio has
    one job, and is used when there is exactly one.
    """
    radios = {r.name: r for r in found.radios}
    for name in filter(None, (phones, mesh)):
        if name not in radios and name not in found.ports:
            raise ChoiceError(f"{name} is not plugged in. Look again, then choose.")
    if phones and phones == mesh:
        raise ChoiceError(f"{phones} cannot do two jobs. Choose another for one.")
    if phones and radios.get(phones) and radios[phones].halow:
        raise ChoiceError(f"{phones} is a HaLow radio, which phones cannot use.")
    if phones and not (phones in radios and radios[phones].can_host_phones()):
        raise ChoiceError(f"{phones} cannot make a Wi-Fi network for phones.")
    if mesh and not (mesh in radios and radios[mesh].can_mesh(mesh_channel)):
        raise ChoiceError(f"{mesh} cannot link to another node by Wi-Fi.")
    if cable and cable not in found.ports:
        raise ChoiceError(f"{cable} is not a port for a network cable.")
    plan = suggest(found, mesh_channel)
    links = [x for x in plan.links if x["bearer"] == "halow"]
    if mesh:
        links.append(link_for(radios[mesh], found))
    return Plan(phones or None, cable or None, tuple(links), ())


def describe(radio: Radio, mesh_channel: int | None = None) -> str:
    """Say in a few plain words what one adapter can do."""
    if radio.halow:
        return "HaLow, long range between nodes. Tested."
    jobs = [
        text
        for can, text in (
            (radio.can_host_phones(), "Wi-Fi for phones"),
            (radio.can_mesh(mesh_channel), "link to another node"),
        )
        if can
    ]
    if not jobs:
        return "Can join a network but cannot make one, so it is not used."
    word = "Tested." if radio.driver in TESTED else "Should work, not tested by us."
    said = " or ".join(jobs)
    return f"{said[0].upper()}{said[1:]}. {word}"


def main(
    argv: list[str],
    root: Path = NETWORK_ROOT,
    ask: Callable[[str], str | None] = ask_iw,
) -> int:
    """Command-line entry point, for install.sh and for a person at the node."""
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("what", choices=["show", "phones", "cable"])
    a = p.parse_args(argv)
    found = scan(root, ask)
    if found is None:
        print("this node's network adapters could not be read", file=sys.stderr)
        return 1
    plan = suggest(found)
    if a.what != "show":
        name = plan.phones if a.what == "phones" else plan.cable
        if name:
            print(name)
            return 0
        print(" ".join(plan.notes), file=sys.stderr)
        return 1
    for r in found.radios:
        print(f"{r.name} ({r.driver}): {describe(r)}")
    for port in found.ports:
        print(f"{port}: network port")
    print(f"phones: {plan.phones or 'none'}; cable: {plan.cable or 'none'}; links:")
    for link in plan.links:
        print(f"  {link['bearer']} on {link['interface']}")
    for note in plan.notes:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
