#!/usr/bin/env python3
"""A file over 50 MB waits while HaLow is the only path between two nodes.

For a Linux VM with batman-adv, batctl and iproute2; not CI. Run as root:
  python3 test/ftx-2027-iec/large-file-path.py

Two network namespaces joined by a Wi-Fi and a HaLow stand-in (veth pairs in
bat0). The host serves uploaded files; the standby runs the real route reading
(ftx_mesh.publish_route), path check (ftx_setup.host_bearer) and copy
(ftx_uploads.pull). WHAT A PASS SHOWS is that the rule follows the kernel's real
route. SIMULATED: no Pi, no radio, and the links are faster than real ones.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, BinaryIO

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "os" / "ftx-2027-iec"))

import ftx_mesh  # noqa: E402
import ftx_setup  # noqa: E402
import ftx_uploads  # noqa: E402

#: On disk: /run is in memory and too small for two copies.
WORK = Path("/var/tmp/ftx-lf")  # noqa: S108
HOST = "10.77.0.1"
SPACES = ("lf1", "lf2")
SMALL, LARGE = 10_000_000, 160_000_000
LINKS = [
    {"interface": "wmesh0", "bearer": "wifi"},
    {"interface": "halow0", "bearer": "halow"},
]


def sh(line: str, space: str = "", check: bool = True) -> str:
    """Run a shell line, perhaps in one namespace."""
    args = ["ip", "netns", "exec", space] if space else []
    r = subprocess.run(  # noqa: S603
        [*args, "sh", "-c", line], capture_output=True, text=True, check=False
    )
    if check and r.returncode:
        raise SystemExit(f"{space} {line}: {r.stderr}")
    return r.stdout


def clean() -> None:
    """Remove what this test made."""
    for s in SPACES:
        sh(f"ip netns pids {s} | xargs -r kill -9; ip netns del {s}", check=False)
    shutil.rmtree(WORK, ignore_errors=True)


def build() -> None:
    """Make the two nodes, their links and the files on the host."""
    sh("modprobe batman-adv")
    for s in SPACES:
        sh(f"ip netns add {s}")
    for port, rate in (("wmesh0", "80mbit"), ("halow0", "40mbit")):
        sh(f"ip link add {port} netns lf1 type veth peer name {port} netns lf2")
        for s in SPACES:
            shape = f"tc qdisc add dev {port} root tbf rate {rate} burst 64k latency 1s"
            sh(f"ip link set {port} mtu 1560; {shape}", s)
    for i, s in enumerate(SPACES, 1):
        sh(
            "ip link set lo up; ip link add bat0anchor type dummy;"
            "ip link add bat0 type batadv; ip link set bat0anchor master bat0 up;"
            "ip link set wmesh0 master bat0 up; ip link set halow0 master bat0 up;"
            "batctl meshif bat0 bridge_loop_avoidance 0;"
            "batctl hardif halow0 hop_penalty 60;"
            f"ip link set bat0 up; ip addr add 10.77.0.{i}/16 dev bat0",
            s,
        )
    files = WORK / "host" / ftx_uploads.FOLDER
    files.mkdir(parents=True)
    listed = []
    for name, size in (("small.jpg", SMALL), ("large.zip", LARGE)):
        data = os.urandom(1 << 20) * (size // (1 << 20))
        digest = hashlib.sha256(data).hexdigest()
        (files / digest).write_bytes(data)
        listed.append({"path": name, "size": len(data), "sha256": digest})
    (WORK / "host" / ftx_uploads.LIST).write_text(json.dumps(listed))


def serve() -> None:
    """Serve the host's files."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(WORK / "host")
    )
    http.server.ThreadingHTTPServer((HOST, 8000), handler).serve_forever()


def bearer() -> str | None:
    """Return the path to the host, read as a node reads it."""
    node = {"role": "access", "authority": HOST, "uplink_interface": "eth0"}
    route, conf = WORK / "route.json", WORK / "node.json"
    conf.write_text(json.dumps(node))
    ftx_mesh.publish_route(node, route)
    return ftx_setup.host_bearer(route, conf)


