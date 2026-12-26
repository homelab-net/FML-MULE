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
still appears in a log with [secret], callsigns and radio senders in the
gateway's log lines with [callsign] and the uids it logs (one it mints carries
a callsign) with [uid], the name in each certificate the TAK server signs with
[callsign], and phones' MAC addresses and host names in the DHCP
and access point logs with [mac] and [hostname], because a report may be pasted
into a chat or an evidence note; a report is still not for the repository (CLAUDE.md:
nothing real is committed). For synthetic smoke/workload JSON, --evidence
instead produces a separate allowlisted aggregate summary for review.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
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
STATE_FILES = ("links.json", "heal.json", "epoch")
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
#: One JSON string, escapes included. RFC 8259 section 7: "All Unicode
#: characters may be placed within the quotation marks, except for the
#: characters that MUST be escaped: quotation mark, reverse solidus, and the
#: control characters". So a quote inside a value is always \" and the string
#: ends at the first quote no backslash escapes. "[^"]*" stopped at \" and left
#: the rest of a callsign such as 'A "B" C' in the report.
JSON_STRING = r'"(?:[^"\\]|\\.)*"'
#: Gateway log fields that name a person or their radio (fml-lora-gw.py log()).
NAME_FIELDS = re.compile(r'("(?:sender|callsign|to|frm|from)":\s*)' + JSON_STRING)
CALLSIGN_MARK = "[callsign]"
#: Gateway log fields that hold a TAK uid. A uid the gateway mints for an EUD
#: behind another node carries its callsign (fml-lora-gw.py mesh_uid,
#: FMLR-<node>-<callsign>), and one an EUD brought is its device's own.
UID_FIELDS = re.compile(r'("(?:uid|via|to_uid)":\s*)' + JSON_STRING)
UID_MARK = "[uid]"
#: OpenSSL prints the subject of each certificate OpenTAKServer signs, and its CN is
#: the person's account name (OpenTAKServer 1.8.4, certificate_authority.py): 58 such
#: lines in 20 h on a bench host (2026-12-26). openssl-x509(1) separates the fields
#: with ", ", or with "/" in older forms. OpenTAKServer's own log lines name people
#: too, but with DEBUG off they go only to files in its data folder, which the
#: report does not take.
CERT_NAME = re.compile(r"(\bsubject\s?=.*?\bCN\s?=\s?).+$", re.MULTILINE)
#: The programs whose log lines name a phone: dnsmasq logs every DHCP lease
#: with the phone's MAC address (dnsmasq rfc2131.c log_packet(); this node's
#: dnsmasq.conf leaves quiet-dhcp off, so tests can see why a phone got no
#: address), and hostapd each station's MAC address.
PHONE_LOGGERS = re.compile(r"\s(?:dnsmasq(?:-dhcp)?|hostapd)(?:\[\d+\])?:\s")
MAC_ADDRESS = re.compile(r"\b[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}\b")
MAC_MARK = "[mac]"
#: Where dnsmasq writes the host name a phone sent: after the MAC address on
#: DHCPACK (log_packet(), "%s(%s) %s%s%s%s%s%s": type, interface, address,
#: MAC, then the name), and in two warnings (cache.c "not giving name %s to
#: the DHCP lease of %s", lease.c "Ignoring domain %s for DHCP host name %s").
#: A phone's name is often its owner's.
DHCP_NAMES = re.compile(
    r"(DHCPACK\([^)]*\) (?:\S+ )?" + re.escape(MAC_MARK) + r" ).+$"
    r"|(not giving name )\S+"
    r"|(for DHCP host name )\S+"
)
HOSTNAME_MARK = "[hostname]"
SECRET_MIN_LEN = 6

#: The longest one command of the report may run (journalctl over hours of
#: logs is the slowest); one that hangs is recorded as timed out.
COMMAND_TIMEOUT_S = 30.0

Run = Callable[[list[str]], str]


def run_cmd(cmd: list[str], timeout: float = COMMAND_TIMEOUT_S) -> str:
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


def redact_phones(line: str) -> str:
    """Hide the MAC addresses and host names of phones in a DHCP or AP log line.

    Only these programs' lines: elsewhere a MAC address is a node's own, or a
    batman-adv neighbour's, which a mesh test needs.
    """
    if not PHONE_LOGGERS.search(line):
        return line
    line = MAC_ADDRESS.sub(MAC_MARK, line)
    return DHCP_NAMES.sub(
        lambda m: next(g for g in m.groups() if g is not None) + HOSTNAME_MARK, line
    )


def redact(text: str, secrets: list[str]) -> str:
    """Hide secret values, the names and uids the gateway logs, and phones."""
    for s in sorted(secrets, key=len, reverse=True):
        text = text.replace(s, "[secret]")
    text = NAME_FIELDS.sub(rf'\1"{CALLSIGN_MARK}"', text)
    text = UID_FIELDS.sub(rf'\1"{UID_MARK}"', text)
    text = CERT_NAME.sub(rf"\1{CALLSIGN_MARK}", text)
    return "".join(redact_phones(line) for line in text.splitlines(keepends=True))


