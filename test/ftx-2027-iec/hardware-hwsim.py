#!/usr/bin/env python3
"""Ask the setup page's finder about adapters with chosen abilities (FTX B-28).

For a Linux VM with ``mac80211_hwsim`` and ``iw``, as root; not CI. The kernel makes
each adapter and ``iw`` describes it, so this checks the finder against what Linux
really says, not against text a test wrote. ``SIMULATED``: no radio, and every adapter
has the same driver, so nothing here is a chip that setup knows.

    sudo python3 test/ftx-2027-iec/hardware-hwsim.py [OUT.json]
"""

from __future__ import annotations

import json
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"))
import ftx_hardware as hw

DRIVER = "mac80211_hwsim"
# linux/netlink.h and linux/genetlink.h
NETLINK_GENERIC, GENL_ID_CTRL = 16, 16
NLM_F_REQUEST, NLM_F_ACK, NLMSG_ERROR = 1, 4, 2
CTRL_CMD_GETFAMILY, CTRL_ATTR_FAMILY_ID, CTRL_ATTR_FAMILY_NAME = 3, 1, 2
# drivers/net/wireless/virtual/mac80211_hwsim.h, Linux 6.12, counted in order
FAMILY, NEW_RADIO, PERM_ADDR, IFTYPE_SUPPORT = b"MAC80211_HWSIM\0", 4, 22, 23
# linux/nl80211.h, enum nl80211_iftype
STATION, AP, MESH = 1 << 2, 1 << 3, 1 << 7
SETTLE_S = 1.0
TWINS = 2

#: name -> its abilities. The names are ones no FTX node has.
ADAPTERS = {
    "wlp1s0": STATION,
    "wlp2s0": STATION | AP,
    "wlx0a": STATION | AP | MESH,
    "wlx0b": STATION | AP | MESH,
}


def attribute(kind: int, value: bytes) -> bytes:
    """Return one netlink attribute, padded to four bytes."""
    size = 4 + len(value)
    return struct.pack("=HH", size, kind) + value + b"\0" * (-size % 4)


def ask(sock: socket.socket, family: int, command: int, body: bytes) -> bytes:
    """Send one generic netlink request and return the kernel's first answer."""
    size = 20 + len(body)
    flags = NLM_F_REQUEST | NLM_F_ACK
    sock.send(struct.pack("=IHHIIBBH", size, family, flags, 1, 0, command, 1, 0) + body)
    got = sock.recv(65536)
    _, kind = struct.unpack_from("=IH", got)
    if kind == NLMSG_ERROR:
        # The simulator answers a new adapter with its number, above zero.
        code = struct.unpack_from("=i", got, 16)[0]
        if code < 0:
            raise OSError(-code, f"netlink command {command} was refused")
    return got


def family_number(sock: socket.socket) -> int:
    """Return the number the kernel gave the simulator's control channel."""
    name = attribute(CTRL_ATTR_FAMILY_NAME, FAMILY)
    got = ask(sock, GENL_ID_CTRL, CTRL_CMD_GETFAMILY, name)
    sock.recv(65536)  # the acknowledgement
    at = 20
    while at + 4 <= len(got):
        size, kind = struct.unpack_from("=HH", got, at)
        if kind == CTRL_ATTR_FAMILY_ID:
            return int(struct.unpack_from("=H", got, at + 4)[0])
        at += max(4, (size + 3) & ~3)
    raise OSError("the simulator's control channel was not found")


def run(*words: str) -> None:
    """Run one command, and stop if it fails."""
    subprocess.run(words, check=True)  # noqa: S603 - fixed words


def make() -> None:
    """Load the simulator and make the adapters."""
    run("modprobe", "-r", DRIVER)
    run("modprobe", DRIVER, "radios=0")
    sock = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
    sock.bind((0, 0))
    number = family_number(sock)
    for n, (name, abilities) in enumerate(ADAPTERS.items(), 1):
        before = {p.name for p in hw.NETWORK_ROOT.iterdir()}
        body = attribute(PERM_ADDR, bytes([2, 0, 0, 0, 0, n]))
        body += attribute(IFTYPE_SUPPORT, struct.pack("=I", abilities))
        ask(sock, number, NEW_RADIO, body)
        time.sleep(SETTLE_S)
        (new,) = {p.name for p in hw.NETWORK_ROOT.iterdir()} - before
        run("ip", "link", "set", new, "down")
        run("ip", "link", "set", new, "name", name)
    sock.close()


def refused(found: hw.Found, **jobs: str) -> bool:
    """Whether this choice is turned down."""
    try:
        hw.choose(found, **jobs)
    except hw.ChoiceError:
        return True
    return False


def checks() -> dict[str, bool]:
    """Compare what the finder says with what each adapter was made to do."""
    found = hw.scan()
    if found is None:
        return {"the adapters could be read": False}
    mine = {r.name: r for r in found.radios if r.driver == DRIVER}
    plan = hw.suggest(hw.Found(tuple(mine.values()), found.ports))
    link = plan.links[0] if plan.links else {}
    twins = {mine[n].address for n in ("wlx0a", "wlx0b") if n in mine}
    return {
        "every adapter is found by any name": set(mine) == set(ADAPTERS),
        "each one's abilities are read right": all(
            r.can is not None
            and r.can.phones == bool(ADAPTERS[name] & AP)
            and r.can.mesh == bool(ADAPTERS[name] & MESH)
            for name, r in mine.items()
        ),
        "phones get the one that cannot link nodes": plan.phones == "wlp2s0",
        "a link is tied to one of the two alike": link.get("address") in twins,
        "two alike have different addresses": len(twins) == TWINS,
        "phones on the client-only one is refused": refused(found, phones="wlp1s0"),
        "a link on the phones-only one is refused": refused(found, mesh="wlp2s0"),
        "a part that is not there is refused": refused(found, phones="wlan9"),
    }


def unplugged() -> bool:
    """Whether pulling out the phones' adapter moves phones to another."""
    before = hw.scan()
    run("iw", "dev", "wlp2s0", "del")
    after = hw.scan()
    return (
        before is not None
        and after is not None
        and hw.suggest(after).phones in {"wlx0a", "wlx0b"}
    )


def main() -> int:
    """Make the adapters, check them, and write the result."""
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/hardware-hwsim.json")  # noqa: S108
    make()
    try:
        result = checks()
        result["with one gone, phones move to another"] = unplugged()
    finally:
        run("modprobe", "-r", DRIVER)
    for name, ok in result.items():
        print("PASS" if ok else "FAIL", name)
    out.write_text(json.dumps({"label": "SIMULATED", "checks": result}, indent=1))
    return 0 if all(result.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