def path(wanted: str) -> None:
    """Wait until the kernel's best route to the host is this one."""
    ftx_setup.detect_mesh_links = lambda _sys: LINKS
    end = time.monotonic() + 90
    while bearer() != wanted:
        if time.monotonic() > end:
            raise SystemExit(f"the path never became {wanted}")
        time.sleep(1)


def wait_for(wanted: str) -> None:
    """Wait, on the standby, for a path to the host."""
    code = f"import runpy; runpy.run_path({str(HERE)!r})['path']({wanted!r})"
    sh(f'{sys.executable} -c "{code}"', "lf2")


def standby() -> None:
    """Copy what may be copied, and print the path and what is left."""
    ftx_setup.detect_mesh_links = lambda _sys: LINKS

    def ask(name: str) -> BinaryIO:
        return urllib.request.urlopen(f"http://{HOST}:8000/{name}", timeout=20)

    with ask(ftx_uploads.LIST) as r:
        listing = r.read()
    seen: list[str | None] = []

    def route() -> str | None:
        seen.append(bearer())
        return seen[-1]

    left = ftx_uploads.pull(listing, WORK / "standby", ask, route)
    have = [p.stat().st_size for p in (WORK / "standby/uploads").iterdir()]
    print(json.dumps({"paths": seen, "left": left, "have": sorted(have)}))


def copy() -> subprocess.Popen[str]:
    """Start one run of the standby's copy."""
    code = f"import runpy; runpy.run_path({str(HERE)!r})['standby']()"
    return subprocess.Popen(  # noqa: S603
        ["ip", "netns", "exec", "lf2", sys.executable, "-c", code],  # noqa: S607
        stdout=subprocess.PIPE,
        text=True,
    )


def result(run: subprocess.Popen[str]) -> dict[str, Any]:
    """Return what a run printed last; a line before it says what failed."""
    *notes, last = run.communicate()[0].splitlines()
    return {**json.loads(last), "notes": notes}


def sent(port: str) -> int:
    """Return the bytes the host has sent by one link."""
    return int(sh(f"cat /sys/class/net/{port}/statistics/tx_bytes", "lf1"))


def main() -> int:
    """Run every check and say what happened."""
    rows: list[bool] = []

    def check(name: str, good: bool, note: object) -> None:
        rows.append(good)
        print("PASS" if good else "FAIL", name, note, flush=True)

    clean()
    try:
        build()
        code = f"import runpy; runpy.run_path({str(HERE)!r})['serve']()"
        subprocess.Popen(  # noqa: S603
            ["ip", "netns", "exec", "lf1", sys.executable, "-c", code],  # noqa: S607
            stderr=subprocess.DEVNULL,
        )
        sh("ip link set wmesh0 down", "lf1")
        wait_for("halow")
        before = sent("halow0")
        said = result(copy())
        used = sent("halow0") - before
        check(
            "HaLow alone: the small file goes and the large one waits",
            len(said["have"]) == 1 and "1 uploads over 50 MB wait" in said["left"],
            said,
        )
        check("none of the large file crossed HaLow", used < SMALL * 1.3, used)

        sh("ip link set wmesh0 up", "lf1")
        wait_for("wifi")
        before = sent("halow0")
        run = copy()
        time.sleep(5)
        sh("ip link set wmesh0 down", "lf1")
        said = result(run)
        used = sent("halow0") - before
        check(
            "the Wi-Fi drops part way: the large file stops and waits",
            len(said["have"]) == 1 and said["paths"][-1] == "halow",
            said,
        )
        most = 2 * ftx_uploads.ROUTE_CHECK_BYTES
        check("little of it crossed HaLow before that", used < most, used)

        sh("ip link set wmesh0 up", "lf1")
        wait_for("wifi")
        for _ in range(3):  # a node tries again every 30 s
            said = result(copy())
            if not said["left"]:
                break
            time.sleep(5)
        check(
            "the Wi-Fi is back: the large file arrives",
            len(said["have"]) == 2 and not said["left"],
            said,
        )
    finally:
        clean()
    print("ALL PASS" if all(rows) else "SOME FAILED")
    return 0 if all(rows) else 1


if __name__ == "__main__":
    if os.geteuid() != 0:
        sys.exit("run as root")
    raise SystemExit(main())
