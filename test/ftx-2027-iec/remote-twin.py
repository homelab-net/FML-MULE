"""Lab twin: people off the Wi-Fi get missed pins and direct messages (remote_users.py).

Two simulated meshtasticd radios. The first is the gateway's and runs its code. The
second plays each remote person's own radio. DEPARTURES people leave the Wi-Fi one
after another, each having missed PINS pins, while someone on TAK chats. Then direct
messages go both ways, with a phone that has a TAK app and with a bare radio, and none
may reach anyone else. SIMULATED: no phone app, no RF, no TAK server, and the gateway's
clock is put forward between people, because its pin budget covers ten minutes.

Usage: as pins-twin.py: two meshtasticd containers with UDP_BROADCAST on, on ports P1
and P2, and the radio libraries (tools/requirements-lora.txt). Both need lora.region
set and then a restart: a radio without a region has no key of its own, and the
firmware refuses a plain direct message without one. OUT names the record.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent
P1, P2 = int(os.environ.get("P1", "4403")), int(os.environ.get("P2", "4404"))
#: The sprint plan's pass marks (2026-12-28).
DEPARTURES = int(os.environ.get("DEPARTURES", "10"))
PINS = 10
MESSAGES = 20
CHAT_PASS_S = 15.0
#: Someone on TAK chats this often while missed pins go out.
CHAT_EVERY_S = 6.0
#: Two packets a pin, FORWARDER_GAP_S apart, and time to spare.
PINS_WAIT_S = 120.0
WAIT_S = 40.0
#: After a start a radio tells the others its key in its own time: 60 s was not always
#: enough on GitHub's machine (2026-12-29). So each is made to tell it, this often.
KEY_EVERY_S, KEY_WAIT_S = 15.0, 180.0
#: The radio's firmware takes one text in 2 s (dm-twin.py).
TEXT_INTERVAL_S = 2.2
#: Longer than the pin budget's window, a stay here and a radio's TAK attribution.
LATER_S = 3700.0
ALPHA, BRAVO = "uid-alpha", "uid-bravo"
NAMES = {ALPHA: "ALPHA", BRAVO: "BRAVO"}
POINT = (38.0339, -98.0214, 439.0)
ROOM = "All Chat Rooms"


def load_pins_twin() -> Any:  # noqa: ANN401 - a module loaded from a path
    """Load pins-twin.py, for its helpers."""
    spec = importlib.util.spec_from_file_location("pins_twin", HERE / "pins-twin.py")
    assert spec is not None and spec.loader is not None
    twin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(twin)
    return twin


def knows_key(radio: Any, node: str) -> bool:  # noqa: ANN401 - no types there
    """Whether a radio holds the key a private message to this node needs."""
    return bool(radio.nodes.get(node, {}).get("user", {}).get("publicKey"))


def tell_key(radio: Any, node: str) -> None:  # noqa: ANN401 - no types there
    """Have a radio send its own record, with its key, to this node."""
    from meshtastic.protobuf import mesh_pb2, portnums_pb2

    me = radio.getMyUser()
    record = mesh_pb2.User(
        id=me["id"],
        long_name=me["longName"],
        short_name=me["shortName"],
        public_key=base64.b64decode(me.get("publicKey", "")),
    )
    radio.sendData(record, destinationId=node, portNum=portnums_pb2.NODEINFO_APP)


def exchange_keys(here: Any, there: Any) -> bool:  # noqa: ANN401 - gateways by path
    """Whether each radio came to hold the other's key within KEY_WAIT_S."""
    end = time.time() + KEY_WAIT_S
    while time.time() < end:
        lacking = [
            (teller.iface, asker.me)
            for asker, teller in ((here, there), (there, here))
            if not knows_key(asker.iface, teller.me)
        ]
        if not lacking:
            return True
        for radio, node in lacking:
            if radio.getMyUser().get("publicKey"):
                tell_key(radio, node)
        time.sleep(KEY_EVERY_S)
    return False


def pin(uid: str) -> bytes:
    """Return a marker as TAK sends it."""
    return (
        f'<event version="2.0" uid="{uid}" type="b-m-p-s-m" how="h-g-i-g-o" '
        'time="2026-12-29T19:00:00Z" start="2026-12-29T19:00:00Z" '
        'stale="2027-12-29T19:00:00Z"><point lat="38.0339" lon="-98.0214" hae="439" '
        f'ce="9" le="9"/><detail><contact callsign="{uid}"/></detail></event>'
    ).encode()


