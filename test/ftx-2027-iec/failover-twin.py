"""Lab twin: the TAK host's takeover decided over simulated LoRa (backlog B-26).

Two simulated meshtasticd 2.7.26 radios linked by UDP: radio 1 is the host's
gateway radio, radio 2 the standby's. Both get the nodes' channel as
ftx_radio.py sets it on a gateway radio, and the host's heartbeats go out
through the gateway's own code (test/bench/fml-lora-gw.py send_heartbeat) on
that channel with the keyed hash; each side accepts and records them as the
gateway does (accept_heartbeat, heard_heartbeat). A heartbeat made with
another key, and an old one sent again, must not be recorded.
os/ftx-2027-iec/ftx_failover.py then decides on those files with the HaLow
check played here and the clock moved forward, so the 3-minute wait takes
seconds. Promotion and step-down are recorded, not run: the restore and
reconfiguration were run separately on two installed lab nodes
(replica-takeover-lab-2026-12-15.json).

SIMULATED: no RF, no Pi, no real HaLow link.

Usage: two meshtasticd containers with UDP_BROADCAST on (as
test/bench/geochat-survival.sh starts them) on ports P1 and P2 (default 4403
and 4404), then run this with the radio libraries installed
(tools/requirements-lora.txt). OUT names the record to write.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "test" / "bench"), str(ROOT)]
P1, P2 = int(os.environ.get("P1", "4403")), int(os.environ.get("P2", "4404"))
DEP = {"lan": {"prefix": "10.77.0.0/16", "authority_address": "10.77.0.1"}}


def load(name: str, path: Path) -> Any:  # noqa: ANN401 - a module loaded from a path
    """Load a script as a module."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def wait(pred: Callable[[], bool], secs: float = 40) -> bool:
    """Poll pred until it holds or secs pass."""
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.5)
    return False


def pair(tmp: Path, gw: Any, fr: Any) -> tuple[dict[str, Any], dict[str, Any], bytes]:  # noqa: ANN401
    """Join a host's and a standby's gateway by the two simulated radios.

    Return the sides (state folder, heartbeat file, gateway), the radios and the
    nodes' shared key.
    """
    import meshtastic.tcp_interface as tcp
    from pubsub import pub

    # A fixed lab secret: both nodes share it, as the host's join hands it over.
    nodes_key = bytes(range(32))
    (tmp / "nodes-key").write_text(base64.b64encode(nodes_key).decode() + "\n")
    sides: dict[str, Any] = {}
    for name in ("host", "standby"):
        state = tmp / name
        (state / "replica").mkdir(parents=True)
        # Built as the node builds it, so the twin has every part of its state
        # (BB-181: a gateway made without __init__ lacked the radio's queue).
        args = SimpleNamespace(
            uid=f"twin-gw-{name}",
            room=["All Chat Rooms"],
            lora_format="tak",
            pli_interval=60.0,
            heartbeat_file=str(state / "heartbeat.json"),
            epoch_file=str(state / "epoch"),
            handover_file=str(state / "handover"),
            nodes_channel=fr.NODES_CHANNEL,
            heartbeat_key_file=str(tmp / "nodes-key"),
            heartbeat_seq=str(state / "heartbeat-seq"),
            heartbeat_seen=str(state / "heartbeat-seen.json"),
        )
        sides[name] = SimpleNamespace(
            state=state, heard=state / "heartbeat.json", gw=gw.Gateway(args)
        )
    radios: dict[str, Any] = {}

    def on_recv(packet: dict | None = None, interface: object = None) -> None:
        side = "host" if interface is radios.get("host") else "standby"
        g = sides[side].gw
        got = g.accept_heartbeat(packet or {})
        if got is not None:
            g.heard_heartbeat(got)

    pub.subscribe(on_recv, "meshtastic.receive")
    # pubsub holds a listener weakly: without this it is gone when pair() returns.
    sides["standby"].listener = on_recv
    radios["host"] = tcp.TCPInterface("127.0.0.1", portNumber=P1)
    radios["standby"] = tcp.TCPInterface("127.0.0.1", portNumber=P2)
    from meshtastic.protobuf import channel_pb2

    for name in ("host", "standby"):
        node = radios[name].localNode
        # As ftx_radio.apply: the firmware wants an admin session key first.
        node.ensureSessionKey()
        time.sleep(2)
        slot = node.channels[fr.NODES_CHANNEL_INDEX]
        slot.role = channel_pb2.Channel.Role.SECONDARY
        slot.settings.name = fr.NODES_CHANNEL
        slot.settings.psk = fr.nodes_channel_psk(nodes_key)
        node.writeChannel(fr.NODES_CHANNEL_INDEX)
    time.sleep(5)
    for name in ("host", "standby"):
        g = sides[name].gw
        g.iface, g.ch = radios[name], 0
        g.me = radios[name].getMyNodeInfo()["user"]["id"]
        g.heartbeat_setup(
            [
                (c.index, c.role, c.settings.name)
                for c in radios[name].localNode.channels
            ]
        )
    return sides, radios, nodes_key


