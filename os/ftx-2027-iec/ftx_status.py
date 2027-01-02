#!/usr/bin/env python3
"""Write the FTX 2027 node status page that participants and the admin read.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). A stand-in for the
production status aggregator (FML-ADR-046), which stays a placeholder: this is a
oneshot a systemd timer runs every 30 s, it decides nothing, and it only
reports what it can observe from this node.

Each check answers ``ok``, ``bad`` or ``unknown``. ``unknown`` is a real answer:
a check that could not run says so instead of guessing ``ok`` (AGENTS.md,
characteristic failure 5).

Usage:
  ftx_status.py --node /etc/fml-ftx/node.json --out /var/lib/fml-ftx/www
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The installed status script is beside the repo copy. In a checkout it
# lives under os/ftx-2027-iec alongside the setup wizard.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "repo" if (HERE / "repo").is_dir() else HERE.parents[1]))
from mule.sysfs import NETWORK_ROOT, network_modules  # noqa: E402

# install.sh puts this file alone in /opt/fml-ftx; the others stay in the repo there.
OTHERS = HERE / "repo/os/ftx-2027-iec"
sys.path.insert(1, str(OTHERS if OTHERS.is_dir() else HERE))

#: The OpenTAKServer SSL CoT port participants connect to (OTS default,
#: OTS_SSL_STREAMING_PORT in opentakserver/defaultconfig.py at 1.8.4).
OTS_SSL_PORT = 8089
#: Certificate enrollment port (OpenTAKServer-Installer nginx config, 0381aac).
OTS_ENROLL_PORT = 8446
#: Below this free space the map and database stores are at risk.
MIN_FREE_BYTES = 1_000_000_000
#: A clock earlier than this cannot be right: it predates this software. A Pi 4
#: has no real-time clock, so a node booted without a time source starts at its
#: last saved time; TLS certificate checks depend on it.
EARLIEST_PLAUSIBLE = datetime(2026, 12, 1, tzinfo=UTC)
#: Where ftx_heal.py records the TAK processes it restarted (backlog B-22).
HEAL_STATE = Path("/var/lib/fml-ftx/heal.json")
#: How far back a restart still shows on the status page.
RESTART_WINDOW_S = 3600
#: The setup wizard's node list on the TAK host (ftx_setup.py NodeRegistry).
REGISTRY = Path("/var/lib/fml-ftx/setup/nodes.json")
#: When each node link was first seen down, kept between runs (backlog B-22).
LINKS_STATE = Path("/var/lib/fml-ftx/links.json")
#: Every node serves its portal on port 80 (templates/nginx-portal.conf), so a
#: connection to it says the HaLow path to that node carries traffic.
PORTAL_PORT = 80

#: Written by ftx_replica.py pull and ftx_failover.py check on the standby.
PULL_RESULT = Path("/var/lib/fml-ftx/replica-pull.json")
#: Installed only on the standby node.
PULL_TIMER = Path("/etc/systemd/system/ftx-replica-pull.timer")
TAKEOVER_FAILED = Path("/var/lib/fml-ftx/takeover-failed.txt")
#: Automatic restarts after which a unit that is not active counts as failed.
RESTART_LOOP = 3
IP = "/usr/sbin/ip"
IW = "/usr/sbin/iw"
BATCTL = "/usr/sbin/batctl"
DNS_PORT = 53
VCGENCMD = "/usr/bin/vcgencmd"
#: The longest any command may run. Each answers in well under a second; one
#: that hangs reads as ``unknown`` instead of holding the page.
COMMAND_TIMEOUT_S = 5

Check = Callable[[], str]


def unit_active(unit: str) -> Check:
    """Check that a systemd unit is active; ``unknown`` if systemctl cannot say."""

    def run() -> str:
        try:
            r = subprocess.run(  # noqa: S603 (fixed argv, no shell)
                [
                    "/usr/bin/systemctl",
                    "show",
                    unit,
                    "--property=ActiveState,SubState,NRestarts",
                ],
                capture_output=True,
                text=True,
                timeout=COMMAND_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "unknown"
        values = dict(x.split("=", 1) for x in r.stdout.splitlines() if "=" in x)
        state = values.get("ActiveState")
        if state == "active":
            return "ok"
        if state in ("inactive", "failed", "deactivating"):
            return "bad"
        # A first start is unknown. One that keeps failing is not: the LoRa
        # gateway restarted more than 40 times as "unknown" on 2026-12-18.
        if int(values.get("NRestarts") or 0) >= RESTART_LOOP:
            return "bad"
        return "unknown"

    return run


def tcp_open(host: str, port: int) -> Check:
    """Something accepts a TCP connection at host:port."""

    def run() -> str:
        try:
            with socket.create_connection((host, port), timeout=3):
                return "ok"
        except OSError:
            return "bad"

    return run


def names_answered(
    address: str, service: Check | None = None, port: int = DNS_PORT
) -> Check:
    """Check that phones get names here: the service runs, and answers them.

    It ran without this node's own address once, and phones found nothing (BB-200).
    """

    def run() -> str:
        state = (service or unit_active("dnsmasq.service"))()
        return tcp_open(address, port)() if state == "ok" else state

    return run


def http_ok(url: str) -> Check:
    """Check that an HTTP GET returns 2xx."""

    def run() -> str:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 (local http)
                return "ok" if 200 <= r.status < 300 else "bad"
        except OSError:
            return "bad"

    return run


def clock_plausible(now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> Check:
    """Check that the node's clock is not obviously in the past."""
    return lambda: "ok" if now() >= EARLIEST_PLAUSIBLE else "bad"


