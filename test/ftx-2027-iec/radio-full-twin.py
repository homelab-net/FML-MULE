"""Lab twin for BB-121: a full radio holds whoever calls the library, not the gateway.

One simulated meshtasticd 2.7.26 radio (the pinned image) is given 40 packets of 201
bytes at once, first straight through the library as the gateway did, then through the
gateway's RadioThread (test/bench/fml-lora-gw.py). SIMULATED: no RF, no serial line,
the radio's own simulated airtime.

It fails unless the first way holds the caller for more than a second (so the radio
really was full) and the second never holds it for more than RADIO_POLL_S, and unless
the radio's thread then sends everything.

Usage: start one meshtasticd container (as test/bench/geochat-survival.sh does) on port
P1 (default 14461), then run this with the radio libraries installed
(tools/requirements-lora.txt). On 2026-12-30: the library held the caller 54.5 s in
all and 7.0 s at once; the hand-offs took under a millisecond.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "test" / "bench"), str(ROOT)]
P1 = int(os.environ.get("P1", "14461"))
PACKETS = 40


def _gateway() -> object:
    spec = importlib.util.spec_from_file_location(
        "fml_lora_gw", ROOT / "test" / "bench" / "fml-lora-gw.py"
    )
    assert spec is not None and spec.loader is not None
    gw = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gw  # dataclasses look their module up while built
    spec.loader.exec_module(gw)
    return gw


def burst(send: object) -> tuple[float, float]:
    """Send PACKETS at once; return the longest call and all of them, in seconds."""
    worst, start = 0.0, time.monotonic()
    for i in range(PACKETS):
        t = time.monotonic()
        send(b"x" * 200 + bytes([i]), destinationId="^all", portNum=256, wantAck=False)
        worst = max(worst, time.monotonic() - t)
    return worst, time.monotonic() - start


def main() -> int:
    """Run both ways and say whether the gateway would have waited."""
    gw = _gateway()
    from meshtastic import tcp_interface

    radio = tcp_interface.TCPInterface("127.0.0.1", portNumber=P1)
    time.sleep(1)
    worst, total = burst(radio.sendData)
    print(f"library: {total:.1f} s for {PACKETS}, the longest call {worst:.2f} s")
    held = worst > 1.0
    time.sleep(60)  # the radio empties its queue
    rt = gw.RadioThread(radio)
    longest = [0.0]

    def watch() -> None:
        while not rt.ready() or longest[0] == 0.0:
            longest[0] = max(longest[0], rt.stuck_s(time.monotonic()))
            time.sleep(0.05)

    threading.Thread(target=watch, daemon=True).start()
    worst, total = burst(rt.sendData)
    print(f"gateway: {total:.3f} s for {PACKETS}, the longest {worst:.4f} s")
    end = time.monotonic() + 180
    while not rt.ready() and time.monotonic() < end:
        time.sleep(0.1)
    print(f"radio thread: all sent {rt.ready()}, its longest call {longest[0]:.2f} s")
    ok = held and worst < gw.RADIO_POLL_S and rt.ready() and rt.failed == 0
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    # Not radio.close(): it sends a goodbye through the same wait for a free place,
    # and on 2026-12-30 it never returned. The library's heartbeat timer would also
    # keep an ordinary exit waiting for up to 300 s.
    os._exit(main())