class Lab:
    """The gateway, the remote person's radio, and what each side has seen."""

    def __init__(self, gw: Any, here: Any, there: Any, heard: dict[str, list]) -> None:  # noqa: ANN401
        """Give the gateway a clock that can be put forward."""
        self.gw, self.here, self.there, self.heard = gw, here, there, heard
        self.ahead = 0.0
        clock = {**vars(time), "monotonic": lambda: time.monotonic() + self.ahead}
        gw.time = SimpleNamespace(**clock)
        self.pins: dict[str, int] = {}
        self.chats: dict[str, tuple[float, str, str]] = {}  # text: when, to, kind
        self.to_tak: list[Any] = []

    async def listen(self) -> None:
        """Read both radios, as the gateway and as a remote phone."""
        gw, here, there = self.gw, self.here, self.there
        while True:
            while self.heard["here"]:
                p = self.heard["here"].pop(0)
                m = gw.decode(p, 0, here.me)
                if m is not None:
                    self.to_tak += here.apply(here.tr.from_lora(m), "lora")
            while self.heard["there"]:
                p = self.heard["there"].pop(0)
                f = gw.forwarder_in(p, 0, there.me)
                got = there.forwarder_in(f) if f else None
                if got is not None:
                    uid = got.cot.split(b'uid="')[1].split(b'"')[0].decode()
                    self.pins[uid] = self.pins.get(uid, 0) + 1
                m = gw.decode(p, 0, there.me)
                if m is not None and m.text:
                    self.chats[m.text] = (time.monotonic(), p.get("toId", ""), m.kind)
            await asyncio.sleep(0.1)

    async def until(self, pred: Callable[[], bool], secs: float = WAIT_S) -> bool:
        """Poll pred until it holds or secs pass."""
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if pred():
                return True
            await asyncio.sleep(0.1)
        return pred()

    def tak_says(self, uid: str, to: str, text: str) -> None:
        """Send a chat from a TAK user, to a room or to one person."""
        name = to if to == ROOM else "Remote"
        self.here.take(self.gw.build_geochat(NAMES[uid], uid, name, to, text), "twin")

    async def departure(self, n: int) -> dict[str, Any]:
        """One person leaves; return which pins and chats reached their radio."""
        gw, uid = self.gw, f"iphone-{n}"
        self.ahead += LATER_S
        self.here.take(gw.build_pli(f"P{n}", uid, POINT), "twin")
        want = [f"missed-{n}-{i}" for i in range(PINS)]
        for name in want:
            self.here.take(pin(name), "twin")
        # They go out once now, and this radio is out of reach for that.
        await self.until(self.here.forwarder_out.empty, PINS_WAIT_S)
        await asyncio.sleep(gw.FORWARDER_GAP_S + 1)
        self.ahead += gw.PIN_WINDOW_S + 1
        self.pins.clear()
        began = time.monotonic()
        self.there.lora_send(gw.LoraOut("pli", "^all", f"P{n}", point=POINT, uid=uid))
        sent: dict[str, float] = {}
        while time.monotonic() - began < PINS_WAIT_S:
            text = f"chat {n}-{len(sent)}"
            self.tak_says(ALPHA, ROOM, text)
            sent[text] = time.monotonic()
            if await self.until(lambda: set(want) <= set(self.pins), CHAT_EVERY_S):
                break
        took = time.monotonic() - began
        await self.until(lambda: set(sent) <= set(self.chats))
        late = [self.chats[t][0] - at for t, at in sent.items() if t in self.chats]
        return {
            "pins": len(set(want) & set(self.pins)),
            "seconds": round(took, 1),
            "chats sent": len(sent),
            "chats arrived": len(late),
            "slowest chat": round(max(late, default=0.0), 1),
        }

    async def direct(
        self, kind: str, uid: str, reply: Callable[[str, str], None]
    ) -> Any:  # noqa: ANN401
        """Send MESSAGES each way, from two TAK users; return what went right."""
        out = back = strayed = 0
        for i in range(MESSAGES):
            who = (ALPHA, BRAVO)[i % 2]
            text = f"{kind} out {i}"
            self.tak_says(who, uid, text)
            seen = f"{NAMES[who]}: {text}" if kind == "bare" else text
            await self.until(lambda s=seen: s in self.chats)
            to = self.chats.get(seen, (0.0, "", ""))[1]
            out += to == self.there.me
            strayed += to not in ("", self.there.me)
            await asyncio.sleep(TEXT_INTERVAL_S)
            answer = f"{kind} back {i}"
            reply(NAMES[who], answer)

            def got(a: str = answer) -> list[str]:
                return [o.to_uid for o in self.to_tak if a.encode() + b"<" in o.xml]

            await self.until(lambda g=got: bool(g()))
            back += got() == [who]
            strayed += any(to_uid != who for to_uid in got())
            await asyncio.sleep(TEXT_INTERVAL_S)
        return {"to the radio": out, "back to its writer": back, "strayed": strayed}


