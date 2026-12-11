#!/usr/bin/env python3
"""Phase 0 probe: run the unchanged bench gateway, logging decode() in and out.

  p0-gw.py <path/to/fml-lora-gw.py> [gateway args...]

For every packet the radio hands the gateway, logs the port, channel, payload
length and first bytes, the keys meshtastic-python put in `decoded`, and what
the gateway's decode() returned. Positions are never logged; text only from
synthetic trial senders.
"""
import importlib.util
import json
import sys
import time

path = sys.argv[1]
spec = importlib.util.spec_from_file_location("fml_lora_gw", path)
gw = importlib.util.module_from_spec(spec)
sys.modules["fml_lora_gw"] = gw
spec.loader.exec_module(gw)
orig = gw.decode


def logged_decode(packet, channel, me):
    d = packet.get("decoded") or {}
    pl = d.get("payload", b"")
    raw = pl if isinstance(pl, (bytes, bytearray)) else b""
    out = orig(packet, channel, me)
    res = None
    if out is not None:
        res = {"kind": out.kind, "callsign": out.callsign, "uid": out.uid, "to": out.to,
               "text": out.text if "2lora" in (out.text or "") else None}
    print(json.dumps({"ev": "p0_rx", "t": round(time.time(), 3), "port": d.get("portnum"),
                      "ch": packet.get("channel", 0), "len": len(raw), "head": raw[:8].hex(), "full": raw.hex() if packet.get("channel", 0) == channel and d.get("portnum") in ("ATAK_PLUGIN", "TEXT_MESSAGE_APP") else None,
                      "decoded_keys": sorted(d), "result": res}), flush=True)
    return out


gw.decode = logged_decode
sys.argv = [path] + sys.argv[2:]
gw.main()
