"""Lab twin for FTX backlog B-20: map pins on port 257 through the gateway.

Two simulated meshtasticd 2.7.26 radios (the pinned image) linked by UDP.
Radio 2 plays a phone app; radio 1 is the gateway's radio, read through the
gateway's own code (test/bench/fml-lora-gw.py). SIMULATED: no phone app, no RF
and no TAK server; the server side is the gateway's translator.

Usage: start two meshtasticd containers with UDP_BROADCAST on, as
test/bench/geochat-survival.sh does, on ports P1 and P2 (default 14421 and
14422), then run this with the radio libraries installed
(tools/requirements-lora.txt). PLUGIN_HARNESS may name a directory holding the
ATAK plugin's FountainCodec compiled with a harness (see
test/unit/test_atak_forwarder.py), so the large transfer is built by the
plugin's own code; OUT names the record to write.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import os
import secrets
import subprocess
import sys
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "test" / "bench"), str(ROOT)]
HARNESS = os.environ.get("PLUGIN_HARNESS", "")
P1, P2 = int(os.environ.get("P1", "14421")), int(os.environ.get("P2", "14422"))

PIN = (
    b'<event version="2.0" uid="twin-pin-%d" type="b-m-p-s-m" how="h-g-i-g-o" '
    b'time="2026-12-14T19:00:00Z" start="2026-12-14T19:00:00Z" '
    b'stale="2027-12-14T19:00:00Z"><point lat="38.8339" lon="-104.8214" '
    b'hae="1839" ce="9" le="9"/><detail><contact callsign="Rally"/>%s</detail>'
    b"</event>"
)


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


def wait(pred: Callable[[], bool], secs: float = 40) -> bool:
    """Poll pred until it holds or secs pass."""
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.5)
    return False


def on_port(packets: list[dict], port: str = "ATAK_FORWARDER") -> list[dict]:
    """Return the packets received on one port."""
    return [p for p in packets if (p.get("decoded") or {}).get("portnum") == port]


def plugin_blocks(data: bytes, af: Any) -> tuple[int, list[bytes]]:  # noqa: ANN401
    """Fountain-code data, by the plugin's codec if given; first id that decodes."""
    k = -(-len(data) // af.PLUGIN_BLOCK)
    count = -(-int(k * (1 + af.overhead(k)) * 10) // 10)
    for tid in range(1, 200):
        if HARNESS:
            cmd = ["/usr/bin/java", "-cp", HARNESS, "Harness", "encode"]
            cmd += [str(af.PLUGIN_BLOCK), str(tid), data.hex(), str(count)]
            out = subprocess.run(  # noqa: S603 - a fixed program, lab only
                cmd, capture_output=True, text=True, check=True
            ).stdout.split()
            blocks = [bytes.fromhex(x) for x in out]
        else:
            blocks = af.encode(data, tid, af.PLUGIN_BLOCK)
        if af._decodes(blocks):
            return tid, blocks
    raise SystemExit("no transfer id decoded")


def main() -> int:
    """Run the checks; write the record; exit 0 when all pass."""
    gw = load_gateway()
    import atak_forwarder as af
    import meshtastic.tcp_interface as tcp
    from pubsub import pub

    logging.disable(logging.CRITICAL)
    results: dict[str, bool] = {}

    def check(name: str, ok: object) -> None:
        results[name] = bool(ok)
        print(("PASS " if ok else "FAIL ") + name)

    gw_rx: list[dict] = []
    phone_rx: list[dict] = []
    radios: dict[str, Any] = {}

    def on_recv(packet: dict | None = None, interface: object = None) -> None:
        target = gw_rx if interface is radios.get("gw") else phone_rx
        target.append(packet or {})

    pub.subscribe(on_recv, "meshtastic.receive")
    radios["gw"] = gwr = tcp.TCPInterface("127.0.0.1", portNumber=P1)
    phone = tcp.TCPInterface("127.0.0.1", portNumber=P2)
    me_gw = gwr.getMyNodeInfo()["user"]["id"]
    me_phone = phone.getMyNodeInfo()["user"]["id"]

    # Single step first: does the segment carry anything at all.
    phone.sendText("b20-hello")

    def hello() -> bool:
        texts = on_port(gw_rx, "TEXT_MESSAGE_APP")
        return any(p["decoded"].get("text") == "b20-hello" for p in texts)

    check("single step: text crosses", wait(hello))

    args = {"uid": "gw", "room": ["All Chat Rooms"], "lora_format": "tak"}
    g = gw.Gateway(type("A", (), {**args, "pli_interval": 60.0})())
    g.iface, g.ch, g.me = gwr, 0, me_gw

    def through_gateway() -> list:
        out = []
        for p in list(gw_rx):
            f = gw.forwarder_in(p, 0, me_gw)
            m = g.forwarder_in(f) if f else None
            if m:
                out.append(m)
        gw_rx.clear()
        return out

    small = PIN % (1, b"")
    z = zlib.compress(small)
    gw_rx.clear()
    phone.sendData(z, destinationId="^all", portNum=af.PORT, channelIndex=0)
    time.sleep(3)
    phone.sendData(b"\x00" + z, destinationId="^all", portNum=af.PORT, channelIndex=0)
    wait(lambda: len(on_port(gw_rx)) >= 2)
    got = through_gateway()
    check(
        "small pin in both apps' single-packet forms reaches the gateway",
        len(got) == 2 and all(m.cot == small for m in got),
    )
    tak = g.tr.from_lora(got[0], time.time()) if got else []
    check(
        "the gateway makes it CoT for the server", tak and isinstance(tak[0], gw.TakOut)
    )

    words = b"abcdefghijklmnopqrstuvwxyz "
    note = bytes(words[b % len(words)] for b in secrets.token_bytes(700))
    big = PIN % (2, b"<remarks>" + note + b"</remarks>")
    tid, blocks = plugin_blocks(bytes([af.TYPE_COT]) + zlib.compress(big), af)
    phone_rx.clear()
    for b in blocks:
        phone.sendData(b, destinationId="^all", portNum=af.PORT, channelIndex=0)
        time.sleep(2)
    wait(lambda: len(on_port(gw_rx)) >= len(blocks), 60)
    got = through_gateway()
    check(
        "a fountain transfer reassembles at the gateway",
        len(got) == 1 and got[0].cot == big,
    )

    def acks() -> list[dict]:
        return [p for p in on_port(phone_rx) if p.get("toId") == me_phone]

    ok = wait(lambda: bool(acks()))
    a = acks()[0]["decoded"]["payload"] if ok else b""
    check(
        "its COMPLETE ack reaches the phone radio, addressed to it",
        len(a) == af.ACK_SIZE
        and a[6] == af.ACK_COMPLETE
        and a[3:6] == tid.to_bytes(3, "big"),
    )

    phone_rx.clear()
    outs = g.tr.from_tak(PIN % (3, b""), time.time())
    check("a server pin becomes a LoRa send", outs and outs[0].kind == "cot")
    g.lora_send(outs[0])

    async def drain() -> None:
        task = asyncio.create_task(g.forwarder_send())
        while not g.forwarder_out.empty():
            await asyncio.sleep(0.2)
        await asyncio.sleep(gw.FORWARDER_GAP_S + 0.5)
        task.cancel()

    asyncio.run(drain())
    wait(lambda: len(on_port(phone_rx)) >= 2)
    pays = [p["decoded"]["payload"] for p in on_port(phone_rx)]
    ios = [x for x in pays if x[:1] == b"\x00"]
    plugin = [x for x in pays if x[:1] == b"\x78"]

    def same(b: bytes) -> bool:
        # The gateway re-serialises a pin after taking server-only details out,
        # so compare what it says, not its exact bytes.
        return all(x in b for x in (b'uid="twin-pin-3"', b'lat="38.8339"'))

    check(
        "the phone radio hears the iOS form",
        ios and same(zlib.decompress(ios[0][1:])),
    )
    check(
        "the phone radio hears the plugin form",
        plugin and same(zlib.decompress(plugin[0])),
    )
    gwr.close()
    phone.close()
    source = "the ATAK plugin's FountainCodec" if HARNESS else "atak_forwarder.encode"
    record = {
        "tier": "SIMULATED",
        "radios": "two meshtasticd 2.7.26 (pinned image), simulated, linked by UDP",
        "fountain_blocks_from": source,
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "results": results,
    }
    out = Path(os.environ.get("OUT", "pins-twin.json"))
    out.write_text(json.dumps(record, indent=1) + "\n")
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
