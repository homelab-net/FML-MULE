"""Lab twin: an emergency crosses LoRa ahead of waiting positions (tak_alerts.py).

Two simulated meshtasticd radios, each with the gateway's own code. The first gateway is
given more positions than its radio can take. Then a phone raises an emergency and ends
it. Each must reach the other gateway within PASS_S, once, with its name and place,
while positions still wait. SIMULATED: no phone app, no RF, no TAK server.

Usage: as pins-twin.py: two meshtasticd containers with UDP_BROADCAST on, on ports P1
and P2, and the radio libraries (tools/requirements-lora.txt). OUT names the record.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import logging
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
P1, P2 = int(os.environ.get("P1", "4403")), int(os.environ.get("P2", "4404"))
#: The plan's pass mark for a raise and for a cancel.
PASS_S = 15.0
#: Positions given to the first gateway before each alert, more than a radio holds.
POSITIONS = 40
UID = "ANDROID-00000000000000aa-9-1-1"


def load_pins_twin() -> Any:  # noqa: ANN401 - a module loaded from a path
    """Load pins-twin.py, for its helpers."""
    spec = importlib.util.spec_from_file_location("pins_twin", HERE / "pins-twin.py")
    assert spec is not None and spec.loader is not None
    twin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(twin)
    return twin


def alert(cancel: bool) -> bytes:
    """Return an emergency, or its end, as TAK sends it."""
    typ, how = ("can", 'cancel="true"') if cancel else ("tbl", 'type="911 Alert"')
    at = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return (
        f'<event version="2.0" uid="{UID}" type="b-a-o-{typ}" how="m-g" time="{at}" '
        f'start="{at}" stale="{at}"><point lat="38.0339" lon="-98.0214" hae="439" '
        f'ce="9" le="9"/><detail><link uid="{UID[:-6]}" type="a-f-G-U-C" '
        'relation="p-p"/><contact callsign="BRAVO-Alert"/>'
        f"<emergency {how}>BRAVO</emergency></detail></event>"
    ).encode()


async def run(
    gw: Any,  # noqa: ANN401 - modules and objects loaded from a path
    here: Any,  # noqa: ANN401
    there: Any,  # noqa: ANN401
    heard: list[dict],
) -> dict[str, Any]:
    """Raise and end an emergency with positions waiting; return what was seen."""
    shown: list[tuple[float, bytes]] = []

    async def listen() -> None:
        while True:
            while heard:
                f = gw.forwarder_in(heard.pop(0), 0, there.me)
                m = there.forwarder_in(f) if f else None
                for out in there.tr.from_lora(m) if m else []:
                    if isinstance(out, gw.TakOut):
                        shown.append((time.monotonic(), out.xml))
            await asyncio.sleep(0.1)

    jobs = [
        asyncio.create_task(j)
        for j in (here.radio_send(), here.forwarder_send(), listen())
    ]
    seen: dict[str, Any] = {}
    try:
        for name, cancel in (("raise", False), ("cancel", True)):
            for n in range(POSITIONS):
                where = (38.0 + n / 1000, -98.0, 400.0)
                here.lora_send(
                    gw.LoraOut("pli", "^all", f"P{n}", point=where, uid=f"uid-{n}")
                )
            waiting, before = len(here.for_radio), len(shown)
            began = time.monotonic()
            here.take(alert(cancel), "twin")
            while len(shown) == before and time.monotonic() - began < 2 * PASS_S:
                await asyncio.sleep(0.1)
            took = shown[-1][0] - began if len(shown) > before else None
            seen[name] = {
                "positions waiting before": waiting,
                "positions waiting after": len(here.for_radio),
                "seconds": None if took is None else round(took, 1),
                "xml": shown[-1][1] if took is not None else b"",
            }
        # Past the last repeat of the cancel: it must not show again.
        await asyncio.sleep(gw.tak_alerts.AGAIN_S[-1] + 5)
        seen["shown"] = len(shown)
    finally:
        for j in jobs:
            j.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await j
    return seen


def main() -> int:
    """Run the checks; write the record; exit 0 when all pass."""
    twin = load_pins_twin()
    gw = twin.load_gateway()
    import meshtastic.tcp_interface as tcp
    from pubsub import pub

    logging.disable(logging.CRITICAL)
    heard: list[dict] = []
    radios: dict[str, Any] = {}

    def on_recv(packet: dict | None = None, interface: object = None) -> None:
        if interface is radios.get("there"):
            heard.append(packet or {})

    pub.subscribe(on_recv, "meshtastic.receive")
    sides = {}
    for name, port in (("here", P1), ("there", P2)):
        radios[name] = tcp.TCPInterface("127.0.0.1", portNumber=port)
        args = {"uid": f"gw-{name}", "room": ["All Chat Rooms"], "lora_format": "tak"}
        g = gw.Gateway(type("A", (), {**args, "pli_interval": 60.0})())
        g.iface, g.ch = radios[name], 0
        g.me = radios[name].getMyNodeInfo()["user"]["id"]
        sides[name] = g
    seen = asyncio.run(run(gw, sides["here"], sides["there"], heard))
    for radio in radios.values():
        # close() waits for ever on an old report of a full queue (seen 2026-12-29).
        radio.queueStatus = None
        radio.close()

    results: dict[str, bool] = {}
    for name in ("raise", "cancel"):
        got = seen[name]
        body = got.pop("xml")
        results[f"positions were waiting before the {name}"] = (
            got["positions waiting before"] > 0
        )
        took = got["seconds"]
        results[f"the {name} crosses within {PASS_S:.0f} s"] = (
            took is not None and took <= PASS_S
        )
        results[f"the {name} has the right name and place"] = (
            b"BRAVO-Alert" in body and b'lat="38.0339"' in body
        )
    results["each is shown once, repeats and all"] = seen["shown"] == 2
    for what, ok in results.items():
        print(("PASS " if ok else "FAIL ") + what)
    print(seen)
    record = {
        "tier": "SIMULATED",
        "radios": "two meshtasticd (pinned image), simulated, linked by UDP",
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seen": seen,
        "results": results,
    }
    out = Path(os.environ.get("OUT", "alert-twin.json"))
    out.write_text(json.dumps(record, indent=1) + "\n")
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
