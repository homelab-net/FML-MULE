#!/usr/bin/env python3
"""Run the TAK host's start-up gate inside a mesh-hwsim.sh node (BB-37).

Usage, from mesh-hwsim.sh, inside a node's namespaces:
  host-gate-hwsim.py WORK NODE host       # the host: takes its address
  host-gate-hwsim.py WORK NODE returning  # a host that comes back: must not
  host-gate-hwsim.py WORK NODE unused ADDRESS  # nobody holds ADDRESS

The gate's own code (os/ftx-2027-iec/ftx_failover.run_gate), with the node's
own br0, its own networkd and the real ARP probe. Two things stand in: a
reload restarts the node's networkd, because networkctl would reach the
machine's system bus rather than the node's; and the node file says
"authority", for the node that comes back as the host. `SIMULATED`.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

NETWORKD = "/usr/lib/systemd/systemd-networkd"


def main() -> int:
    """Run one mode; exit 0 when the gate did what that mode expects."""
    work, name, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    sys.path.insert(0, str(work / "os" / "ftx-2027-iec"))
    import ftx_failover as fo
    import yaml

    if mode == "unused":
        found = fo.arp_answered(fo.BRIDGE, sys.argv[4])
        print(json.dumps({"answered": found}))
        return 0 if not found else 1
    deployment = yaml.safe_load((work / "deployment.yml").read_text())
    node = yaml.safe_load((work / f"node-{name}.yml").read_text())
    node["role"] = "authority"
    here = work / name / f"gate-{mode}"
    here.mkdir(parents=True, exist_ok=True)
    # A returning host has a standby on its list, so it asks for up to a minute.
    standby = {"t": {"index": 2}} if mode == "returning" else {}
    (here / "nodes.json").write_text(json.dumps({"nodes": standby}))
    pid_file = work / name / "networkd.pid"

    def restart() -> None:
        os.kill(int(pid_file.read_text()), signal.SIGTERM)
        time.sleep(1)
        log = (work / name / "networkd.log").open("a")
        proc = subprocess.Popen(  # noqa: S603 - fixed argv
            [NETWORKD], stdout=log, stderr=log, start_new_session=True
        )
        pid_file.write_text(f"{proc.pid}\n")

    started = time.monotonic()
    got = fo.run_gate(
        node,
        deployment,
        0,
        2,
        answered=lambda address: fo.arp_answered(fo.BRIDGE, address),
        has_address=fo.bridge_has,
        link_up=lambda: Path(f"/sys/class/net/{fo.BRIDGE}").exists(),
        reload=restart,
        registry=here / "nodes.json",
        heartbeat_file=here / "heartbeat.json",
        gate_file=here / "gate.json",
        dropin=fo.HOST_ADDRESS_DROPIN,
    )
    host = deployment["lan"]["authority_address"]
    got.update(
        seconds=round(time.monotonic() - started, 1),
        holds_host_address=fo.bridge_has(host),
        dropin_written=fo.HOST_ADDRESS_DROPIN.exists(),
    )
    print(json.dumps(got))
    if mode == "host":
        return 0 if got["action"] == "serve" and got["holds_host_address"] else 1
    held_back = not got["holds_host_address"] and not got["dropin_written"]
    return 0 if got["action"] == "step_down" and held_back else 1


if __name__ == "__main__":
    sys.exit(main())
