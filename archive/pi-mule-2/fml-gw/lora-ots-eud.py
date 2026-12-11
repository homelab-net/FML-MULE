#!/usr/bin/env python3
"""LoRa-side endpoint for the OTS option-1 trial (bench, MULE-TEST only).

  lora-ots-eud.py --seconds N [--send K] [--gap S] [--tag T] [--plain]

Listens for ATAK_PLUGIN packets on MULE-TEST and decodes them with a small
hand-rolled protobuf reader, so it accepts both upstream's unishox2-compressed
strings (what OpenTAKServer emits) and plain ones (what the bench gateway
emits). If --send, broadcasts K GeoChats to All Chat Rooms and one PLI, as
compressed TAKPackets (is_compressed=true), the ATAK plugin's form, or plain
with --plain. Logs the synthetic tag text, sender and recipient; positions are
counted, never logged.
"""
import argparse
import glob
import json
import struct
import time

import unishox2


def log(ev, **kw):
    print(json.dumps({"ev": ev, "t": round(time.time(), 3), **kw}), flush=True)


def varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def fld(num, wt, payload):
    key = varint((num << 3) | wt)
    if wt == 0:
        return key + varint(payload)
    if wt == 5:
        return key + payload
    return key + varint(len(payload)) + payload


def s(text, comp):
    if not comp:
        return text.encode()
    c, _ = unishox2.compress(text)
    return c


def takpacket(callsign, uid, comp, chat=None, pli=None):
    contact = fld(1, 2, s(callsign, comp)) + fld(2, 2, s(uid, comp))
    body = (fld(1, 0, 1) if comp else b"") + fld(2, 2, contact)
    if chat:
        to, msg = chat
        body += fld(6, 2, fld(1, 2, s(msg, comp)) + fld(2, 2, s(to, comp)))
    if pli:
        lat, lon = pli
        body += fld(5, 2, fld(1, 5, struct.pack("<i", lat)) + fld(2, 5, struct.pack("<i", lon)))
    return body


def parse(buf):
    out, i = {}, 0
    while i < len(buf):
        key, i = rv(buf, i)
        num, wt = key >> 3, key & 7
        if wt == 0:
            v, i = rv(buf, i)
        elif wt == 5:
            v, i = buf[i:i + 4], i + 4
        elif wt == 1:
            v, i = buf[i:i + 8], i + 8
        elif wt == 2:
            ln, i = rv(buf, i)
            v, i = buf[i:i + ln], i + ln
        else:
            raise ValueError("wire type")
        out[num] = v
    return out


def rv(buf, i):
    n = shift = 0
    while True:
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return n, i


def text(b, comp):
    if not comp:
        return b.decode("utf-8", "replace")
    try:
        return unishox2.decompress(b, 256)
    except Exception:
        return "<undecodable>"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=300)
    p.add_argument("--send", type=int, default=0)
    p.add_argument("--gap", type=float, default=20)
    p.add_argument("--tag", default="lora2ots")
    p.add_argument("--callsign", default="FML-LORA-OTS")
    p.add_argument("--uid", default="FML-LORA-OTS-UID")
    p.add_argument("--plain", action="store_true")
    a = p.parse_args()
    from meshtastic.protobuf import portnums_pb2
    from meshtastic.serial_interface import SerialInterface
    from pubsub import pub

    i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
    idx = [c.index for c in i.localNode.channels if c.role and c.settings.name == "MULE-TEST"]
    if len(idx) != 1 or idx[0] == 0:
        raise SystemExit("FAIL: MULE-TEST not found exactly once off index 0")
    ch = idx[0]

    def rx(packet, interface):
        d = packet.get("decoded") or {}
        if packet.get("channel", 0) != ch or d.get("portnum") != "ATAK_PLUGIN":
            if d.get("portnum") == "TEXT_MESSAGE_APP" and packet.get("channel", 0) == ch:
                log("rx_text", frm=packet.get("fromId"), text=d.get("text", "")[:80])
            elif packet.get("channel", 0) == ch:
                log("rx_port", frm=packet.get("fromId"), portnum=d.get("portnum"))
            return
        try:
            t = parse(d["payload"])
            comp = bool(t.get(1))
            c = parse(t.get(2, b""))
            ev = {"frm": packet.get("fromId"), "compressed": comp,
                  "callsign": text(c.get(1, b""), comp), "uid": text(c.get(2, b""), comp),
                  "hop_limit": packet.get("hopLimit"), "hop_start": packet.get("hopStart")}
            if 6 in t:
                g = parse(t[6])
                log("rx_chat", to=text(g.get(2, b""), comp), msg=text(g.get(1, b""), comp), **ev)
            elif 5 in t:
                log("rx_pli", **ev)
            else:
                log("rx_other", fields=sorted(t), **ev)
        except Exception as e:
            log("rx_bad", err=type(e).__name__, n=len(d.get("payload", b"")))

    rx_ref = rx
    pub.subscribe(rx_ref, "meshtastic.receive")
    log("start", ch=ch, send=a.send, compressed=not a.plain)
    comp = not a.plain
    end = time.time() + a.seconds
    sent = 0
    nxt = time.time() + 5
    while time.time() < end:
        if sent < a.send and time.time() >= nxt:
            msg = f"{a.tag} {sent + 1} {int(time.time())}"
            pkt = takpacket(a.callsign, a.uid, comp, chat=("All Chat Rooms", msg))
            i.sendData(pkt, portNum=portnums_pb2.PortNum.ATAK_PLUGIN, channelIndex=ch)
            log("tx_chat", msg=msg, bytes=len(pkt))
            sent += 1
            if sent == a.send:
                pli = takpacket(a.callsign, a.uid, comp, pli=(int(1e7 * 0.001), int(1e7 * 0.001)))
                time.sleep(a.gap)
                i.sendData(pli, portNum=portnums_pb2.PortNum.ATAK_PLUGIN, channelIndex=ch)
                log("tx_pli", bytes=len(pli))
            nxt = time.time() + a.gap
        time.sleep(0.2)
    log("stop", sent=sent)
    i.close()


main()
