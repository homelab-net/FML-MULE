#!/usr/bin/env python3
"""Work out which phone is nearest each node, so the map can show the nodes.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). A node has no GPS. The
Program Owner, 2026-12-21: it "should utilize the gps location of EUD with the
strongest RSSI. If no users are on a mule (dropped as a relay) it should use the
location of the last known / connected phone."

A timer runs this on every node every 30 s, as root. It writes how strongly the
access point hears each phone to NEAREST, which the node's own web server gives
to other nodes only. The TAK host also reads the other nodes' files and turns
each phone's hardware address into its TAK identity: the neighbour table says
which address it has, and ftx_presence.py which TAK client connected from there.
The LoRa gateway, a TAK client on the host, holds the phones' positions and puts
the nodes on the map (test/bench/fml-lora-gw.py, ``--phones-near``).

The signal comes from ``iw station dump`` where the driver reports it. The Pi
4's brcmfmac does not: it leaves the field out, and hostapd then says 0 (bench,
2026-12-21). Its firmware answers WLC_GET_RSSI for one station, and mainline
brcmfmac passes that query on as an nl80211 vendor command (vendor.c,
BRCMF_VNDR_CMDS_DCMD). It is a read; nothing is set and nothing is sent.

Usage:
  ftx_where.py --node /etc/fml-ftx/node.json
"""

from __future__ import annotations

import argparse
import email.utils
import ipaddress
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_ap_left
import ftx_mesh
import ftx_radios
import ftx_render
import ftx_status

#: This node's phones, strongest first, for the TAK host.
NEAREST = Path("/var/lib/fml-ftx/www/nearest.json")
#: On the TAK host: every node's phones by TAK identity, for the gateway.
PHONES = Path("/run/fml-ftx/phones.json")
#: On the TAK host: which addresses reach it by which radio, for ftx_video.py.
LINKS = Path("/run/fml-ftx/links.json")
#: Links that carry video. HaLow is not one: with 20 people it has no room (B-51).
FAST = ("wifi", "cable")
#: ftx_presence.py: one file for each address, holding the TAK uid there.
CONNECTED = Path("/run/fml-ftx-phones")
NODE_CONF = Path("/etc/fml-ftx/node.yml")
IW = "/usr/sbin/iw"
IP = "/usr/sbin/ip"
BRIDGE = "br0"
#: brcmfmac vendor.h: BROADCOM_OUI and BRCMF_VNDR_CMDS_DCMD.
BROADCOM_OUI, DCMD = "0x001018", "0x1"
#: brcmfmac fwil.h: BRCMF_C_GET_RSSI. Its argument is brcmf_scb_val_le.
GET_RSSI = 127
#: struct brcmf_vndr_dcmd_hdr: cmd, len, offset, set, magic.
DCMD_HEAD = struct.Struct("<IiIII")
SCB_VAL = struct.Struct("<i6s2x")
#: vendor.h: BRCMF_NLATTR_DATA.
NLATTR_DATA = 2
COMMAND_TIMEOUT_S = 5
FETCH_TIMEOUT_S = 2
#: Another node's file older than this says nothing about who is there now.
STALE_S = 90
FILE_LIMIT = 64 * 1024
#: A phone silent for longer has left, whatever the access point still lists. The
#: Pi's own driver never says so long (BB-74): there, ftx_ap_left.py removes it.
SILENT_S = 120.0
#: ftx-mesh.timer reads the route once a minute.
ROUTE_AGE_S = 150
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")

Run = Callable[..., Any]


def _run(cmd: list[str], data: bytes = b"") -> bytes:
    """Return a command's output, or nothing when it fails."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv
            cmd, input=data, capture_output=True, timeout=COMMAND_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return done.stdout if done.returncode == 0 else b""


def stations(dump: str) -> dict[str, tuple[int | None, float]]:
    """Read ``iw station dump``: each phone's signal in dBm, if given, and silence.

    The silence is in seconds. An access point goes on listing a phone that
    left without a word for minutes, with the signal it had last.
    """
    found: dict[str, tuple[int | None, float]] = {}
    mac = ""
    for line in dump.splitlines():
        if line.startswith("Station "):
            mac = line.split()[1].lower()
            found[mac] = (None, 0.0)
        elif mac and (got := re.match(r"\s*inactive time:\s*(\d+) ms", line)):
            found[mac] = (found[mac][0], int(got[1]) / 1000)
        elif mac and (got := re.match(r"\s*signal:\s*(-\d+)", line)):
            found[mac] = (int(got[1]), found[mac][1])
    return found


def broadcom_question(mac: str) -> bytes:
    """Build the vendor command that asks the firmware for one phone's signal."""
    body = SCB_VAL.pack(0, bytes.fromhex(mac.replace(":", "")))
    return DCMD_HEAD.pack(GET_RSSI, len(body), DCMD_HEAD.size, 0, 0) + body