#: What ftx_clock.py decided last on the TAK host (Program Owner, 2026-12-18:
#: the host's time from the phones' clocks, no clock modules).
CLOCK_STATE = Path("/run/fml-ftx/clock.json")


#: Phones that agree on a larger difference than this make the clock row bad.
CLOCK_DIFFERS_S = 5.0


def clock_confirmed(path: Path = CLOCK_STATE) -> Check:
    """Check that network time, phones or the administrator set the clock.

    Unknown until ftx_clock.py has run once since boot; bad while nothing has
    confirmed the time, which is when the guide's manual step is needed.
    """

    def run() -> str:
        try:
            source = json.loads(path.read_text("utf-8")).get("source")
        except (OSError, ValueError, AttributeError):
            return "unknown"
        if source not in {"network", "phones", "administrator"}:
            return "bad"
        return "bad" if clock_differs(path) else "ok"

    return run


def clock_differs(path: Path = CLOCK_STATE) -> float | None:
    """Seconds by which enough agreeing phones differ from this clock, if many."""
    try:
        offset = json.loads(path.read_text("utf-8")).get("phones_offset")
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(offset, int | float) and abs(offset) > CLOCK_DIFFERS_S:
        return float(offset)
    return None


def clock_note(path: Path = CLOCK_STATE) -> str:
    """Say who set the clock and when, and how far off the phones say it is."""
    try:
        state = json.loads(path.read_text("utf-8"))
        source, set_at = state.get("source"), state.get("set_at")
    except (OSError, ValueError, AttributeError):
        return ""
    if source == "network":
        lost = state.get("network") is False
        note = (
            "set by network time, which is gone now" if lost else "follows network time"
        )
    elif source in {"phones", "administrator"} and set_at:
        when = time.strftime("%H:%M on %d %b", time.localtime(set_at))
        note = f"set by the {source} at {when} node time"
    else:
        return "set it from the setup page"
    if (offset := clock_differs(path)) is not None:
        way = "ahead of" if offset > 0 else "behind"
        note += f"; the phones are {abs(offset):.0f} s {way} it"
    return note


#: Written by OpenTAKServer's patched EUD handler (ftx_callsign.py) when a
#: second device tries a callsign another device holds; OTS 1.8.4 drops it.
CALLSIGN_REPORT = Path("/var/lib/fml-ftx/ots-reports/callsign-conflicts.json")
#: How far back the status page looks for a clash.
CALLSIGN_WINDOW_S = 3600


def callsigns_unique(
    path: Path = CALLSIGN_REPORT, now: Callable[[], float] = time.time
) -> Check:
    """Check that no second device tried a callsign in use in the last hour."""

    def run() -> str:
        try:
            entries = json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return "ok"
        except (OSError, ValueError):
            return "unknown"
        if not isinstance(entries, list):
            return "unknown"
        recent = [
            e
            for e in entries
            if isinstance(e, dict) and now() - float(e.get("at", 0)) < CALLSIGN_WINDOW_S
        ]
        return "bad" if recent else "ok"

    return run


