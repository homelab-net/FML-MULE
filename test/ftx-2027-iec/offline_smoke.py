"""Run the FTX smoke scenario with the entire lab denied WAN access.

Use only a disposable, preprovisioned lab VM. See the directory README.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def require_isolation(links: list[dict], routes: list[dict], allowed: set[str]) -> None:
    """Reject unexpected interfaces or any default route."""
    if {link["ifname"] for link in links} != allowed:
        raise RuntimeError("unexpected interface in offline lab")
    if routes:
        raise RuntimeError("default route exists in offline lab")


def ip_json(*args: str) -> list[dict]:
    """Read the current network namespace's links or routes."""
    result = subprocess.run(  # noqa: S603
        ["ip", "-j", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def check_isolation(allowed: set[str]) -> None:
    """Check IPv4 and IPv6 routing and all interfaces."""
    require_isolation(
        ip_json("link", "show"),
        ip_json("-4", "route", "show", "default")
        + ip_json("-6", "route", "show", "default"),
        allowed,
    )


def main(argv: list[str]) -> int:
    """Start the installed lab and run its smoke test without WAN."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--secrets", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--workload-dir", type=Path, help="new directory for the FTX workload ladder"
    )
    parser.add_argument("--check-replica", action="store_true")
    parser.add_argument("--address", default="10.77.0.1/16")
    parser.add_argument("--domain", default="ftx.lan")
    args = parser.parse_args(argv)
    if args.check_replica and args.workload_dir is None:
        parser.error("--check-replica requires --workload-dir")
    if os.getpid() != 1:
        raise RuntimeError("run inside the dedicated PID and network namespaces")
    if args.workload_dir is not None:
        args.workload_dir.mkdir(mode=0o700)
    args.out.unlink(missing_ok=True)
    # No physical or virtual uplink is allowed, even before services start.
    check_isolation({"lo"})
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)  # noqa: S607
    subprocess.run(  # noqa: S603
        ["bash", str(HERE / "lab-up.sh"), args.address, args.domain],  # noqa: S607
        env={
            **os.environ,
            "FTX_PRIVATE_HOSTS": "1",
            "FTX_MANAGED_LISTENER": "1" if args.check_replica else "0",
        },
        check=True,
    )
    check_isolation({"lo", "br0"})
    if args.check_replica:
        from marti_smoke import start_listener

        listener = start_listener()
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(HERE / "lab_smoke.py"),
            "--secrets",
            str(args.secrets),
            "--host",
            f"ots.{args.domain}",
            "--maps-host",
            f"maps.{args.domain}",
            "--out",
            str(args.out),
        ],
        check=False,
    )
    check_isolation({"lo", "br0"})
    if not args.out.is_file():
        raise RuntimeError("offline smoke produced no result")
    evidence = json.loads(args.out.read_text())
    evidence["wan_denial"] = {
        "method": "isolated network namespace",
        "interfaces": ["lo", "br0"],
        "ipv4_default_route": False,
        "ipv6_default_route": False,
        "checked_before_and_after_smoke": True,
    }
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    if result.returncode or args.workload_dir is None:
        return result.returncode

    # Experiment sizes from DEVELOPMENT-HANDOFF.md, Epic 1.4.
    for clients in (2, 8, 16):
        output = args.workload_dir / f"clients-{clients}.json"
        check_isolation({"lo", "br0"})
        run = subprocess.run(  # noqa: S603
            [
                sys.executable,
                str(HERE / "client_workload.py"),
                "--secrets",
                str(args.secrets),
                "--host",
                f"ots.{args.domain}",
                "--maps-host",
                f"maps.{args.domain}",
                "--clients",
                str(clients),
                "--out",
                str(output),
            ],
            check=False,
        )
        check_isolation({"lo", "br0"})
        if run.returncode:
            return run.returncode
        if not output.is_file():
            raise RuntimeError("workload produced no result")
    if args.check_replica:
        from marti_smoke import verify_marti
        from replica_smoke import check_restore

        verify_marti(f"ots.{args.domain}", args.secrets, listener)
        check_restore()
        check_isolation({"lo", "br0"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
