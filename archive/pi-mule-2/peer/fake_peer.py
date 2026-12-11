#!/usr/bin/env python3
"""A fake peer-mode TAK EUD: multicast SA and All Chat Rooms GeoChat only.

  fake_peer.py sa SECONDS        send SA every 5 s for SECONDS
  fake_peer.py chat TEXT         send one All Chat Rooms message

It stands in for a second client in the TBR-HA-01 peer-mode check. It never
connects to a server, so it says nothing about how a real client behaves; it
only gives the real client under test a peer to hear and answer.
"""
import socket, sys, time, uuid
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

CALLSIGN, UID = "FML-PEER-SIM", "FML-PEER-SIM-UID"
LAT, LON = 38.8339, -104.8214  # the bench's synthetic point (tak-eud-ip.py)
SA_GROUP, CHAT_GROUP = ("239.2.3.1", 6969), ("224.10.10.1", 17012)
ROOM = "All Chat Rooms"


def ts(off=0.0):
    t = datetime.now(timezone.utc) + timedelta(seconds=off)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def sa(n):
    lat = LAT + 0.0001 * (n % 20)  # moves, so a stale contact is visible
    return (
        f'<event version="2.0" uid="{UID}" type="a-f-G-U-C" how="m-g" '
        f'time="{ts()}" start="{ts()}" stale="{ts(60)}">'
        f'<point lat="{lat:.7f}" lon="{LON:.7f}" hae="1800.0" ce="10" le="10"/>'
        f'<detail><contact callsign="{CALLSIGN}" endpoint="*:-1:stcp"/>'
        '<takv device="FML bench" platform="FML-PEER-SIM" os="linux" version="0"/>'
        '<__group name="Cyan" role="Team Member"/>'
        f'<uid Droid="{CALLSIGN}"/></detail></event>'
    ).encode()


def chat(text):
    mid = str(uuid.uuid4())
    return (
        f'<event version="2.0" uid="GeoChat.{UID}.{ROOM}.{mid}" type="b-t-f" '
        f'how="h-g-i-g-o" time="{ts()}" start="{ts()}" stale="{ts(86400)}">'
        '<point lat="0.0" lon="0.0" hae="9999999.0" ce="9999999" le="9999999"/>'
        f'<detail><__chat parent="RootContactGroup" groupOwner="false" '
        f'messageId="{mid}" chatroom="{ROOM}" id="{ROOM}" senderCallsign="{CALLSIGN}">'
        f'<chatgrp uid0="{UID}" uid1="{ROOM}" id="{ROOM}"/></__chat>'
        f'<link uid="{UID}" type="a-f-G-U-C" relation="p-p"/>'
        f'<remarks source="BAO.F.ATAK.{UID}" to="{ROOM}" time="{ts()}">{escape(text)}</remarks>'
        '</detail></event>'
    ).encode(), mid


def sock():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    return s


def main():
    mode = sys.argv[1]
    s = sock()
    if mode == "sa":
        end, n = time.time() + float(sys.argv[2]), 0
        while time.time() < end:
            s.sendto(sa(n), SA_GROUP)
            n += 1
            time.sleep(5)
        print(f"{ts()} sa sent {n}")
    elif mode == "chat":
        body, mid = chat(" ".join(sys.argv[2:]))
        s.sendto(body, CHAT_GROUP)
        print(f"{ts()} chat sent messageId={mid}")
    else:
        sys.exit("usage: fake_peer.py sa SECONDS | chat TEXT")


if __name__ == "__main__":
    main()
