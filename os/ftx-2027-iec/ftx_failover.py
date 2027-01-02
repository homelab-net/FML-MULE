#!/usr/bin/env python3
"""Take over as the TAK host when it is gone; step down when another took over.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/), backlog B-26. The Program
Owner chose on 2026-12-15 that failover is automatic, that LoRa heartbeats
tell a dead host apart from a broken HaLow link, and the defaults: a takeover
after 3 minutes of silence on both, and after a split the newer host wins,
the old one steps down and keeps what it recorded meanwhile in a file. This
changes his 2026-10-18 decision that no node starts a TAK server of its own
during a partition (TBR-HA-01), for this exercise.

Runs as root every 15 s (ftx-failover.timer) on the host and the standby.

On the standby (ftx_render.STANDBY_INDEX):
  - automatic promotion requires the copy and heartbeat to agree on a
    takeover number at least as new as the local record;
  - it promotes at once when the host's LoRa heartbeat says "handover";
  - it promotes when the host has answered neither on HaLow (its TAK port) nor
    on LoRa (its heartbeat) for SILENCE_S;
  - it never promotes while the host is still heard on LoRa (the HaLow link is
    down, not the host: the LoRa fallback carries positions and chat), before
    it holds a copy of the host, or when it has never heard the host's
    heartbeat at all (with no LoRa path a dead host and a broken link look the
    same, and a takeover would make two hosts);
  - nor on LoRa silence its own gateway could not have heard: the gateway
    must have run without a break for SILENCE_S (its radio unplugged, or the
    gateway hung or restarting, the host's heartbeats went unheard here).

On the host:
  - it steps down when it hears another host's heartbeat with a higher
    takeover number: it saves a copy of what it holds to a file, becomes the
    standby at the standby's address and restarts. Its address is also
    fenced by Duplicate Address Detection (templates/br0.network).
  - when it starts, it holds its address back for up to GATE_WAIT_S while it
    asks over HaLow whether another host answers for it (BB-37, below), and
    steps down if one does.
  - when its address is gone while it runs, it takes it back the same way, or
    says nothing on LoRa until it can, so that the standby takes over (BB-104).
  - two hosts tell each other their takeover numbers over the mesh, without an
    address (ftx_peer.py, BB-68): the higher one waits for the lower to step
    down, whichever started first.

  gate      on the host at boot (ftx-host-gate.service): take the host's
            address only once no other host answers for it.
  handover  on the host: give the standby a fresh copy and have it take over
            at once, or go on as before and say why (ftx_handover.py).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import socket
import struct
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
CONF = Path("/etc/fml-ftx")
STATE = Path("/var/lib/fml-ftx")
#: Written by the LoRa gateway when it hears another node's host heartbeat.
HEARTBEAT_FILE = Path("/run/fml-ftx-gw/heartbeat.json")
# TBR-HA-01: monotonic timestamps are comparable only within this boot.
# Keep the probe in root-owned /run, outside the gateway's writable directory.
FAILOVER_STATE = Path("/run/fml-ftx-failover.json")
#: The Program Owner's choice, 2026-12-15 ("Use the defaults"): 3 minutes of
#: silence on both HaLow and LoRa before a takeover.
SILENCE_S = 180.0
#: How often a check runs (units/ftx-failover.timer, OnUnitActiveSec=).
CHECK_S = 15.0
#: What decide_standby says while the host answers.
HOST_ANSWERS = "the host answers over IP"
#: How often one check asks again while the host answers (BB-94). The silence is
#: counted from the first question without an answer, so this is how late it can
#: begin; a check each 15 s made that 15 s.
ASK_EVERY_S = 3.0
#: The host's TAK port, which phones use: the standby's HaLow check.
TAK_PORT = 8089
#: What the standby asks between two checks. TAK is left alone then: it starts a
#: process for every connection, and asking it each 3 s loaded the host (BB-96).
WEB_PORT = 80
PROBE_TIMEOUT_S = 5.0
#: The standby's LoRa gateway (ftx_render plan). It exits when its radio goes
#: and a hung one is restarted by its watchdog (units/ftx-lora-gw.service), so
#: while it has stayed active its radio has been connected and its loop alive.
GATEWAY_UNIT = "ftx-lora-gw.service"

# --- BB-37: a host that starts holds its address back --------------------------
# A host that comes back after its standby took over used to take the host's
# address at once, from its own network file, before batman-adv had found the
# other host over HaLow: two hosts, and phones that reached either. The
# Program Owner chose on 2026-12-19 ("Yes to UI and fix") that a returning host
# waits up to a minute and steps down if a newer host answers.
GATE_WAIT_S = 60.0
#: How long a node that has just taken over asks once its mesh radios have
#: joined (BB-65), and at most GATE_WAIT_S in all. The standby reached this
#: start only after SILENCE_S of silence on both links, so it is not the host
#: that comes back unaware of another. Measured on the two Pis (2026-12-21):
#: the radio joined 13 s after the gate began, and a peer link formed within
#: 1 s of both radios being on the mesh.
FRESH_WAIT_S = 15.0
#: networkd asks too, before it gives the address (host_address_dropin): RFC 5227
#: section 1.1, three probes at least 1 s apart and then 2 s, so 4 s or more. They
#: count, so the asking is still FRESH_WAIT_S in all and not 4 to 7 s longer (BB-94).
ADDRESS_ASKS_S = 4.0
#: The batman-adv interface the mesh radios are members of (ftx_mesh.MESH).
MESH = "bat0"
#: How long another host that answers gets to say its takeover number (BB-68).
PEER_WAIT_S = 10.0
#: How long the newer host waits for the older one to step down. The older one
#: checks from 2 minutes after its start, every 15 s (units/ftx-failover.timer),
#: then stops its services and saves what it holds.
YIELD_WAIT_S = 240.0
#: How often the gate asks while it waits.
GATE_EVERY_S = 1.0
#: How long one question waits for an answer.
ARP_WAIT_S = 1.0
#: How long the gate waits for br0 to exist, and then for its address to come up.
LINK_WAIT_S = 30.0
ADDRESS_WAIT_S = 20.0
#: How often the gate gives networkd the address before it asks a person.
ADDRESS_TRIES = 2
#: What the gate found, for the check that steps the host down (root-only /run).
GATE_STATE = Path("/run/fml-ftx-host-gate.json")
#: The start-up check that first finished a takeover: its number and boot. Only
#: that boot gets the short wait, not a later one that finds the role change
#: still open (BB-65).
TAKEOVER_BOOT = "takeover-boot.json"
#: The unit that runs the gate. Active only once the gate gave the address.
GATE_UNIT = "ftx-host-gate.service"
#: The LoRa gateway says nothing while this exists (ftx_render.ADDRESS_LOST_FILE).
#: Not the file of a failed gate: that one also silences ftx_peer.py, which has to
#: tell an older host to step down.
ADDRESS_LOST = Path("/run/fml-ftx-host-address-lost")
#: The host's address, written by the gate. systemd.network(5): "Along with the
#: network file foo.network, a "drop-in" directory foo.network.d/ may exist.
#: All files with the suffix ".conf" from this directory will be merged in the
#: alphanumeric order and parsed after the main file itself has been parsed."
#: and "drop-in ".d" directories can be placed in /usr/lib/systemd/network or
#: /run/systemd/network directories." /run is emptied at every boot, so a host
#: that does not pass the gate has no address from an earlier boot. Omitted,
#: the host never takes its address (templates/br0.network leaves it out).
HOST_ADDRESS_DROPIN = Path(
    "/run/systemd/network/11-ftx-br0.network.d/50-ftx-host-address.conf"
)
#: The host's list of nodes (ftx_setup.NodeRegistry), copied to the standby.
REGISTRY = STATE / "setup" / "nodes.json"
BRIDGE = "br0"
ETH_P_ARP = 0x0806


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def elapsed(now: float, observed: object) -> float | None:
    """Return local elapsed seconds only when the observation precedes now."""
    # Gateway receipt times and the port probe use this node's clock.
    if isinstance(observed, bool) or not isinstance(observed, (int, float)):
        return None
    try:
        age = now - observed
    except OverflowError:
        return None
    return age if math.isfinite(age) and age >= 0 else None


def valid_heartbeat(heartbeat: dict[str, Any]) -> bool:
    """Match the gateway's read_heartbeat number range and states."""
    number = heartbeat.get("epoch")
    return (
        type(number) is int
        and 0 <= number < 1 << 31
        and heartbeat.get("state") in ("up", "handover")
    )