def broadcom_answer(reply: bytes) -> int | None:
    """Read the signal out of the reply's netlink attributes; None if absent."""
    at = 0
    while at + 4 <= len(reply):
        size, kind = struct.unpack_from("<HH", reply, at)
        if size < 4 or at + size > len(reply):
            return None
        if kind & 0x3FFF == NLATTR_DATA and size >= 8:
            dbm = int(struct.unpack_from("<i", reply, at + 4)[0])
            return dbm if -120 < dbm < 0 else None
        at += (size + 3) & ~3
    return None


def heard(
    interface: str, run: Callable[..., bytes] = _run
) -> list[tuple[str, int, float]]:
    """Return this access point's phones and their signal, strongest first."""
    dump = run([IW, "dev", interface, "station", "dump"]).decode(errors="replace")
    # A phone the bridge has since heard on another node is only listed here.
    moved = ftx_ap_left.elsewhere(
        interface, lambda cmd: run(cmd).decode(errors="replace")
    )
    out = []
    for mac, (given, silent) in stations(dump).items():
        if silent > SILENT_S or mac in moved:
            continue
        dbm = given
        if dbm is None and MAC.fullmatch(mac):
            ask = [IW, "dev", interface, "vendor", "recvbin", BROADCOM_OUI, DCMD, "-"]
            dbm = broadcom_answer(run(ask, broadcom_question(mac)))
        if dbm is not None:
            out.append((mac, dbm, silent))
    return sorted(out, key=lambda p: -p[1])


def identity(conf: Path = NODE_CONF) -> str:
    """Return this box's own identity, which a takeover does not change."""
    try:
        text = conf.read_text("utf-8")
    except OSError:
        return ""
    got = re.search(r"^identity:\s*['\"]?([0-9a-f]{6})['\"]?\s*$", text, re.M)
    return got[1] if got else ""


def read_node(value: Any) -> dict[str, Any] | None:  # noqa: ANN401
    """Check another node's file; None when it is not one."""
    try:
        name, box = str(value["node"]), str(value["id"])
        phones = [(str(m).lower(), int(d), float(s)) for m, d, s in value["phones"]]
        link = value.get("link")
    except (KeyError, TypeError, ValueError):
        return None
    if not re.fullmatch(r"[\w-]{1,32}", name) or not re.fullmatch(r"[\w-]{1,32}", box):
        return None
    return {
        "node": name,
        "id": box,
        "phones": [p for p in phones if MAC.fullmatch(p[0])],
        "link": link if isinstance(link, str) else None,
        "radios": ftx_radios.read_radios(value.get("radios")),
        "lora": ftx_radios.read_lora(value.get("lora")),
    }


def fetch_json(address: str, name: str) -> tuple[Any, float] | None:
    """Read a file another node wrote lately, and how many seconds ago it did.

    The age is that node's own clock against itself (Date, Last-Modified), so a
    node whose clock is wrong still counts. None if it is out of reach or old.
    """
    try:
        with urllib.request.urlopen(
            f"http://{address}/{name}", timeout=FETCH_TIMEOUT_S
        ) as reply:
            sent, written = (
                email.utils.parsedate_to_datetime(reply.headers[header])
                for header in ("Date", "Last-Modified")
            )
            age = (sent - written).total_seconds()
            if age > STALE_S:
                return None
            return json.loads(reply.read(FILE_LIMIT)), max(0.0, age)
    except (OSError, ValueError, TypeError):
        return None


def fetch(address: str) -> dict[str, Any] | None:
    """Read which phones and radios another node hears; None if not known."""
    got = fetch_json(address, NEAREST.name)
    node = read_node(got[0]) if got else None
    if got and node:
        late = got[1]
        node["phones"] = [(m, d, s + late) for m, d, s in node["phones"]]
        if node["radios"] is not None:
            node["radios"] = ftx_radios.older(node["radios"], late)
        if node["lora"] and node["lora"]["age"] is not None:
            node["lora"] = {**node["lora"], "age": node["lora"]["age"] + late}
    return node


def neighbours(run: Callable[..., bytes] = _run) -> dict[str, list[str]]:
    """Return the IPv4 addresses behind each hardware address on the bridge."""
    try:
        rows = json.loads(run([IP, "-4", "-j", "neigh", "show", "dev", BRIDGE]))
    except ValueError:
        return {}
    found: dict[str, list[str]] = {}
    for row in rows:
        if row.get("lladdr"):
            found.setdefault(row["lladdr"].lower(), []).append(row["dst"])
    return found