def main() -> int:
    """Run the twin and write its record."""
    gw = load("fml_lora_gw", ROOT / "test" / "bench" / "fml-lora-gw.py")
    fr = load("ftx_radio", ROOT / "os" / "ftx-2027-iec" / "ftx_radio.py")
    fo = load("ftx_failover", ROOT / "os" / "ftx-2027-iec" / "ftx_failover.py")
    rp = fo._load("ftx_replica")
    logging.disable(logging.CRITICAL)
    results: dict[str, bool] = {}

    def check(name: str, ok: object) -> None:
        results[name] = bool(ok)
        print(("PASS " if ok else "FAIL ") + name, flush=True)

    tmp = Path(tempfile.mkdtemp(prefix="failover-twin-"))
    sides, radios, nodes_key = pair(tmp, gw, fr)
    (sides["standby"].state / "replica" / rp.SNAPSHOT).write_bytes(b"copy")

    manifest = sides["standby"].state / "replica" / rp.MANIFEST
    original = json.dumps({"epoch": rp.epoch(sides["host"].state), "created": 0})
    manifest.write_text(original)
    check(
        "both radios carry the nodes' channel",
        all(sides[n].gw.nodes_ch == fr.NODES_CHANNEL_INDEX for n in sides),
    )
    # The standby's gateway listens from here on, as ftx_failover reads from
    # systemd on a node (gateway_listening_since).
    listening_since = time.monotonic()

    def send_raw(name: str, payload: bytes) -> None:
        radios[name].sendData(
            payload,
            destinationId="^all",
            portNum=gw.HEARTBEAT_PORT,
            channelIndex=fr.NODES_CHANNEL_INDEX,
            wantAck=False,
        )

    # The audit's case: a heartbeat made with any other key moves nothing.
    host_id = sides["host"].gw.me
    forged = gw.heartbeat_payload(
        9, "handover", gw.heartbeat_key(bytes(32)), host_id, int(time.time()) + 10**6
    )
    send_raw("host", forged)
    time.sleep(8)
    check(
        "a heartbeat with another key is not recorded",
        not sides["standby"].heard.exists(),
    )

    promoted: list[int] = []
    stepped: list[dict] = []

    def decide(name: str, node: dict, now: float, halow_ok: bool) -> dict:
        def promote(number: int) -> int:
            promoted.append(1)
            new = number + 1
            rp.write_epoch(new, sides[name].state)
            return new

        return fo.step(
            now,
            node,
            DEP,
            probe=lambda _a: halow_ok,
            rp=rp,
            promote=promote,
            step_down=stepped.append,
            state=sides[name].state,
            heartbeat_file=sides[name].heard,
            outage_file=sides[name].state / fo.FAILOVER_STATE.name,
            listening=lambda: listening_since,
        )

    host_node = {"role": "authority", "index": 1}
    standby_node = {"role": "access", "index": 2}

    # Single step first: one heartbeat crosses.
    sides["host"].gw.send_heartbeat("up")
    check(
        "single step: the host's heartbeat reaches the standby",
        wait(lambda: sides["standby"].heard.exists()),
    )
    # A genuine tag with a counter already used is a replay: not recorded.
    first = json.loads(sides["standby"].heard.read_text())["heard_monotonic"]
    seq = int(Path(sides["host"].gw.a.heartbeat_seq).read_text())
    replay = gw.heartbeat_payload(
        0, "handover", gw.heartbeat_key(nodes_key), host_id, seq
    )
    send_raw("host", replay)
    time.sleep(8)
    check(
        "a heartbeat with an old counter is not recorded",
        json.loads(sides["standby"].heard.read_text())["heard_monotonic"] == first,
    )
    t0 = time.monotonic()
    got = decide("standby", standby_node, t0, True)
    check("HaLow up: the standby waits", got["action"] == "wait")

    # HaLow down, host alive on LoRa: no takeover, however long.
    decide("standby", standby_node, t0, False)
    sides["host"].gw.send_heartbeat("up")
    time.sleep(3)
    got = decide("standby", standby_node, time.monotonic() + 30, False)
    check(
        "HaLow down, host still heard on LoRa: no takeover",
        got["action"] == "wait" and "alive on LoRa" in got["why"],
    )

    # The host goes silent on both: takeover once 3 minutes have passed.
    last = json.loads(sides["standby"].heard.read_text())["heard_monotonic"]
    got = decide("standby", standby_node, last + fo.SILENCE_S - 30, False)
    check("silent for less than 3 minutes: no takeover yet", got["action"] == "wait")
    got = decide("standby", standby_node, last + fo.SILENCE_S + 1, False)
    check(
        "silent on HaLow and LoRa for 3 minutes: the standby takes over",
        got["action"] == "promote" and promoted == [1],
    )
    check("its takeover number is 1", rp.epoch(sides["standby"].state) == 1)

    # The old host comes back and hears the new host's heartbeat.
    sides["standby"].gw.send_heartbeat("up")
    check(
        "the new host's heartbeat reaches the old host",
        wait(lambda: sides["host"].heard.exists()),
    )
    got = decide("host", host_node, time.monotonic(), True)
    check(
        "the old host steps down for the newer one",
        got["action"] == "step_down" and stepped and stepped[0]["epoch"] == 1,
    )
    got = decide("standby", {"role": "authority", "index": 1}, time.monotonic(), True)
    check("the new host keeps serving", got["action"] == "serve")

    # A planned handover is taken at once.
    for name in ("host", "standby"):
        sides[name].heard.unlink(missing_ok=True)
    promoted.clear()
    sides["host"].gw.send_heartbeat("handover")
    wait(lambda: sides["standby"].heard.exists())
    rp.write_epoch(0, sides["standby"].state)
    received = json.loads(sides["standby"].heard.read_text())["heard_monotonic"]
    got = decide("standby", standby_node, received - fo.SILENCE_S, True)
    check(
        "local clock before handover receipt: no promotion",
        got["action"] == "wait" and not promoted,
    )
    manifest.write_text(
        json.dumps({"epoch": rp.epoch(sides["host"].state) + 1, "created": 0})
    )
    got = decide("standby", standby_node, time.monotonic(), True)
    check(
        "handover from a different takeover number waits",
        got["action"] == "wait" and not promoted,
    )
    manifest.write_text(original)
    got = decide("standby", standby_node, time.monotonic(), True)
    check(
        "a handover heartbeat: the standby takes over at once",
        got["action"] == "promote" and promoted == [1],
    )

    for r in radios.values():
        r.close()
    record = {
        "tier": "SIMULATED",
        "radios": "two meshtasticd 2.7.26 (pinned image), simulated, linked by UDP",
        "heartbeat": "nodes' channel (index 1) with a keyed hash and counter",
        "clock": "moved forward for the 3-minute wait; heartbeats sent for real",
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "results": results,
    }
    Path(os.environ.get("OUT", "failover-twin.json")).write_text(
        json.dumps(record, indent=1) + "\n"
    )
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