async def run(lab: Lab) -> dict[str, Any]:
    """Run every step; return what was seen."""
    gw, there = lab.gw, lab.there
    work = (lab.here.radio_send(), lab.here.forwarder_send(), there.radio_send())
    jobs = [asyncio.create_task(j) for j in (*work, lab.listen())]
    seen: dict[str, Any] = {"departures": []}
    try:
        for n in range(DEPARTURES):
            seen["departures"].append(await lab.departure(n))
            print(n, seen["departures"][-1], flush=True)
        for uid, name in NAMES.items():
            lab.here.take(gw.build_pli(name, uid, POINT), "twin")

        def app(to: str, text: str) -> None:
            chat = gw.LoraOut("chat", lab.here.me, "P", to=to, text=text, uid=uid_app)
            there.lora_send(chat)

        def bare(to: str, text: str) -> None:
            there.iface.sendText(f"{to}: {text}", destinationId=lab.here.me)

        uid_app = f"iphone-{DEPARTURES - 1}"
        seen["direct, TAK app"] = await lab.direct("app", uid_app, app)
        lab.ahead += LATER_S
        for uid, name in NAMES.items():
            lab.here.take(gw.build_pli(name, uid, POINT), "twin")
        lab.to_tak.clear()
        there.iface.sendText("hello")
        await lab.until(lambda: any(b"hello" in o.xml for o in lab.to_tak))
        uid_bare = next((o.via for o in lab.to_tak if b"hello" in o.xml), "")
        seen["direct, bare radio"] = await lab.direct("bare", uid_bare, bare)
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
    gw.log = lambda *_a, **_k: None
    heard: dict[str, list] = {"here": [], "there": []}
    radios: dict[str, Any] = {}

    def on_recv(packet: dict | None = None, interface: object = None) -> None:
        for name, radio in radios.items():
            if interface is radio:
                heard[name].append(packet or {})

    pub.subscribe(on_recv, "meshtastic.receive")
    sides = {}
    for name, port in (("here", P1), ("there", P2)):
        radios[name] = tcp.TCPInterface("127.0.0.1", portNumber=port)
        args = {"uid": f"gw-{name}", "room": [ROOM], "lora_format": "tak"}
        g = gw.Gateway(type("A", (), {**args, "pli_interval": 60.0})())
        g.iface, g.ch = radios[name], 0
        g.me = radios[name].getMyNodeInfo()["user"]["id"]
        sides[name] = g
    here, there = sides["here"], sides["there"]
    if not exchange_keys(here, there):
        print("FAIL the radios do not hold each other's key: set lora.region first")
        return 1
    seen = asyncio.run(run(Lab(gw, sides["here"], sides["there"], heard)))
    for radio in radios.values():
        # close() waits for ever on an old report of a full queue (seen 2026-12-29).
        radio.queueStatus = None
        radio.close()

    gone = seen["departures"]
    results = {
        f"{DEPARTURES} people each get all {PINS} missed pins": len(gone) == DEPARTURES
        and all(d["pins"] == PINS for d in gone),
        f"no chat waits over {CHAT_PASS_S:.0f} s meanwhile": all(
            d["chats arrived"] == d["chats sent"] and d["slowest chat"] <= CHAT_PASS_S
            for d in gone
        ),
    }
    for kind in ("direct, TAK app", "direct, bare radio"):
        want = {"to the radio": MESSAGES, "back to its writer": MESSAGES, "strayed": 0}
        results[f"{kind}: {MESSAGES} each way, none to anyone else"] = (
            seen[kind] == want
        )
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
    out = Path(os.environ.get("OUT", "remote-twin.json"))
    out.write_text(json.dumps(record, indent=1) + "\n")
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
