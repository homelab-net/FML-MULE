#!/usr/bin/env python3
"""Collect one node's state and logs into one file to send back after a test.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Every owner test in
VERIFICATION-AND-BACKLOG.md section 6 ends the same way: send the output. This
makes that one command, run as root on each node after the test:

  sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py [--since 2h]

It writes /root/ftx-report-<node>-<time>.tar.gz and prints its path. Inside:
the node's software version, its non-secret settings, the state of every FTX
service, their logs since --since, the network and mesh state (links, bridge,
batman-adv, Wi-Fi, HaLow driver messages), the radios on USB, the clock, and
the status, self-repair and takeover files.

What it leaves out: every secret file (secrets.env, the administrator
password, OpenTAKServer's secrets, the Wi-Fi and mesh profiles, the radio
channel link, the CA). It then replaces any secret value from secrets.env that
still appears in a log with [secret], and callsigns and radio senders in the
gateway's log lines with [callsign], because a report may be pasted into a chat
or an evidence note; a report is still not for the repository (CLAUDE.md:
nothing real is committed).
"""

from __future__ import annotations

import argparse
import io
import json
import re
import socket
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable
from pathlib import Path

CONF = Path("/etc/fml-ftx")
STATE = Path("/var/lib/fml-ftx")
OUT_DIR = Path("/root")
#: Settings files with no secret in them; everything else under CONF stays out.
CONF_FILES = ("deployment.yml", "node.yml", "node.json")
STATE_FILES = ("links.json", "heal.json", "failover.json", "epoch")
#: Units whose state and logs a test needs.
UNITS = (
    "ftx-*",
    "opentakserver",
    "cot_parser",
    "eud_handler_ssl",
    "wpa_supplicant@*",
    "systemd-networkd",
    "dnsmasq",
    "nginx",
    "chrony",
)
#: name in the report -> command. Each runs with a time limit; a missing tool
#: is recorded as such, not a failure of the report.
COMMANDS: dict[str, list[str]] = {
    "version.txt": [
        "sh",
        "-c",
        "cat /opt/fml-ftx/repo/COMMIT; uname -a; cat /etc/os-release",
    ],
    "units.txt": ["systemctl", "--no-pager", "list-units", "--all", *UNITS],
    "failed.txt": ["systemctl", "--no-pager", "--failed"],
    "addresses.txt": ["ip", "-br", "addr"],
    "links.txt": ["ip", "-d", "link"],
    "routes.txt": ["ip", "route"],
    "bridge.txt": ["bridge", "link"],
    "networkctl.txt": ["networkctl", "--no-pager", "list"],
    "batman-interfaces.txt": ["batctl", "meshif", "bat0", "interface"],
    "batman-neighbors.txt": ["batctl", "meshif", "bat0", "neighbors"],
    "batman-originators.txt": ["batctl", "meshif", "bat0", "originators"],
    "wifi.txt": ["iw", "dev"],
    "halow-driver.txt": ["sh", "-c", "dmesg | grep -i -E 'morse|spi|wlan1' || true"],
    "usb.txt": ["sh", "-c", "ls -l /dev/serial/by-id/ 2>&1; lsusb 2>&1 || true"],
    "clock.txt": ["chronyc", "tracking"],
    "disk.txt": ["df", "-h"],
    "memory.txt": ["free", "-m"],
    "watchdog.txt": ["systemctl", "show", "-p", "RuntimeWatchdogUSec"],
}
#: Gateway log fields that name a person or their radio (fml-lora-gw.py log()).
NAME_FIELDS = re.compile(r'("(?:sender|callsign|to|frm|from)":\s*)"[^"]*"')
SECRET_MIN_LEN = 6

Run = Callable[[list[str]], str]


def run_cmd(cmd: list[str], timeout: float = 30) -> str:
    """Run one command; return what it printed, or why it could not run."""
    try:
        r = subprocess.run(  # noqa: S603 (fixed argument lists)
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        return f"[not installed: {cmd[0]}]\n"
    except subprocess.TimeoutExpired:
        return f"[timed out after {timeout:.0f} s]\n"
    return r.stdout + (r.stderr if r.returncode else "")


def secret_values(conf: Path = CONF) -> list[str]:
    """Return the values in secrets.env long enough to recognise in a log."""
    path = conf / "secrets.env"
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        _, _, v = line.partition("=")
        if len(v.strip()) >= SECRET_MIN_LEN:
            out.append(v.strip())
    return out


def redact(text: str, secrets: list[str]) -> str:
    """Hide secret values and the names the gateway logs."""
    for s in sorted(secrets, key=len, reverse=True):
        text = text.replace(s, "[secret]")
    return NAME_FIELDS.sub(r'\1"[callsign]"', text)


def gather(
    run: Run = run_cmd, conf: Path = CONF, state: Path = STATE, since: str = "2h"
) -> dict[str, str]:
    """Return every file of the report, redacted, by its name in the report."""
    files = {name: run(cmd) for name, cmd in COMMANDS.items()}
    files["journal.txt"] = run(
        ["journalctl", "--no-pager", "-o", "short-iso", "--since", f"-{since}"]
        + [arg for u in UNITS for arg in ("-u", u)]
    )
    for name in CONF_FILES:
        p = conf / name
        if p.exists():
            files[f"conf/{name}"] = p.read_text()
    for name in STATE_FILES:
        p = state / name
        if p.exists():
            files[f"state/{name}"] = p.read_text()
    secrets = secret_values(conf)
    return {k: redact(v, secrets) for k, v in files.items()}


def write(files: dict[str, str], out_dir: Path, node: str, stamp: str) -> Path:
    """Write the report as a gzipped tar readable by root only."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ftx-report-{node}-{stamp}.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for name, text in sorted(files.items()):
            data = text.encode()
            info = tarfile.TarInfo(f"ftx-report-{node}-{stamp}/{name}")
            info.size, info.mode, info.mtime = len(data), 0o600, int(time.time())
            tar.addfile(info, io.BytesIO(data))
    path.chmod(0o600)
    return path


def node_name(conf: Path = CONF) -> str:
    """Return the node's name from its rendered manifest, or the host name."""
    try:
        return str(json.loads((conf / "node.json").read_text())["node"])
    except (OSError, ValueError, KeyError):
        return socket.gethostname()


def main(argv: list[str] | None = None) -> int:
    """Command line: collect and write one report."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--since", default="2h", help="logs from this long ago, e.g. 30m")
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\d+[smhd]", a.since):
        print("ftx_collect: --since is a number and s, m, h or d", file=sys.stderr)
        return 2
    path = write(
        gather(since=a.since), a.out, node_name(), time.strftime("%Y%m%dT%H%M%S")
    )
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