def tak_users(folder: Path = CONNECTED) -> dict[str, str]:
    """Return the TAK identity last seen at each address."""
    users = {}
    try:
        files = list(folder.iterdir())
    except OSError:
        return {}
    for file in files:
        try:
            users[str(ipaddress.IPv4Address(file.name))] = file.read_text("utf-8")
        except (OSError, ValueError):
            continue
    return users


def by_user(
    nodes: list[dict[str, Any]], macs: dict[str, list[str]], users: dict[str, str]
) -> list[dict[str, Any]]:
    """Replace each phone's hardware address with its TAK identity.

    A phone with no TAK connection is left out: it has no position to use. One
    that moved to another node counts only where it was heard last, or it would
    take the node it left along.
    """
    last: dict[str, float] = {}
    for node in nodes:
        for mac, _dbm, silent in node["phones"]:
            last[mac] = min(silent, last.get(mac, silent))
    return [
        {
            **node,
            "phones": [
                (users[ip], dbm)
                for mac, dbm, silent in node["phones"]
                if silent <= last[mac]
                for ip in macs.get(mac, [])
                if ip in users
            ],
        }
        for node in nodes
    ]


def link_to_host(node: dict[str, Any], route: Path = ftx_mesh.ROUTE_FILE) -> str | None:
    """Return the radio this node reaches the TAK host by, or None if not known.

    ftx_mesh.py writes the interface every minute; an older reading says nothing.
    """
    try:
        reading = json.loads(route.read_text("utf-8"))
        age = time.clock_gettime(time.CLOCK_BOOTTIME) - float(reading["boottime"])
        name = reading["interface"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not name or not 0 <= age <= ROUTE_AGE_S:
        return None
    if name == node.get("uplink_interface"):
        return "cable"
    return {v: k for k, v in ftx_render.MESH_NAMES.items()}.get(name)


def by_link(
    own: dict[str, Any],
    others: list[dict[str, Any]],
    macs: dict[str, list[str]],
    expected: int,
) -> dict[str, Any]:
    """Sort the phones' addresses by whether video may go to them.

    A phone heard by two nodes counts where it was heard last. A node that did not
    answer is not known to be fast.
    """
    heard_at: dict[str, tuple[float, bool]] = {}
    for node, is_fast in [(own, True), *((n, n.get("link") in FAST) for n in others)]:
        for mac, _dbm, silent in node["phones"]:
            if mac not in heard_at or silent < heard_at[mac][0]:
                heard_at[mac] = (silent, is_fast)
    sides: dict[bool, list[str]] = {True: [], False: []}
    for mac, (_silent, is_fast) in heard_at.items():
        sides[is_fast].extend(macs.get(mac, []))
    answered = len(others) >= expected
    return {
        "mono": time.monotonic(),
        "fast": sides[True],
        "slow": sides[False],
        "all_fast": answered and all(n.get("link") in FAST for n in others),
    }


def write(path: Path, value: object) -> None:
    """Replace a file with this value as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(value) + "\n", "utf-8")
    tmp.chmod(0o644)
    os.replace(tmp, path)


def main(argv: list[str]) -> int:
    """Measure once and, on the TAK host, put every node's phones together."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--node", type=Path, default=Path("/etc/fml-ftx/node.json"))
    a = p.parse_args(argv)
    node = json.loads(a.node.read_text("utf-8"))
    own = {
        "node": node["node"],
        "id": identity() or node["node"],
        "phones": heard(node["ap_interface"]),
        "link": link_to_host(node),
        "radios": ftx_radios.measure(node),
        "lora": ftx_radios.lora(node),
    }
    write(NEAREST, own)
    if node["role"] != "authority":
        return 0
    peers = ftx_status.peers(node)
    others = [fetch(address) for _name, address in peers]
    # After a takeover the list can name this box's old place too.
    seen = {own["id"]: own} | {n["id"]: n for n in others if n and n["id"] != own["id"]}
    macs = neighbours()
    found = by_user(list(seen.values()), macs, tak_users())
    rest = [n for i, n in seen.items() if i != own["id"]]
    write(LINKS, by_link(own, rest, macs, len(peers)))
    near = [{k: v for k, v in n.items() if k not in ("radios", "lora")} for n in found]
    write(PHONES, {"mono": time.monotonic(), "nodes": near})
    print(
        json.dumps(
            {"ev": "phones near", "nodes": {n["id"]: len(n["phones"]) for n in found}}
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