def decide_standby(
    now: float,
    halow_down_since: float | None,
    heartbeat: dict[str, Any] | None,
    have_copy: bool,
    own_epoch: int,
    *,
    listening_since: float | None = None,
) -> tuple[str, str]:
    """Return ("promote" or "wait", why) for the standby.

    ``halow_down_since`` is when the host's TAK port first stopped answering
    over HaLow, None while it answers. ``heartbeat`` is the newest host
    heartbeat heard on LoRa, with "heard_monotonic", "epoch" and "state".
    ``listening_since`` is when this node's LoRa gateway last started and has
    run since, None while it is not running: silence counts only from then.
    """
    if not have_copy:
        return "wait", "no copy of the host yet"
    if heartbeat is None:
        return "wait", (
            "the host has never been heard on LoRa, so a dead host cannot be "
            "told from a broken HaLow link"
        )
    if not valid_heartbeat(heartbeat) or heartbeat["epoch"] < own_epoch:
        return "wait", "invalid or older host heartbeat"
    silent_lora = elapsed(now, heartbeat.get("heard_monotonic"))
    if silent_lora is None:
        return "wait", "unusable local heartbeat receipt time"
    if silent_lora < SILENCE_S and heartbeat.get("state") == "handover":
        return "promote", "the host handed over"
    if halow_down_since is None:
        return "wait", HOST_ANSWERS
    if silent_lora < SILENCE_S:
        return "wait", "the host is alive on LoRa: the HaLow link is down"
    silent_halow = elapsed(now, halow_down_since)
    if silent_halow is None:
        return "wait", "unusable local IP outage time"
    if silent_halow < SILENCE_S:
        return "wait", f"the host has been silent for {int(silent_halow)} s"
    # Hunt finding 3: a standby whose own radio or gateway died heard nothing
    # because of itself, and with HaLow down too it made a second host.
    listened = elapsed(now, listening_since)
    if listened is None:
        return "wait", (
            "this node's LoRa gateway is not running, so the host's silence on "
            "LoRa says nothing"
        )
    if listened < SILENCE_S:
        return "wait", (
            f"this node's LoRa gateway has listened for only {int(listened)} s"
        )
    return "promote", (
        f"the host silent on HaLow for {int(silent_halow)} s and on LoRa for "
        f"{int(silent_lora)} s"
    )


