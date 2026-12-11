#!/usr/bin/env python3
"""Synthetic LoRa TAK EUD (FML-ADR-070 encoding) that sends AND listens.

  lora-eud.py --seconds N [--chat-every S --chat-tag T --callsign X]

One serial connection: logs every ATAK_PLUGIN TAKPacket heard on MULE-TEST
(chat text, sender, recipient, SNR; PLI counted without coordinates) and, if
asked, broadcasts a GeoChat to All Chat Rooms every S seconds as
"<tag> <n> <epoch>". Hop limit is the radio's configured value (0 on the bench).
"""
import argparse
import glob
import json
import time


def log(ev, **kw):
    print(json.dumps({"ev": ev, "t": round(time.time(), 3), **kw}), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=300)
    p.add_argument("--chat-every", type=float, default=0)
    p.add_argument("--chat-tag", default="lora")
    p.add_argument("--callsign", default="FML-LORA-SIM")
    p.add_argument("--once", action="store_true", help="send --chat-tag verbatim, one time")
    a = p.parse_args()
    from meshtastic.protobuf import atak_pb2, portnums_pb2
    from meshtastic.serial_interface import SerialInterface
    from pubsub import pub

    i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
    idx = [c.index for c in i.localNode.channels if c.role and c.settings.name == "MULE-TEST"]
    if len(idx) != 1 or idx[0] == 0:
        raise SystemExit("FAIL: MULE-TEST not found exactly once off index 0")
    ch = idx[0]

    def rx(packet, interface):
        d = packet.get("decoded") or {}
        if d.get("portnum") != "ATAK_PLUGIN":
            return
        if packet.get("channel", 0) != ch and not packet.get("pkiEncrypted"):
            return
        t = atak_pb2.TAKPacket()
        t.ParseFromString(d["payload"])
        kind = "chat" if t.HasField("chat") else "pli" if t.HasField("pli") else "other"
        log("rx " + kind, sender=t.contact.callsign, to=t.chat.to if kind == "chat" else None,
            msg=t.chat.message if kind == "chat" else None, frm=packet.get("fromId"),
            snr=packet.get("rxSnr"), hopStart=packet.get("hopStart"))

    pub.subscribe(rx, "meshtastic.receive")
    log("lora eud up", channel=ch, hop_limit=i.localNode.localConfig.lora.hop_limit,
        node=i.getMyNodeInfo()["user"]["id"])
    end, n, last = time.time() + a.seconds, 0, 0
    while time.time() < end:
        if a.chat_every and time.time() - last >= a.chat_every and not (a.once and n):
            n += 1
            last = time.time()
            t = atak_pb2.TAKPacket()
            t.contact.callsign = a.callsign
            t.chat.to = "All Chat Rooms"
            t.chat.message = a.chat_tag if a.once else f"{a.chat_tag} {n} {last:.3f}"
            i.sendData(t.SerializeToString(), portNum=portnums_pb2.PortNum.ATAK_PLUGIN,
                       channelIndex=ch, wantAck=False)
            log("tx chat", msg=t.chat.message)
        time.sleep(0.2)
    i.close()


if __name__ == "__main__":
    main()