#: Written by ftx_failover.py when this node took over as the TAK host.
TAKEOVER = Path("/var/lib/fml-ftx/takeover.json")


def takeover_blocks(path: Path = TAKEOVER) -> Check:
    """Check that the copy this host took over from had the old host's blocks.

    Bad when the old host's heartbeat named a newer blocklist than the copy:
    someone blocked after the copy was made can sign in again until the
    administrator blocks them here (DEPLOYMENT-GUIDE.md, host loss).
    """

    def run() -> str:
        try:
            value = json.loads(path.read_text("utf-8")).get("blocked_list")
        except (OSError, ValueError, AttributeError):
            return "unknown"
        return {"current": "ok", "older": "bad"}.get(value, "unknown")

    return run


def disk_free(path: str) -> Check:
    """At least MIN_FREE_BYTES free where the stores live."""

    def run() -> str:
        try:
            return "ok" if shutil.disk_usage(path).free >= MIN_FREE_BYTES else "bad"
        except OSError:
            return "unknown"

    return run


def no_recent_restarts(
    path: Path = HEAL_STATE, now: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> Check:
    """Check that ftx_heal.py restarted no TAK process in the last hour."""

    def run() -> str:
        try:
            restarts = json.loads(path.read_text("utf-8")).get("restarts", [])
        except (OSError, ValueError):
            return "unknown"
        cutoff = now().timestamp() - RESTART_WINDOW_S
        recent = [
            r
            for r in restarts
            if datetime.fromisoformat(
                r.get("at", "1970-01-01T00:00:00+00:00")
            ).timestamp()
            >= cutoff
        ]
        return "bad" if recent else "ok"

    return run


def peers(node: dict[str, Any], registry: Path = REGISTRY) -> list[tuple[str, str]]:
    """Return the nodes this node watches its link to, as (name, address).

    An access node watches the TAK host. The TAK host watches every node the
    setup page approved; addresses follow from the index (ftx_setup.node_for).
    """
    if node.get("role") != "authority":
        return [("TAK host", node["authority"])] if node.get("authority") else []
    try:
        nodes = json.loads(registry.read_text("utf-8")).get("nodes", {})
        net = ipaddress.IPv4Network(node["network"])
    except (OSError, ValueError, KeyError):
        return []
    indexes = sorted(int(n["index"]) for n in nodes.values() if n.get("index"))
    return [(f"mule-{i}", str(net.network_address + i)) for i in indexes]


def link_checks(
    links: list[tuple[str, str]],
    state_path: Path = LINKS_STATE,
    probe: Callable[[str], Check] = lambda a: tcp_open(a, PORTAL_PORT),
    now: Callable[[], float] = time.time,
) -> list[dict[str, str]]:
    """Check each node link, noting when a link that is down went down."""
    try:
        down: dict[str, float] = json.loads(state_path.read_text("utf-8"))
    except (OSError, ValueError):
        down = {}
    out = []
    seen = {}
    for name, address in links:
        result = evaluate([(f"Link to {name} ({address})", probe(address))])[0]
        if result["state"] == "bad":
            seen[address] = down.get(address, now())
            since = time.strftime("%H:%M", time.localtime(seen[address]))
            result["note"] = f"down since {since} node time"
        out.append(result)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_name(state_path.name + ".tmp")
    tmp.write_text(json.dumps(seen) + "\n", "utf-8")
    tmp.replace(state_path)
    return out


#: Written by the LoRa gateway when it hears the TAK host (ftx_failover.py).
HEARTBEAT = Path("/run/fml-ftx-gw/heartbeat.json")
#: Heartbeats come each minute; two may be lost.
HEARTBEAT_FRESH_S = 180.0


def cut_off(
    node: dict[str, Any],
    links: list[dict[str, str]],
    path: Path = HEARTBEAT,
    now: Callable[[], float] = time.monotonic,
) -> list[dict[str, str]]:
    """Say so when this node hears the host on LoRa but cannot reach it.

    It rightly does not take over then, so its phones have no TAK server and
    waiting does not help them.
    """
    if node.get("role") == "authority" or not any(x["state"] == "bad" for x in links):
        return []
    try:
        age = now() - float(json.loads(path.read_text("utf-8"))["heard_monotonic"])
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if not 0 <= age < HEARTBEAT_FRESH_S:
        return []
    return [
        {
            "label": "Cut off from the host, LoRa only",
            "state": "bad",
            "note": "TAK does not work on this Wi-Fi now: move to the host's "
            "Wi-Fi, or use your own radio",
        }
    ]


def standby_rows(
    node: dict[str, Any], links: list[dict[str, str]]
) -> list[dict[str, str]]:
    """Return what the standby says about a takeover (B-116); elsewhere nothing."""
    if node.get("role") == "authority" or not (
        node.get("lora") and PULL_TIMER.exists()
    ):
        return []
    import ftx_failover
    import ftx_standby

    gone = any(x["state"] == "bad" for x in links)
    return ftx_standby.rows(gone, listening=ftx_failover.gateway_listening_since())


#: Written by the LoRa gateway's ExecStopPost when systemd stopped it because it
#: stood still or its radio stopped answering (BB-121; fml-lora-gw.py note_stop).
GW_STOPPED = Path("/var/lib/fml-ftx/gw/stopped.json")
GW_STOPPED_ROW = "LoRa gateway kept running in the last hour"


def gateway_stops(
    path: Path = GW_STOPPED, now: Callable[[], float] = time.time
) -> list[dict[str, str]]:
    """Say when the LoRa gateway last stood still and was started again."""
    try:
        record = json.loads(path.read_text("utf-8"))
        at, count = float(record["at"]), int(record.get("count", 1))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    why = (
        "its radio stopped answering"
        if record.get("why") == "radio stuck"
        else "it stood still"
    )
    when = time.strftime("%a %H:%M", time.localtime(at))
    times = "once" if count == 1 else f"{count} times"
    return [
        {
            "label": GW_STOPPED_ROW,
            "state": "bad" if 0 <= now() - at < RESTART_WINDOW_S else "ok",
            "note": f"last stopped {when} node time because {why}, and started "
            f"again by itself; {times} since installed. Nothing crosses LoRa for "
            "about a minute each time. journalctl -u ftx-lora-gw names the line",
        }
    ]


#: Written by the LoRa gateway each minute (fml-lora-gw.py --radio-heard, B-41).
RADIO_HEARD = Path("/run/fml-ftx-gw/radio-heard.json")
RADIO_HEARD_ROW = "LoRa radio hears other radios"
#: Silence after which a radio may be deaf. The host's heartbeat comes each minute
#: and the gateway records only every minute, so ten minutes is many beats; a
#: judgement.
RADIO_DEAF_S = 600.0


def radio_hears(
    node: dict[str, Any],
    path: Path = RADIO_HEARD,
    now: Callable[[], float] = time.monotonic,
) -> list[dict[str, str]]:
    """Warn when this node's radio hears nothing, on a node that could take over.

    A warning only: the takeover rules do not change (FINAL-SPRINT.md, part 1). The
    TAK host is left out: nobody may be on LoRa, and it takes over from nobody.
    """
    if node.get("role") == "authority" or not node.get("lora"):
        return []
    try:
        record = json.loads(path.read_text("utf-8"))
        opened = float(record["opened_monotonic"])
        heard = record.get("heard_monotonic")
        heard = None if heard is None else float(heard)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    silent = now() - (opened if heard is None else heard)
    if silent < RADIO_DEAF_S:
        return [{"label": RADIO_HEARD_ROW, "state": "ok"}]
    since = "since the gateway started" if heard is None else "lately"
    return [
        {
            "label": RADIO_HEARD_ROW,
            "state": "bad",
            "note": f"nothing heard on LoRa {since}, for {round(silent / 60)} minutes. "
            "Check this node's LoRa antenna and radio. While it hears nothing, it "
            "cannot hear the host either, and may take over from a host that is still "
            "running",
        }
    ]


STANDBY_COPY = "Standby holds a copy of the host"
PARSER_ROW = "TAK messages being recorded"
MAPS_ROW = "Maps on this node"
MAPS_DIR = Path("/var/lib/fml-ftx/maps")


def maps_served(folder: Path = MAPS_DIR, service: Check | None = None) -> Check:
    """Whether the map service runs; ``unknown`` while there is nothing to serve.

    The service does not start without a map, which is not a fault (BB-39).
    """
    served = service or unit_active("ftx-martin.service")

    def run() -> str:
        return served() if any(folder.glob("*.mbtiles")) else "unknown"

    return run


#: The standby's row for the radio a takeover needs.
STANDBY_LORA = "LoRa radio for a takeover"


def with_notes(row: dict[str, str]) -> dict[str, str]:
    """Add the sentence that says what a row's state means, where one is needed."""
    if row["label"] == STANDBY_LORA and row["state"] == "bad":
        return {
            **row,
            "note": "no LoRa radio: this standby cannot tell that the host is gone, "
            "so it never takes over",
        }
    if row["label"] == AP_ROW and row["state"] == "bad":
        return {**row, "note": ap_note()}
    if row["label"] == "Clock confirmed":
        return {**row, "note": clock_note()}
    if row["label"] == MAPS_ROW and row["state"] == "unknown":
        return {**row, "note": "no maps installed yet"}
    return row


def standby_copy_ok(path: Path | None = None) -> Check:
    """Whether the standby fetched a copy, and did not refuse the last one."""

    def run() -> str:
        try:
            text = (path or PULL_RESULT).read_text("utf-8")
        except FileNotFoundError:
            return "bad"  # none yet: a takeover would have nothing to start from
        return "bad" if json.loads(text)["refused"] else "ok"

    return run


#: What ftx_ap_health.py found at its last check (every 30 s).
AP_STATE = Path("/run/fml-ftx-ap.json")
AP_ROW = "Wi-Fi taking phones"
#: Older than this, the check itself has stopped: say so rather than trust it.
AP_STALE_S = 120


def ap_taking_phones(
    path: Path = AP_STATE,
    service: Check | None = None,
    now: Callable[[], float] = time.time,
) -> Check:
    """Whether the access point takes phones, as ftx_ap_health.py last found.

    Bench, 2026-12-19: hostapd's unit stayed active while the access point took
    no phones, so a row from the unit alone stayed green.
    """

    def run() -> str:
        try:
            found = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            # Not checked yet since start: the unit is all there is to go on.
            return (service or unit_active("ftx-hostapd.service"))()
        age = now() - float(found.get("checked", 0))
        if not 0 <= age < AP_STALE_S:
            return "unknown"
        return "ok" if found.get("ok") else "bad"

    return run


def ap_note(path: Path = AP_STATE) -> str:
    """Say why the access point is not taking phones, and what was done."""
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return ""
    restarts = len(found.get("restarts", []))
    done = (
        "restarted it as often as allowed; restart the node or replug its radio"
        if found.get("gave_up")
        else f"restarted it {restarts} times in 15 minutes"
        if restarts
        else "restarting it if this lasts a minute"
    )
    return f"{found.get('why', 'not taking phones')}; {done}"


def checks_for(node: dict[str, Any], authority: str) -> list[tuple[str, Check]]:
    """Return the checks one node runs, from its manifest."""
    out: list[tuple[str, Check]] = [
        (AP_ROW, ap_taking_phones()),
        (
            "Addresses and names for phones",
            names_answered(node.get("address", "127.0.0.1")),
        ),
        (MAPS_ROW, maps_served()),
        (
            "TAK server reachable",
            tcp_open(authority, OTS_SSL_PORT),
        ),
        ("Enrollment reachable", tcp_open(authority, OTS_ENROLL_PORT)),
        ("Node clock", clock_plausible()),
        ("Storage", disk_free("/var/lib")),
    ]
    if node.get("role") == "authority":
        out.insert(2, ("TAK server process", unit_active("opentakserver.service")))
        # Without these phones stay connected, but nothing new is kept (B-116).
        out.insert(3, (PARSER_ROW, unit_active("cot_parser.service")))
        out.append(("No TAK restarts in the last hour", no_recent_restarts()))
        out.append(("Clock confirmed", clock_confirmed()))
        out.append(("No callsign used by two devices", callsigns_unique()))
        if TAKEOVER.exists():
            out.append(("Blocked list current after takeover", takeover_blocks()))
    if PULL_TIMER.exists() and node.get("role") != "authority":
        out.append((STANDBY_COPY, standby_copy_ok()))
        # BB-23: a standby hears that the host is gone only on LoRa
        # (ftx_failover.decide_standby), so without a radio it never takes over.
        out.append((STANDBY_LORA, lambda: "ok" if node.get("lora") else "bad"))
    if TAKEOVER_FAILED.exists():
        out.append(("Last takeover attempt worked", lambda: "bad"))
    if node.get("lora"):
        out.append(("Meshtastic gateway", unit_active("ftx-lora-gw.service")))
    return out


def mesh_presence(
    node: dict[str, Any], root: Path = NETWORK_ROOT
) -> list[dict[str, str]]:
    """Report interface presence and driver match, never peer or path health."""
    links = node.get("mesh_links", [])
    if not links:
        return []
    modules = network_modules(root)
    expected = node.get("mesh_drivers")
    rows = []
    for name in links:
        state = "unknown"
        if modules is not None:
            state = "ok" if name in modules else "bad"
        rows.append({"label": f"Mesh interface {name} present", "state": state})
        # B-24: a replacement can reuse the interface name. Older manifests
        # have no driver expectation, and built-in drivers can lack a module.
        driver = expected.get(name) if isinstance(expected, dict) else None
        observed = modules.get(name) if modules is not None else None
        match = "unknown"
        if isinstance(driver, str) and driver and observed:
            match = "ok" if observed == driver else "bad"
        rows.append({"label": f"Expected mesh driver on {name}", "state": match})
    return rows


def power_row(text: str | None) -> list[dict[str, str]]:
    """Report undervoltage since start, from ``vcgencmd get_throttled``.

    Raspberry Pi documentation, vcgencmd: bit 0 is "Undervoltage detected" and
    bit 16 "Undervoltage has occurred". No row on a board without the command.
    """
    if text is None or "=" not in text:
        return []
    try:
        bits = int(text.strip().split("=", 1)[1], 16)
    except ValueError:
        return [{"label": "Power supply", "state": "unknown"}]
    if bits & 0x1:
        note = "too weak now: use the official supply and cable"
    elif bits & 0x10000:
        note = "was too weak since the last start: check the supply and cable"
    else:
        return [{"label": "Power supply", "state": "ok"}]
    return [{"label": "Power supply", "state": "bad", "note": note}]


#: Raspberry Pi documentation, "Frequency management and thermal control": a Pi 4
#: slows its processor from 80 C. The first is a warning before that, chosen here.
HOT_C = 75.0
TOO_HOT_C = 80.0
THERMOMETER = Path("/sys/class/thermal/thermal_zone0/temp")


def slowed_by_heat(flags: int) -> bool:
    """Whether four get_throttled bits mean heat slowed the processor.

    Bit 3 is the temperature limit. Bits 1 and 2, capped and throttled, have two
    causes: with bit 0 set it is weak power, which power_row reports.
    """
    return bool(flags & 0x8) or bool(flags & 0x6 and not flags & 0x1)


def temperature_row(milli: str | None, flags: str | None) -> list[dict[str, str]]:
    """Report the processor's temperature, and whether heat slows it down.

    ``milli`` is the kernel's thousandths of a degree. No row without a thermometer.
    """
    if milli is None:
        return []
    row = {"label": "Temperature", "state": "unknown"}
    try:
        degrees = int(milli) / 1000
    except ValueError:
        return [row]
    try:
        bits = int((flags or "").strip().split("=", 1)[1], 16)
    except (IndexError, ValueError):
        bits = 0
    note, state = f"{degrees:.0f} C", "ok"
    if slowed_by_heat(bits & 0xF):
        note, state = f"{note}, slowed down by heat now: shade it, let air in", "bad"
    elif degrees >= TOO_HOT_C:
        note, state = f"{note}, too hot: shade it, let air in", "bad"
    elif degrees >= HOT_C:
        note = f"{note}, getting hot: shade it, let air in"
    elif slowed_by_heat(bits >> 16):
        note = f"{note}, slowed down by heat since the last start"
    return [{**row, "state": state, "note": note}]


def thermometer(path: Path = THERMOMETER) -> str | None:
    """Return the kernel's reading, or None on a board without one."""
    try:
        return path.read_text("utf-8").strip()
    except OSError:
        return None


def mesh_joined(
    name: str, links: object, info: str | None, neighbours: str | None
) -> dict[str, str]:
    """Report whether one mesh radio carries the mesh, and who it hears.

    Presence and driver both read ``ok`` for five hours on 2026-12-18 while the
    radio was down. No neighbour is not a fault: the node may be the only one.
    """
    row = {"label": f"Mesh radio {name} joined", "state": "unknown"}
    if not isinstance(links, list):
        return row
    link = next((x for x in links if x.get("ifname") == name), None)
    if link is None:  # unplugged or dead: iw cannot read it either
        return {**row, "state": "bad"}
    if info is None:
        return row
    flags = link.get("flags", [])
    # Dormant (LOWER_UP with NO-CARRIER) is not running yet: not joined.
    joined = (
        "LOWER_UP" in flags
        and "NO-CARRIER" not in flags
        and link.get("master") == "bat0"
        and "type mesh point" in info
    )
    if not joined:
        return {**row, "state": "bad"}
    if neighbours is None:
        return {**row, "state": "ok"}
    count = sum(x.split()[:1] == [name] for x in neighbours.splitlines())
    return {
        **row,
        "state": "ok",
        "note": f"{count} neighbour" + ("" if count == 1 else "s"),
    }


def output(cmd: list[str]) -> str | None:
    """Return a command's output, or None when it cannot run or fails."""
    try:
        r = subprocess.run(  # noqa: S603 (fixed argv, no shell)
            cmd, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def mesh_state(node: dict[str, Any]) -> list[dict[str, str]]:
    """Return one row for each configured mesh radio, from the kernel's view."""
    names = node.get("mesh_links", [])
    if not names:
        return []
    text = output([IP, "-j", "link", "show"])
    links = json.loads(text) if text else None
    peers = output([BATCTL, "meshif", "bat0", "neighbors", "-H"])
    return [mesh_joined(n, links, output([IW, "dev", n, "info"]), peers) for n in names]


def evaluate(checks: list[tuple[str, Check]]) -> list[dict[str, str]]:
    """Run every check; a check that raises is ``unknown``, never ``ok``."""
    results = []
    for label, check in checks:
        try:
            state = check()
        except Exception:
            state = "unknown"
        if state not in ("ok", "bad", "unknown"):
            state = "unknown"
        results.append({"label": label, "state": state})
    return results


def extras(conf: Path = Path("/etc/fml-ftx")) -> dict[str, bool]:
    """Say which extras the administrator has on, for templates/do.html."""
    import ftx_recordings
    import ftx_video
    import ftx_voice

    return {
        "video": ftx_video.is_on(conf),
        "voice": ftx_voice.is_on(conf),
        "recordings": ftx_recordings.is_on(conf),
    }


def write(node: dict[str, Any], results: list[dict[str, str]], out: Path) -> Path:
    """Write status.json atomically, so the page never reads half a file."""
    doc = {
        "node": node.get("node", "?"),
        "role": node.get("role", "?"),
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "age_note": time.strftime("%H:%M:%S node time"),
        "checks": results,
    }
    if node.get("role") == "authority":
        doc["extras"] = extras()
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / ".status.json.tmp"
    tmp.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
    final = out / "status.json"
    tmp.replace(final)
    return final


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--node", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument(
        "--authority", help="authority address (default: ots.<domain> lookup)"
    )
    a = p.parse_args(argv)
    node = json.loads(a.node.read_text("utf-8"))
    authority = a.authority or f"ots.{node.get('domain', 'invalid')}"
    results = [
        with_notes(r) for r in evaluate(checks_for(node, authority))
    ] + mesh_presence(node)
    flags = output([VCGENCMD, "get_throttled"])
    results += power_row(flags) + temperature_row(thermometer(), flags)
    links = link_checks(peers(node))
    results = standby_rows(node, links) + results
    results += cut_off(node, links) + mesh_state(node) + links
    if node.get("lora"):
        results += gateway_stops() + radio_hears(node)
    write(node, results, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
