"""Lab twin: direct messages both ways while HaLow is down (FTX backlog B-14).

Node B has no TAK server. With HaLow down its gateway (multicast mode) is the
only way between its phones and the people behind node A, so a phone's direct
message has to reach the gateway, and a direct message for one phone should
reach that phone only. This exercises both through the gateway's own code
(test/bench/fml-lora-gw.py) and two simulated meshtasticd 2.7.26 radios linked
by UDP: radio 1 is node B's gateway radio; radio 2 plays node A's gateway.

After the direct exchange, send three marked text packets over the
same radios. Node B's gateway consumes the wizard list through a verified
local replica. Require delivery, refusal and renewed delivery in order.

The phone is played here: its SA is given to the gateway as a multicast
datagram, it listens on a direct TCP port as ATAK does on 4242, and it sends
its reply to the endpoint the gateway gave the remote contact. SIMULATED: no
phone app, no RF, no TAK server; whether ATAK itself uses the endpoint is
owner test O-17.

Usage: two meshtasticd containers with UDP_BROADCAST on (as
test/bench/geochat-survival.sh starts them) on ports P1 and P2 (default 4403
and 4404), then run this with the radio libraries installed
(tools/requirements-lora.txt). OUT names the record to write.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "test" / "bench"), str(ROOT / "os/ftx-2027-iec"), str(ROOT)]
P1, P2 = int(os.environ.get("P1", "4403")), int(os.environ.get("P2", "4404"))
# Meshtastic v2.7.26.54e0d8d, src/mesh/PhoneAPI.cpp lines 800-807:
# "Text messages can only be sent once every 2 seconds". Job 154200123556
# hit this guard on the second marker. Wait after receipt, before each send.
TEXT_INTERVAL_S = 2.0
HOST_UID, PHONE_UID = "ANDROID-twin-host", "ANDROID-twin-phone"
POINT = (38.0339, -98.0214, 439.0)


def load_gateway() -> Any:  # noqa: ANN401 - a module loaded from a path
    """Load the gateway script as a module."""
    spec = importlib.util.spec_from_file_location(
        "fml_lora_gw", ROOT / "test" / "bench" / "fml-lora-gw.py"
    )
    assert spec is not None and spec.loader is not None
    gw = importlib.util.module_from_spec(spec)
    sys.modules["fml_lora_gw"] = gw
    spec.loader.exec_module(gw)
    return gw


async def until(pred: Callable[[], bool], secs: float = 40) -> bool:
    """Poll pred until it holds or secs pass, letting the loop run."""
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        await asyncio.sleep(0.5)
    return False


def main() -> int:
    """Run the twin and write its record."""
    import meshtastic.tcp_interface as tcp
    from pubsub import pub

    gw = load_gateway()
    logging.disable(logging.CRITICAL)
    return asyncio.run(run(gw, tcp, pub))


async def radio_control(
    gw: ModuleType,
    gateway: Any,  # noqa: ANN401 - gateway loaded by path
    send: Callable[[str], object],
    sender: str,
    received: list[dict],
    delivered: list[bytes],
    check: Callable[[str, object], None],
) -> None:
    """B-18: a silent link cannot stand in for a refused sender."""
    import ftx_replica as replica
    import ftx_setup as setup

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        host, standby, copy = root / "host", root / "standby", root / "copy"
        host.mkdir()
        standby.mkdir()
        gateway.a.refused_radios = str(standby / setup.REFUSED_RADIOS)
        inbox: asyncio.Queue = asyncio.Queue()
        pump = asyncio.create_task(gateway.pump_lora(inbox))
        try:
            for index, action in enumerate(("baseline", "refuse", "allow")):
                blocked = action == "refuse"
                setup.write_refused(host, [sender] if blocked else [])
                # Logical export order, independent of the CI runner's clock.
                replica.export(
                    copy,
                    root / "ots",
                    host,
                    root / "state",
                    dump=lambda: b"synthetic",
                    now=lambda i=index: i,
                )
                result = replica.pull(
                    "unused",
                    "synthetic",
                    root / "replica",
                    lambda name: (copy / name).read_bytes(),
                    conf=standby,
                )
                if not result.startswith("pulled"):
                    raise RuntimeError("test replica was not accepted")
                marker = f"ftx-radio-{action}"
                received.clear()
                delivered.clear()
                await asyncio.sleep(TEXT_INTERVAL_S)
                send(marker)

                def find_packet(text: str = marker) -> dict | None:
                    return next(
                        (
                            p
                            for p in received
                            if p.get("fromId") == sender
                            and (p.get("decoded") or {}).get("text") == text
                        ),
                        None,
                    )

                if not await until(lambda find=find_packet: find() is not None):
                    check(f"{action} control reached the standby radio", False)
                    return
                packet = find_packet()
                message = gw.decode(packet, gateway.ch, gateway.me)
                if message is None or message.node != sender:
                    raise RuntimeError("radio control did not decode")
                refused = gateway.stats["refused"]
                inbox.put_nowait(message)
                await until(
                    lambda refused=refused: (
                        pump.done()
                        or gateway.stats["refused"] > refused
                        or bool(delivered)
                    )
                )
                if pump.done():
                    await pump
                dropped = gateway.stats["refused"] - refused
                ok = (
                    (
                        sender in gateway.tr.refused_nodes
                        and dropped == 1
                        and not delivered
                    )
                    if blocked
                    else (
                        dropped == 0
                        and len(delivered) == 1
                        and marker.encode() in delivered[0]
                    )
                )
                check(f"standby radio relay {action}", ok)
        finally:
            pump.cancel()
            with suppress(asyncio.CancelledError):
                await pump
            delivered.clear()
            gateway.a.refused_radios = None


async def run(gw: Any, tcp: Any, pub: Any) -> int:  # noqa: ANN401
    """Run the twin's steps on one event loop."""
    results: dict[str, bool] = {}

    def check(name: str, ok: object) -> None:
        results[name] = bool(ok)
        print(("PASS " if ok else "FAIL ") + name, flush=True)

    b_rx: list[dict] = []
    a_rx: list[dict] = []
    radios: dict[str, Any] = {}

    def on_recv(packet: dict | None = None, interface: object = None) -> None:
        (b_rx if interface is radios.get("b") else a_rx).append(packet or {})

    pub.subscribe(on_recv, "meshtastic.receive")
    radios["b"] = rb = tcp.TCPInterface("127.0.0.1", portNumber=P1)
    radios["a"] = ra = tcp.TCPInterface("127.0.0.1", portNumber=P2)
    me_b = rb.getMyNodeInfo()["user"]["id"]
    me_a = ra.getMyNodeInfo()["user"]["id"]

    # Single step first: does the segment carry anything at all.
    ra.sendText("dm-twin-hello")
    check(
        "single step: text crosses",
        await until(
            lambda: any(
                (p.get("decoded") or {}).get("text") == "dm-twin-hello" for p in b_rx
            )
        ),
    )

    # Node B's gateway: multicast mode, relaying (HaLow down).
    args = SimpleNamespace(
        uid="twin-gw-b",
        room=["All Chat Rooms"],
        lora_format="tak",
        pli_interval=60.0,
        dev="x",
        tak="multicast",
        multicast_if="127.0.0.1",
        standby_while_reachable=None,
    )
    g = gw.Gateway(args)
    g.iface, g.ch, g.me = rb, 0, me_b
    to_chat_group: list[bytes] = []
    g.multicast_send = to_chat_group.append
    direct = await asyncio.start_server(g.on_direct, "127.0.0.1", 0)
    gw_port = direct.sockets[0].getsockname()[1]
    g.tr.own_endpoint = f"127.0.0.1:{gw_port}:tcp"

    # Node A's side, sending as its gateway would.
    # Built as the node builds it (BB-181), not with hand-picked parts.
    a_args = SimpleNamespace(
        uid="twin-gw-a", room=["All Chat Rooms"], lora_format="tak", pli_interval=60.0
    )
    ga = gw.Gateway(a_args)
    ga.iface, ga.ch = ra, 0

    # The phone: a direct port of its own, and its SA naming it.
    phone_got: list[bytes] = []

    async def phone_direct(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        phone_got.append(await r.read(65536))
        w.close()

    phone = await asyncio.start_server(phone_direct, "127.0.0.1", 0)
    phone_port = phone.sockets[0].getsockname()[1]
    g.on_multicast(
        gw.build_pli("PHONE1", PHONE_UID, POINT, endpoint=f"127.0.0.1:{phone_port}:tcp")
    )
    b_rx.clear()

    async def through_gateway(want: Callable[[], bool]) -> bool:
        end = time.time() + 40
        while time.time() < end:
            for p in list(b_rx):
                b_rx.remove(p)
                m = gw.decode(p, 0, me_b)
                if m is not None:
                    for out in g.apply(g.tr.from_lora(m), "lora"):
                        await g.to_phones(out)
            if want():
                return True
            await asyncio.sleep(0.5)
        return False

    # 1. A position from the person behind node A.
    ga.lora_send(gw.LoraOut("pli", "^all", "HOST1", point=POINT, uid=HOST_UID))
    ok = await through_gateway(lambda: bool(to_chat_group))
    sa = to_chat_group[0] if to_chat_group else b""
    check("node A's person reaches node B's phones as a contact", ok)
    check(
        "the contact names node B's gateway as its direct endpoint",
        f'endpoint="127.0.0.1:{gw_port}:tcp"'.encode() in sa,
    )
    to_chat_group.clear()

    # 2. A direct message from node A to the one phone.
    ga.lora_send(
        gw.LoraOut(
            "chat", me_b, "HOST1", to="PHONE1", text="dm-twin for you", uid=HOST_UID
        )
    )
    ok = await through_gateway(lambda: bool(phone_got))
    check("node A's direct message reaches the phone's own direct port", ok)
    check(
        "it is a chat for the phone, with the text and sender intact",
        phone_got
        and b"dm-twin for you" in phone_got[0]
        and b'senderCallsign="HOST1"' in phone_got[0],
    )
    check("nothing went to the shared chat group", to_chat_group == [])

    # 3. The phone's reply, to the endpoint the gateway gave the contact.
    a_rx.clear()
    reply = gw.build_geochat("PHONE1", PHONE_UID, "HOST1", HOST_UID, "dm-twin reply")
    _, w = await asyncio.open_connection("127.0.0.1", gw_port)
    w.write(b"<?xml version='1.0' encoding='UTF-8'?>" + reply)
    await w.drain()
    w.close()

    def reply_on_air() -> list[Any]:
        got = []
        for p in a_rx:
            m = gw.decode(p, 0, me_a)
            if m is not None and m.kind == "chat" and m.text == "dm-twin reply":
                got.append((p, m))
        return got

    ok = await until(lambda: bool(reply_on_air()))
    check("the phone's reply crosses LoRa to node A", ok)
    if ok:
        p, m = reply_on_air()[0]
        check("it is addressed to node A's radio only", p.get("toId") == me_a)
        check("it names node A's person as recipient", m.to == "HOST1")
        check("it carries the phone's own identity", m.uid == PHONE_UID)

    # Keep the existing direct exchange independent of this new trial.
    await radio_control(gw, g, ra.sendText, me_a, b_rx, to_chat_group, check)
    direct.close()
    phone.close()
    ra.close()
    rb.close()
    record = {
        "tier": "SIMULATED",
        "radios": "two meshtasticd 2.7.26 (pinned image), simulated, linked by UDP",
        "phone": "played by the twin: SA, a direct TCP port, a GeoChat reply",
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stats": {
            k: g.stats[k] for k in ("direct_in", "direct_out", "direct_fallback")
        },
        "results": results,
    }
    out = Path(os.environ.get("OUT", "dm-twin.json"))
    out.write_text(json.dumps(record, indent=1) + "\n")
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