def time_left(
    now: float,
    halow_down_since: float | None,
    heartbeat: dict[str, Any] | None,
    listening_since: float | None,
) -> float | None:
    """Return the seconds until all three silences of decide_standby are over.

    None when one of them has not begun, or its time cannot be read.
    """
    silences = (
        elapsed(now, halow_down_since),
        elapsed(now, (heartbeat or {}).get("heard_monotonic")),
        elapsed(now, listening_since),
    )
    known = [s for s in silences if s is not None]
    if len(known) < len(silences):
        return None
    return max(0.0, SILENCE_S - min(known))


def check_when_due(
    run: Callable[[], dict[str, Any]],
    left: Callable[[], float | None],
    finish: Callable[[float], dict[str, Any]],
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run a check; if the silence ends before the next one, finish it here.

    ``finish`` gets the seconds left and runs a check that keeps asking the host
    until they are over (ask_until). It starts one question early, so the answer
    to the last one is in when the silence ends and not up to PROBE_TIMEOUT_S
    later (BB-91, BB-94). The silence itself is not shortened.
    """
    got = run()
    if got.get("role") != "standby" or got.get("action") != "wait":
        return got
    due = left()
    # 0 counts: the silence can run out while the first question waits.
    if due is None or due > CHECK_S:
        return got
    early = max(0.0, due - PROBE_TIMEOUT_S)
    if early:
        sleep(early)
    return finish(due - early)


def ask_until(
    end: float,
    answers: Callable[[float], bool],
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Ask the host again and again until ``end``; True at its first answer.

    ``answers`` gets how long that question may wait: never past the end by more
    than a second, and never so short that a live host cannot answer.
    """
    while True:
        remaining = end - clock()
        if answers(min(PROBE_TIMEOUT_S, max(1.0, remaining))):
            return True
        remaining = end - clock()
        if remaining <= 0:
            return False
        sleep(min(1.0, remaining))


def keep_asking(
    run: Callable[[float], dict[str, Any]],
    answers: Callable[[], bool],
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run a check; while the host answers the standby, ask again until the next.

    The first question without an answer is followed by a whole check, which asks
    the TAK port. If that is silent too, the silence counts from the first
    question (BB-94).
    """
    start = clock()
    got = run(start)
    while (
        got.get("why") == HOST_ANSWERS
        and clock() - start + ASK_EVERY_S + PROBE_TIMEOUT_S < CHECK_S
    ):
        sleep(ASK_EVERY_S)
        asked = clock()
        if not answers():
            return run(asked)
    return got


def decide_host(
    now: float, heartbeat: dict[str, Any] | None, own_epoch: int
) -> tuple[str, str]:
    """Return ("step_down" or "serve", why) for a node that is the host."""
    if heartbeat is None or not valid_heartbeat(heartbeat):
        return "serve", "no other host heard"
    age = elapsed(now, heartbeat.get("heard_monotonic"))
    if age is None or age >= SILENCE_S:
        return "serve", "no other host heard"
    if heartbeat.get("state") == "up" and heartbeat.get("epoch", -1) > own_epoch:
        return "step_down", (
            f"another host is serving with takeover number {heartbeat['epoch']}, "
            f"this one has {own_epoch}"
        )
    return "serve", "no newer host heard"


def standby_node(
    own: dict[str, Any], deployment: dict[str, Any], standby_index: int
) -> dict[str, Any]:
    """Return this node's file as the standby: the standby's index and address."""
    import ipaddress

    net = ipaddress.IPv4Network(deployment["lan"]["prefix"])
    node = dict(own)
    node.update(role="access", index=standby_index)
    node["address"] = str(net.network_address + standby_index)
    node["authority"] = deployment["lan"]["authority_address"]
    return node


def parse_listening_since(shown: str) -> float | None:
    """Read systemctl show's ActiveState and ActiveEnterTimestampMonotonic.

    org.freedesktop.systemd1(5): "ActiveEnterTimestampMonotonic, ... contain
    CLOCK_REALTIME and CLOCK_MONOTONIC 64-bit microsecond timestamps of the
    last time a unit left the inactive state, entered the active state, ...".
    time.monotonic() reads the same CLOCK_MONOTONIC on Linux. Returns seconds
    on that clock, or None unless the unit is active now.
    """
    props = dict(line.partition("=")[::2] for line in shown.splitlines())
    if props.get("ActiveState") != "active":
        return None
    try:
        usec = int(props.get("ActiveEnterTimestampMonotonic", ""))
    except ValueError:
        return None
    return usec / 1_000_000 if usec > 0 else None


def gateway_listening_since(
    unit: str = GATEWAY_UNIT,
    run: Callable[..., Any] = subprocess.run,
) -> float | None:
    """When this node's LoRa gateway last became active, if it is active now."""
    try:
        shown = run(
            [
                "/usr/bin/systemctl",
                "show",
                "--property=ActiveState",
                "--property=ActiveEnterTimestampMonotonic",
                unit,
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=PROBE_TIMEOUT_S,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_listening_since(shown)


def tak_port_answers(
    address: str, port: int = TAK_PORT, wait: float = PROBE_TIMEOUT_S
) -> bool:
    """Whether the host's TAK port accepts a connection over HaLow."""
    try:
        with socket.create_connection((address, port), wait):
            return True
    except OSError:
        return False


def web_port_answers(address: str) -> bool:
    """Whether the host is there, asked without costing its TAK server anything."""
    return tak_port_answers(address, WEB_PORT)


def host_address_dropin(address: str, prefixlen: int) -> str:
    """Return the network file part that gives br0 the host's address."""
    return (
        "# FTX host address, written by ftx_failover.py gate once no other host\n"
        "# answered for it (BB-37). /run: gone at the next boot.\n"
        "[Address]\n"
        f"Address={address}/{prefixlen}\n"
        "# Fencing as well (B-26): systemd.network(5), DuplicateAddressDetection=\n"
        '# "When "ipv4", performs IPv4 Address Conflict Detection. See RFC 5227."\n'
        "DuplicateAddressDetection=ipv4\n"
    )


def needs_wait(own_epoch: int, registry: dict[str, Any] | None, standby: int) -> bool:
    """Whether another host can exist: a standby was approved, or took over."""
    nodes = (registry or {}).get("nodes")
    approved = isinstance(nodes, dict) and any(
        isinstance(n, dict) and n.get("index") == standby for n in nodes.values()
    )
    return own_epoch > 0 or approved


def arp_frame(mac: bytes, target: bytes) -> bytes:
    """Return an ARP probe for target from mac (RFC 5227 section 2.1.1).

    RFC 5227: "The 'sender IP address' field MUST be set to all zeroes",
    so the probe asks without claiming the address.
    """
    arp = struct.pack("!HHBBH", 1, 0x0800, 6, 4, 1) + mac + bytes(4) + bytes(6) + target
    frame = b"\xff" * 6 + mac + struct.pack("!H", ETH_P_ARP) + arp
    return frame.ljust(60, b"\0")


def claims(packet: bytes, mac: bytes, target: bytes) -> bool:
    """Whether an Ethernet frame is another host's ARP for target.

    RFC 5227 section 2.1.1: "if the host receives any ARP packet (Request
    *or* Reply) on the interface where the probe is being performed, where the
    packet's 'sender IP address' is the address being probed for, then the host
    MUST treat this address as being in use by some other host".
    """
    return (
        len(packet) >= 42
        and packet[12:14] == struct.pack("!H", ETH_P_ARP)
        and packet[28:32] == target
        and packet[22:28] != mac
    )


def arp_answered(interface: str, address: str, wait: float = ARP_WAIT_S) -> bool:
    """Ask once on interface whether any host holds address (needs root)."""
    raw = Path(f"/sys/class/net/{interface}/address").read_text().strip()
    mac, target = bytes.fromhex(raw.replace(":", "")), socket.inet_aton(address)
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ARP)) as s:
        s.bind((interface, ETH_P_ARP))
        s.send(arp_frame(mac, target))
        deadline = time.monotonic() + wait
        while (left := deadline - time.monotonic()) > 0:
            s.settimeout(left)
            try:
                packet = s.recv(2048)
            except TimeoutError:
                return False
            if claims(packet, mac, target):
                return True
    return False


def gate(
    wait: bool,
    answered: Callable[[], bool],
    heartbeat: Callable[[], dict[str, Any] | None],
    own_epoch: int,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    settled: Callable[[], bool] | None = None,
    peer: Callable[[], int | None] | None = None,
) -> dict[str, Any]:
    """Decide whether a host that is starting takes its address.

    It asks over HaLow, and reads the LoRa heartbeats, every GATE_EVERY_S for
    up to GATE_WAIT_S when another host can exist, once otherwise. A node that
    has just taken over passes ``settled``, whether its mesh radios have
    joined: FRESH_WAIT_S of asking since they did is enough for it (BB-65), the
    last ADDRESS_ASKS_S of it by networkd.

    ``peer`` gives the takeover number another host says over the mesh now
    (ftx_peer.py, BB-68). The higher number wins, whichever started first: this
    node steps down for a higher one, and waits for a lower one to step down.
    """
    start = clock()
    joined: float | None = None
    answering: float | None = None
    while True:
        other = peer() if peer else None
        if other is not None and other > own_epoch:
            return {
                "action": "step_down",
                "why": f"another host has takeover number {other}, "
                f"this one has {own_epoch}",
                "epoch": other,
            }
        if answered():
            answering = clock() if answering is None else answering
            older = other is not None and other < own_epoch
            limit = YIELD_WAIT_S if older else PEER_WAIT_S if peer else 0.0
            if other != own_epoch and clock() - answering < limit:
                sleep(GATE_EVERY_S)
                continue
            if older:
                return {
                    "action": "failed",
                    "why": f"an older host, takeover number {other}, did not "
                    f"step down for this one, {own_epoch}",
                }
            why = "another host answers for the host address over HaLow"
            if peer and other is None:
                why += "; its takeover number is not known, so it may be the older"
            return {"action": "step_down", "why": why, "epoch": other}
        answering = None
        heard = heartbeat()
        action, why = decide_host(clock(), heard, own_epoch)
        if action == "step_down" and heard is not None:
            return {"action": action, "why": why, "epoch": heard["epoch"]}
        now = clock()
        waited = now - start
        if settled is None or not settled():
            joined = None
        elif joined is None:
            joined = now
        asked = joined is not None and now - joined >= FRESH_WAIT_S - ADDRESS_ASKS_S
        if not wait or asked or waited >= GATE_WAIT_S:
            return {
                "action": "serve",
                "why": f"no other host answered in {int(waited)} s"
                if wait
                else "no standby was ever approved",
                "epoch": None,
            }
        sleep(min(GATE_EVERY_S, GATE_WAIT_S - waited))


def has_carrier(interface: str, sysfs: Path = Path("/sys/class/net")) -> bool:
    """Whether interface exists and has carrier.

    systemd-networkd adds a static address with Duplicate Address Detection
    only once the link has carrier: on br0 with no carrier, the gate's
    address never came up (host-gate-networkd.sh, 2026-12-19). Reading the
    carrier of a link that is down fails, which counts as none.
    """
    try:
        return (sysfs / interface / "carrier").read_text().strip() == "1"
    except OSError:
        return False


def in_mesh(interface: str, sysfs: Path = Path("/sys/class/net")) -> bool:
    """Whether interface has carrier and is a member of bat0.

    A mesh point has carrier once it has joined, even alone (ftx_mesh.STUCK_S),
    but ftx_mesh.py adds it to bat0 on a timer, up to about 10 s later. Before
    that, nothing the bridge sends goes out on it.
    """
    member = (sysfs / interface / "master").resolve().name == MESH
    return member and has_carrier(interface, sysfs)


def mesh_joined(node: dict[str, Any], joined: Callable[[str], bool] = in_mesh) -> bool:
    """Whether every mesh radio of this node carries the mesh's traffic.

    A node with no mesh radio has nothing to tell by, so the answer is no.
    """
    links = node.get("mesh_links") or []
    return bool(links) and all(joined(str(x["interface"])) for x in links)


def join_mesh(
    node: dict[str, Any],
    joined: Callable[[str], bool] = in_mesh,
    run: Callable[..., Any] = subprocess.run,
) -> bool:
    """Whether the mesh radios are in; if not, ask for them to be added now.

    ftx_mesh.py adds a radio on a 10 s timer. The gate counts from then, so
    waiting for the timer made every takeover that much longer (BB-94).
    """
    if mesh_joined(node, joined):
        return True
    try:
        run(
            ["/usr/bin/systemctl", "start", "--no-block", "ftx-mesh.service"],
            capture_output=True,
            check=False,
            timeout=PROBE_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as e:
        print(f"the mesh timer adds the radio instead: {e}", file=sys.stderr)
    return False


def takeover_open(marker: Path, own_epoch: int, boot: str | None) -> bool:
    """Whether this node took over and has not run as the host yet.

    ftx_replica writes marker when the role changes, notes the boot that
    installed it, and removes it once the new host runs (check_role).
    """
    target = read_json(marker) or {}
    installed = target.get("installed_boot")
    return (
        target.get("role") == "authority"
        and target.get("epoch") == own_epoch
        and bool(installed)
        and boot is not None
        and installed != boot
    )


def just_took_over(
    marker: Path, own_epoch: int, boot: str | None, state: Path = STATE
) -> bool:
    """Whether this is the first boot of a takeover by this node.

    That boot is noted in state, so one that was cut short, or whose gate
    failed, does not leave every later boot with the short wait.
    """
    if not takeover_open(marker, own_epoch, boot):
        return False
    note = state / TAKEOVER_BOOT
    seen = read_json(note) or {}
    if seen.get("epoch") == own_epoch:
        return seen.get("boot") == boot
    note.write_text(json.dumps({"epoch": own_epoch, "boot": boot}) + "\n")
    return True


def bridge_has(address: str) -> bool:
    """Whether br0 holds address now (iproute2 ip(8), -j: JSON output)."""
    try:
        raw = subprocess.check_output(  # noqa: S603 - fixed argv
            ["/usr/sbin/ip", "-j", "address", "show", "dev", BRIDGE]
        )
        return any(
            item.get("local") == address
            for link in json.loads(raw)
            for item in link.get("addr_info", [])
        )
    except (OSError, subprocess.CalledProcessError, ValueError, AttributeError):
        return False


def wait_until(
    ready: Callable[[], bool],
    seconds: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Poll ready every half second for up to seconds."""
    deadline = clock() + seconds
    while not ready():
        if clock() >= deadline:
            return False
        sleep(0.5)
    return True


def run_gate(
    node: dict[str, Any],
    deployment: dict[str, Any],
    own_epoch: int,
    standby: int,
    *,
    answered: Callable[[str], bool],
    has_address: Callable[[str], bool],
    link_up: Callable[[], bool],
    reload: Callable[[], None],
    registry: Path = REGISTRY,
    heartbeat_file: Path = HEARTBEAT_FILE,
    gate_file: Path = GATE_STATE,
    dropin: Path = HOST_ADDRESS_DROPIN,
    settled: Callable[[], bool] | None = None,
    peer: Callable[[], int | None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run the gate on one node: decide, then add the address or leave it out."""
    import ipaddress

    if node.get("role") != "authority":
        dropin.unlink(missing_ok=True)
        return {"action": "none", "why": "not the host"}
    address = deployment["lan"]["authority_address"]
    prefixlen = ipaddress.IPv4Network(deployment["lan"]["prefix"]).prefixlen
    if not wait_until(link_up, LINK_WAIT_S, clock, sleep):
        return {
            "action": "failed",
            "why": f"no {BRIDGE} with carrier after {int(LINK_WAIT_S)} s",
        }

    def decide() -> dict[str, Any]:
        return gate(
            needs_wait(own_epoch, read_json(registry), standby),
            lambda: answered(address),
            lambda: read_json(heartbeat_file),
            own_epoch,
            clock,
            sleep,
            settled,
            peer,
        )

    got = decide()
    if got["action"] != "serve":
        dropin.unlink(missing_ok=True)
        if got["action"] == "step_down":
            gate_file.write_text(json.dumps(got) + "\n")
        return got
    gate_file.unlink(missing_ok=True)
    dropin.parent.mkdir(parents=True, exist_ok=True)
    dropin.write_text(host_address_dropin(address, prefixlen))
    for attempt in range(ADDRESS_TRIES):
        if attempt:
            dropin.write_text(host_address_dropin(address, prefixlen))
        reload()
        if wait_until(lambda: has_address(address), ADDRESS_WAIT_S, clock, sleep):
            return got
        # Duplicate Address Detection refused it, or networkd was slow or
        # failed. Another host that took the address in the seconds since the
        # last question answers now: then this host steps down, as if it had
        # answered before (the address race left open on 2026-12-19).
        if answered(address):
            # If its takeover number is lower, this one waits for it (BB-68).
            dropin.unlink(missing_ok=True)
            took = decide()
            if took["action"] == "serve":
                continue
            if took["action"] == "step_down":
                gate_file.write_text(json.dumps(took) + "\n")
            return took
    # Nobody answers and the address is not up: ask a person, who reads why
    # with journalctl -u systemd-networkd. Neither host serves meanwhile.
    dropin.unlink(missing_ok=True)
    return {
        "action": "failed",
        "why": f"{address} did not come up on {BRIDGE} after {ADDRESS_TRIES} tries",
    }


def gate_passed(
    query: Callable[..., Any] = subprocess.run,
) -> bool:
    """Whether the start-up check gave this host its address in this boot.

    systemctl(1), is-active: "Returns an exit code 0 if at least one is active".
    Not while it still asks, and not after it failed: that one is for the
    standby to take over from (B-37).
    """
    try:
        done = query(
            ["/usr/bin/systemctl", "is-active", "--quiet", GATE_UNIT],
            check=False,
            timeout=PROBE_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(done.returncode == 0)


def keep_address(
    address: str,
    take: Callable[[], dict[str, Any]],
    *,
    has_address: Callable[[str], bool] = bridge_has,
    passed: Callable[[], bool] = gate_passed,
    lost_file: Path = ADDRESS_LOST,
    gate_file: Path = GATE_STATE,
) -> dict[str, Any] | None:
    """Give a running host its address back; return what was done, None if nothing.

    networkd drops an address for good when another node claims it twice
    (DuplicateAddressDetection=ipv4, RFC 5227 section 2.4). An old host that comes
    back does that before it hears the newer number and steps down, and then
    neither had the address: seen on the bench on 2026-12-26 (BB-104).

    Once a try has failed, lost_file stays until the address is back, through every
    later try: the standby takes over only after SILENCE_S without a break.
    """
    if not passed():
        return None
    if has_address(address):
        lost_file.unlink(missing_ok=True)
        return None
    try:
        got = take()
    except (OSError, subprocess.SubprocessError) as e:
        # networkd does not answer, say. The check goes on: this host may still
        # have to step down.
        got = {"action": "failed", "why": f"{type(e).__name__}: {e}"}
    if got["action"] == "step_down" and got.get("epoch") is None:
        # Something answers and says no number. At start-up that may be the host.
        # Here this one was the host, so it asks again and does not step down.
        gate_file.unlink(missing_ok=True)
        got = {**got, "action": "failed"}
    if got["action"] == "failed":
        lost_file.write_text("")
    elif got["action"] == "serve":
        lost_file.unlink(missing_ok=True)
    return got


#: What the last takeover found about the blocklist, for the status page.
TAKEOVER = "takeover.json"
#: Why the last takeover attempt failed; the next check tries again.
TAKEOVER_FAILED = "takeover-failed.txt"
#: The host whose silence made this standby begin a takeover. What it heard on LoRa
#: is lost with the power, and a standby that never heard the host waits (BB-67).
TAKEOVER_BEGUN = "takeover-begun.json"


def heard_peer() -> int | None:
    """Return the takeover number another host says over the mesh now (BB-68)."""
    number: int | None = _load("ftx_peer").heard_epoch(time.monotonic())
    return number


def write_takeover(state: Path, number: int, blocks: str) -> None:
    """Record whether the copy taken over had the old host's latest blocks."""
    out = state / TAKEOVER
    tmp = out.with_suffix(".new")
    tmp.write_text(json.dumps({"epoch": number, "blocked_list": blocks}) + "\n")
    os.replace(tmp, out)
    out.chmod(0o644)


def try_promote(rp: Any, number: int, state: Path) -> int:  # noqa: ANN401
    """Take over; leave a note for the status page while that keeps failing."""
    note = state / TAKEOVER_FAILED
    try:
        new = rp.promote(expected_epoch=number)
    except (Exception, SystemExit) as e:
        note.write_text(f"{type(e).__name__}: {e}\n", "utf-8")
        note.chmod(0o644)
        raise
    note.unlink(missing_ok=True)
    return new


def last_heard(
    heartbeat: dict[str, Any] | None, begun: Path, *, answers: bool
) -> dict[str, Any] | None:
    """Return the newest host heartbeat; after a power cut in a takeover, that host.

    The host counts as heard when this start began. So it gets the full silence
    again on both paths, and one sign of it ends the takeover that was begun.
    """
    if answers or heartbeat is not None:
        begun.unlink(missing_ok=True)
        return heartbeat
    record = read_json(begun)
    return record and {**record, "state": "up", "heard_monotonic": 0.0}


def read_json(path: Path) -> dict[str, Any] | None:
    """Read a small JSON file; missing or broken is None."""
    try:
        value = json.loads(path.read_text("utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def step(
    now: float,
    node: dict[str, Any],
    deployment: dict[str, Any],
    probe: Callable[[str], bool],
    rp: Any,  # noqa: ANN401 - ftx_replica, loaded by path
    promote: Callable[[int], int],
    step_down: Callable[[dict[str, Any]], None],
    state: Path = STATE,
    heartbeat_file: Path = HEARTBEAT_FILE,
    *,
    outage_file: Path,
    gate_file: Path = GATE_STATE,
    listening: Callable[[], float | None] = lambda: None,
    peer: Callable[[], int | None] = lambda: None,
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """Run one check and act on it; return what was decided.

    ``listening`` says since when the standby's LoRa gateway has run
    (gateway_listening_since); by default never, so silence alone moves
    nothing. ``peer`` gives the takeover number another host says over the mesh
    now, None when there is none (ftx_peer.py, BB-68).
    ``clock`` is read again after the host was asked, so that the silence is
    judged by the time then; without it, by ``now``, when the question began.
    """
    own = rp.epoch(state)
    record = read_json(outage_file) or {}
    if node.get("role") == "authority":
        found = read_json(gate_file)
        if found and found.get("action") == "step_down":
            # BB-37: this host found another one at start and never served.
            # Over HaLow alone it does not learn the newer number: keep its own.
            number = found.get("epoch")
            step_down({"epoch": number if type(number) is int else own})
            return {"role": "host", "action": "step_down", "why": found.get("why")}
        other = peer()
        if other is not None and other > own:
            # It is starting and waits for this one to make way (BB-68).
            why = f"another host has takeover number {other}, this one has {own}"
            step_down({"epoch": other})
            return {"role": "host", "action": "step_down", "why": why}
        heartbeat = read_json(heartbeat_file)
        action, why = decide_host(now, heartbeat, own)
        if action == "step_down":
            step_down(heartbeat or {})
        return {"role": "host", "action": action, "why": why}
    if node.get("index") != _load("ftx_render").STANDBY_INDEX:
        return {"role": "access", "action": "none", "why": "not the standby"}
    authority = deployment["lan"]["authority_address"]
    replica = state / "replica"
    # A paused gateway cannot distinguish host silence from its own outage.
    interrupted = (replica / rp.INTERRUPTED).exists()
    answers = not interrupted and probe(authority)
    if interrupted or answers:
        record["halow_down_since"] = None
    elif record.get("halow_down_since") is None:
        record["halow_down_since"] = now
    outage_file.write_text(json.dumps(record) + "\n")
    if interrupted:
        return {
            "role": "standby",
            "action": "wait",
            "why": "verify the interrupted standby transfer before takeover",
        }
    # A heartbeat can arrive while the IP probe waits for a timeout.
    judged = clock() if clock else now
    begun = state / TAKEOVER_BEGUN
    heartbeat = last_heard(read_json(heartbeat_file), begun, answers=answers)
    # The first transfer can be interrupted after committing its manifest.
    # Promotion finishes the verified rename under the replica lock.
    have_copy = (replica / rp.SNAPSHOT).exists() or (
        (replica / rp.PENDING).is_file() and (replica / rp.MANIFEST).is_file()
    )
    action, why = decide_standby(
        judged,
        record.get("halow_down_since"),
        heartbeat,
        have_copy,
        own,
        listening_since=listening(),
    )
    if action == "promote":
        if (
            heartbeat is None
            or rp.snapshot_epoch(state / "replica") != heartbeat["epoch"]
        ):
            action, why = (
                "wait",
                "check the active host and fetch a matching standby copy",
            )
        else:
            # A copy made before the host's latest block lets that person
            # back in. The heartbeat names the host's blocklist by digest
            # (Program Owner, 2026-12-18): take over regardless, since the
            # host is gone, but say so on the status page.
            copy = rp.snapshot_blocked(state / "replica")
            heard = heartbeat.get("blocked")
            blocks = (
                "unknown"
                if heard is None or copy is None
                else "current"
                if heard == copy
                else "older"
            )
            host = {"epoch": heartbeat["epoch"], "blocked": heard}
            rp.publish_record(begun, json.dumps(host) + "\n")
            new = promote(heartbeat["epoch"])
            begun.unlink(missing_ok=True)
            write_takeover(state, new, blocks)
            why += f"; takeover number {new}; blocked list {blocks}"
    return {"role": "standby", "action": action, "why": why}


def main(argv: list[str] | None = None) -> int:
    """Command line: check (the timer), or handover (on the host)."""
    import yaml

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "action", choices=["check", "handover", "gate"], nargs="?", default="check"
    )
    a = p.parse_args(argv)
    rp = _load("ftx_replica")
    node = yaml.safe_load((CONF / "node.yml").read_text())
    deployment = yaml.safe_load((CONF / "deployment.yml").read_text())
    own = rp.epoch(STATE)

    def take_address(settled: Callable[[], bool] | None) -> dict[str, Any]:
        return run_gate(
            node,
            deployment,
            own,
            _load("ftx_render").STANDBY_INDEX,
            answered=lambda address: arp_answered(BRIDGE, address),
            has_address=bridge_has,
            link_up=lambda: has_carrier(BRIDGE),
            reload=lambda: rp._run(["/usr/bin/networkctl", "reload"]),
            settled=settled,
            peer=heard_peer,
        )

    if a.action == "gate":
        if rp.cut_role_change(CONF) is not None:
            # It goes back to being the standby: the next check does that (BB-70).
            why = "a power cut stopped this node while it changed roles"
            print(json.dumps({"ev": "host gate", "action": "failed", "why": why}))
            return 1
        # Before the role-change check below: the boot that finishes a
        # takeover needs the address for check-role (ftx_replica) to pass.
        fresh = just_took_over(CONF / rp.ROLE_PENDING, own, rp._boot_id())
        got = take_address((lambda: join_mesh(node)) if fresh else None)
        print(json.dumps({"ev": "host gate", **got}))
        # systemd.unit(5): Requires= and After= keep the TAK server, DHCP and
        # the web server stopped when this fails (units/ftx-host-gate.conf).
        return 0 if got["action"] in ("serve", "none") else 1
    # The old host came back while this node restarted to take over, and the
    # gate found it. This node never served, so it goes back to being the
    # standby instead of waiting for a person with no part in either (BB-66).
    beaten = (
        a.action == "check"
        and (read_json(GATE_STATE) or {}).get("action") == "step_down"
        and takeover_open(CONF / rp.ROLE_PENDING, own, rp._boot_id())
    )
    # After a power cut in a role change, it goes back to being the standby before
    # anything else is asked: until then it serves nobody and is nobody's standby
    # (BB-70).
    unfinished = rp.cut_role_change(CONF) if a.action == "check" else None
    # Before the role-change check: a host that has just taken over can lose its
    # address while that change is still open. Not while it steps down.
    pending = CONF / rp.ROLE_PENDING
    if (
        a.action == "check"
        and node.get("role") == "authority"
        and not beaten
        and (not pending.exists() or takeover_open(pending, own, rp._boot_id()))
    ):
        kept = keep_address(
            deployment["lan"]["authority_address"],
            lambda: take_address(lambda: join_mesh(node)),
        )
        if kept is not None:
            print(json.dumps({"ev": "host address lost", **kept}))
    if (
        not beaten
        and unfinished is None
        and (CONF / rp.ROLE_PENDING).exists()
        and not rp.release_failed_restore(STATE / "replica", CONF)
    ):
        why = "role change unresolved; reconcile before takeover"
        if a.action == "handover":
            _load("ftx_handover").report("failed", why)
        raise SystemExit(why)
    if a.action == "handover":
        ho, su = _load("ftx_handover"), _load("ftx_setup")
        if node.get("role") != "authority":
            raise SystemExit("this node is not the TAK host")
        try:
            ho.hand_over(
                ho.this_host(
                    node,
                    STATE / "replica" / rp.MANIFEST,
                    STATE / "setup" / su.COPY_DUE,
                    pending,
                    asked=lambda: su.request_waiting(STATE / "setup" / "staging"),
                )
            )
        except ho.HandoverError as e:
            raise SystemExit(f"not handed over: {e}.") from e
        return 0

    def step_down(heartbeat: dict[str, Any]) -> None:
        # Keep what this host recorded while cut off, then become the standby.
        split = STATE / f"split-{int(time.time())}"
        number = heartbeat["epoch"]
        if beaten:
            if number == own:
                # Nobody heard this node's number. Keep the old host's, or its
                # heartbeats would be refused as older than our own.
                copied = rp.snapshot_epoch(STATE / "replica")
                number = own - 1 if copied is None else copied
            rp.reopen_role(CONF, rp.step_down_hold(number))
        elif unfinished is None:
            rp.begin_role(CONF, rp.step_down_hold(number))
        else:
            # One try in each start: if this one fails, a person has to look, and a
            # second check meanwhile must leave it alone.
            rp.reopen_role(CONF, rp.step_down_hold(number))
        services = [
            "nginx",
            "ftx-setup",
            "ftx-operations",
            "ftx-heal.timer",
            "ftx-replica-export.timer",
            "opentakserver",
            "cot_parser",
            "eud_handler_ssl",
        ]
        if node.get("lora_device"):
            services.append("ftx-lora-gw")
        rp._run(["systemctl", "stop", *services])
        if node.get("role") == "authority":  # else the first try kept it already
            rp.export(out=split)
        render = _load("ftx_render")
        rp.stage_role(
            CONF,
            STATE,
            standby_node(node, deployment, render.STANDBY_INDEX),
            number,
        )
        rp._run(["/opt/fml-ftx/repo/os/ftx-2027-iec/install.sh", "--configure"])

    if unfinished is not None:
        step_down({"epoch": unfinished})
        why = "a power cut stopped its role change"
        print(json.dumps({"ev": "standby again", "why": why}))
        return 0

    def run(
        now: float, probe: Callable[[str], bool] = tak_port_answers
    ) -> dict[str, Any]:
        return step(
            now,
            node,
            deployment,
            probe,
            rp,
            lambda number: try_promote(rp, number, STATE),
            step_down,
            outage_file=FAILOVER_STATE,
            listening=gateway_listening_since,
            peer=heard_peer,
            clock=time.monotonic,
        )

    def finish(seconds: float) -> dict[str, Any]:
        start = time.monotonic()
        return run(
            start,
            lambda address: ask_until(
                start + seconds, lambda wait: tak_port_answers(address, wait=wait)
            ),
        )

    def left() -> float | None:
        return time_left(
            time.monotonic(),
            (read_json(FAILOVER_STATE) or {}).get("halow_down_since"),
            read_json(HEARTBEAT_FILE),
            gateway_listening_since(),
        )

    got = check_when_due(
        lambda: keep_asking(
            run,
            lambda: web_port_answers(deployment["lan"]["authority_address"]),
            clock=time.monotonic,
        ),
        left,
        finish,
    )
    print(json.dumps({"ev": "failover check", **got}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