def gather(
    run: Run = run_cmd,
    conf: Path = CONF,
    state: Path = STATE,
    since: str = "2h",
    outage_file: Path = Path("/run/fml-ftx-failover.json"),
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
    for p in sorted((state / "heat").glob("*.csv")):
        files[f"heat/{p.name}"] = p.read_text()
    if outage_file.exists():
        files["state/failover.json"] = outage_file.read_text()
    secrets = secret_values(conf)
    return {k: redact(v, secrets) for k, v in files.items()}


def write(files: dict[str, str], out_dir: Path, node: str, stamp: str) -> Path:
    """Write the report as a gzipped tar readable by root only."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ftx-report-{node}-{stamp}.tar.gz"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with (
        os.fdopen(fd, "wb") as stream,
        tarfile.open(fileobj=stream, mode="w:gz") as tar,
    ):
        for name, text in sorted(files.items()):
            data = text.encode()
            info = tarfile.TarInfo(f"ftx-report-{node}-{stamp}/{name}")
            info.size, info.mode, info.mtime = len(data), 0o600, int(time.time())
            tar.addfile(info, io.BytesIO(data))
    return path


def nonnegative_int(value: object) -> int:
    """Accept only nonnegative integer metrics, not strings or booleans."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("invalid integer metric")
    return value


def finite_seconds(value: object) -> float:
    """Accept only finite, nonnegative numeric durations."""
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError("invalid duration")
    return float(value)


def evidence_summary(raw: dict, kind: str, source_commit: str) -> dict:
    """Project synthetic results onto a fixed allowlist; never copy free text."""
    if raw.get("tier") != "SIMULATED":
        raise ValueError("expected synthetic lab results")
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("expected full source commit SHA")
    rows = raw["results"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing result rows")
    report = {
        "schema": 1,
        "tier": "SIMULATED",
        "source_commit": source_commit,
        "scenario": kind,
    }
    if kind == "smoke":
        if any(not isinstance(row["ok"], bool) for row in rows):
            raise ValueError("invalid smoke verdict")
        passed = sum(row["ok"] for row in rows)
        report.update(
            checks=len(rows),
            passed=passed,
            failed=len(rows) - passed,
            ok=passed == len(rows),
        )
        # This records the runner's assertion, not independent isolation proof.
        report["wan_denial_recorded"] = raw.get("wan_denial") == {
            "method": "isolated network namespace",
            "interfaces": ["lo", "br0"],
            "ipv4_default_route": False,
            "ipv6_default_route": False,
            "checked_before_and_after_smoke": True,
        }
    elif kind == "native-workload":
        scenario = "native chat fan-out with position background traffic"
        if raw.get("scenario") != scenario:
            raise ValueError("unexpected workload scenario")
        clients = nonnegative_int(raw["clients"])
        rounds = nonnegative_int(raw["rounds"])
        window = finite_seconds(raw["window_seconds"])
        if clients < 2 or rounds != len(rows) or window <= 0:
            raise ValueError("invalid workload parameters")
        metrics = []
        extra = {"positions", "maps_ok", "client_cpu_seconds", "client_peak_kib"}
        extended = any(extra.intersection(r) for r in rows)
        for row in rows:
            counts = {
                key: nonnegative_int(row[key])
                for key in (
                    "expected",
                    "delivered",
                    "missing",
                    "duplicates",
                    "closed_streams",
                )
            }
            if (
                counts["expected"] != clients * (clients - 1)
                or counts["delivered"] + counts["missing"] != counts["expected"]
                or counts["closed_streams"] > clients
            ):
                raise ValueError("inconsistent workload counts")
            counts["elapsed_seconds"] = finite_seconds(row["elapsed_seconds"])
            if extended:
                if not extra.issubset(row) or not isinstance(row["maps_ok"], bool):
                    raise ValueError("incomplete workload measurements")
                counts["positions"] = nonnegative_int(row["positions"])
                if counts["positions"] > counts["expected"]:
                    raise ValueError("inconsistent position count")
                counts["maps_ok"] = row["maps_ok"]
                counts["client_cpu_seconds"] = finite_seconds(row["client_cpu_seconds"])
                counts["client_peak_kib"] = nonnegative_int(row["client_peak_kib"])
            metrics.append(counts)
        ok = not any(
            row["missing"]
            or row["duplicates"]
            or row["closed_streams"]
            or (
                extended and (not row["maps_ok"] or row["positions"] != row["expected"])
            )
            for row in metrics
        )
        if raw.get("ok") is not ok:
            raise ValueError("inconsistent workload verdict")
        report.update(
            clients=clients,
            rounds=rounds,
            window_seconds=window,
            results=metrics,
            ok=ok,
        )
    else:
        raise ValueError("unsupported evidence kind")
    return report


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
    ap.add_argument("--evidence", type=Path, help="summarize a synthetic result JSON")
    ap.add_argument("--evidence-kind", choices=("smoke", "native-workload"))
    ap.add_argument("--source-commit", help="full SHA of source used for the run")
    a = ap.parse_args(argv)
    if a.evidence or a.evidence_kind or a.source_commit:
        if not (a.evidence and a.evidence_kind and a.source_commit):
            ap.error("evidence, evidence-kind and source-commit are required together")
        try:
            summary = evidence_summary(
                json.loads(a.evidence.read_text()), a.evidence_kind, a.source_commit
            )
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
        ):
            print("ftx_collect: invalid synthetic evidence input", file=sys.stderr)
            return 2
        print(json.dumps(summary, indent=2))
        return 0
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
