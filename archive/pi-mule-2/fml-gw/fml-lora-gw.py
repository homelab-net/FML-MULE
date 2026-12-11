#!/usr/bin/env python3
"""IP <-> LoRa TAK gateway that is just another client of tak.field.

    TAK EUDs (any bearer) -> tak.field front -> authoritative server
        <- TLS client (this) -> Meshtastic radio (serial) -> LoRa -> LoRa EUDs

FML-ADR-048 option 3 (PyTAK-class glue plus the Meshtastic Python API), chosen by
the Program Owner on 2026-10-18 because option 1 (OpenTAKServer's Meshtastic
path) dies whenever a TAK Server backend is promoted, and option 2 (TAK
Meshtastic Gateway) bridges one TAK client over multicast, not a server. Being a
client of tak.field, this follows whichever backend the front makes
authoritative, and reconnects across a swap.

Encoding is FML-ADR-070's: upstream's TAKPacket on the ATAK plugin port, sender
in Contact.callsign, recipient in GeoChat.to. Carries GeoChat and PLI only
(Meshtastic bandwidth); PLI to the mesh is rate-limited per uid.

Loop prevention: events this gateway injects carry uids beginning MESH- (and the
gateway's own uid); the server echoes them back and they are dropped here.

Every forwarded or received item is logged as one JSON line on stdout. The log
carries no coordinates: positions are counted, not recorded.

Usage:
  fml-lora-gw.py --host 192.168.8.170 --cert gw.crt --key gw.key --ca mule-root.crt
"""
from __future__ import annotations

import argparse
import glob
import json
import socket
import ssl
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ALL = "All Chat Rooms"
CHANNEL = "MULE-TEST"


def log(ev: str, **kw) -> None:
    print(json.dumps({"ev": ev, "t": round(time.time(), 3), **kw}), flush=True)


def cot_time(offset: float = 0) -> str:
    t = datetime.now(timezone.utc) + timedelta(seconds=offset)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def event(typ: str, uid: str, lat: float, lon: float, hae: float, stale: float, how: str = "m-g"):
    ev = ET.Element("event", {"version": "2.0", "type": typ, "uid": uid, "how": how,
                              "time": cot_time(), "start": cot_time(), "stale": cot_time(stale)})
    ET.SubElement(ev, "point", {"lat": f"{lat:.7f}", "lon": f"{lon:.7f}", "hae": f"{hae:.1f}",
                                "ce": "9999999", "le": "9999999"})
    return ev, ET.SubElement(ev, "detail")


def geochat(sender: str, sender_uid: str, to: str, to_uid: str, text: str) -> bytes:
    mid = str(uuid.uuid4())
    ev, det = event("b-t-f", f"GeoChat.{sender_uid}.{to_uid}.{mid}", 0, 0, 9999999, 86400, "h-g-i-g-o")
    chat = ET.SubElement(det, "__chat", {"parent": "RootContactGroup", "groupOwner": "false",
                                         "messageId": mid, "chatroom": to, "id": to_uid,
                                         "senderCallsign": sender})
    ET.SubElement(chat, "chatgrp", {"uid0": sender_uid, "uid1": to_uid, "id": to_uid})
    ET.SubElement(det, "link", {"uid": sender_uid, "type": "a-f-G-U-C", "relation": "p-p"})
    rem = ET.SubElement(det, "remarks", {"source": f"BAO.F.ATAK.{sender_uid}", "to": to_uid,
                                         "time": cot_time()})
    rem.text = text
    if to_uid != ALL:
        ET.SubElement(ET.SubElement(det, "marti"), "dest", {"callsign": to})
    return ET.tostring(ev)


def pli(callsign: str, uid: str, lat: float, lon: float, hae: float, remarks: str = "") -> bytes:
    ev, det = event("a-f-G-U-C", uid, lat, lon, hae, 180)
    ET.SubElement(det, "contact", {"callsign": callsign})
    ET.SubElement(det, "__group", {"name": "Cyan", "role": "Team Member"})
    if remarks:
        ET.SubElement(det, "remarks").text = remarks
    return ET.tostring(ev)


class Gateway:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.sock: ssl.SSLSocket | None = None
        self.lock = threading.Lock()
        self.roster: dict[str, str] = {}  # IP-side callsign -> uid
        self.mesh: dict[str, str] = {}  # mesh callsign -> node id
        self.last_pli: dict[str, float] = {}
        self.stats = {"tak_to_lora_chat": 0, "tak_to_lora_pli": 0, "lora_to_tak_chat": 0,
                      "lora_to_tak_pli": 0, "dropped_echo": 0, "connects": 0}

    # ---------- radio ----------
    def radio_up(self) -> None:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
        self.iface = SerialInterface(self.a.dev or glob.glob("/dev/ttyACM*")[0])
        idx = [c.index for c in self.iface.localNode.channels
               if c.role and c.settings.name == CHANNEL]
        if len(idx) != 1 or idx[0] == 0:
            raise SystemExit("FAIL: MULE-TEST not found exactly once off index 0")
        self.ch = idx[0]
        self.node_id = self.iface.getMyNodeInfo()["user"]["id"]
        pub.subscribe(self.on_lora, "meshtastic.receive")
        log("radio", node=self.node_id, channel=self.ch,
            hop_limit=self.iface.localNode.localConfig.lora.hop_limit)

    def lora_send(self, tak, dest: str = "^all") -> None:
        from meshtastic.protobuf import portnums_pb2
        self.iface.sendData(tak.SerializeToString(), destinationId=dest,
                            portNum=portnums_pb2.PortNum.ATAK_PLUGIN, channelIndex=self.ch,
                            wantAck=dest != "^all")

    def on_lora(self, packet, interface) -> None:
        from meshtastic.protobuf import atak_pb2
        d = packet.get("decoded") or {}
        if d.get("portnum") != "ATAK_PLUGIN":
            return
        if packet.get("channel", 0) != self.ch and not packet.get("pkiEncrypted"):
            return
        t = atak_pb2.TAKPacket()
        t.ParseFromString(d["payload"])
        frm = packet.get("fromId") or str(packet.get("from"))
        cs = t.contact.callsign or frm
        uid = f"MESH-{frm.lstrip('!')}"
        self.mesh[cs] = frm
        if t.HasField("chat"):
            to = t.chat.to or ALL
            to_uid = ALL if to == ALL else self.roster.get(to, ALL)
            self.tak_send(geochat(cs, uid, to if to_uid != ALL else ALL, to_uid, t.chat.message))
            self.stats["lora_to_tak_chat"] += 1
            log("lora->tak chat", sender=cs, to=to, routed_to=to_uid if to_uid == ALL else to,
                msg=t.chat.message, snr=packet.get("rxSnr"))
        elif t.HasField("pli"):
            self.tak_send(pli(cs, uid, t.pli.latitude_i * 1e-7, t.pli.longitude_i * 1e-7,
                              t.pli.altitude, "via LoRa gateway"))
            self.stats["lora_to_tak_pli"] += 1
            log("lora->tak pli", sender=cs, snr=packet.get("rxSnr"))

    # ---------- TAK ----------
    def tak_send(self, data: bytes) -> None:
        with self.lock:
            if self.sock is None:
                log("tak drop (disconnected)", bytes=len(data))
                return
            try:
                self.sock.sendall(data)
            except OSError as e:
                log("tak send error", err=str(e))

    def connect(self) -> ssl.SSLSocket:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(self.a.ca)
        ctx.load_cert_chain(self.a.cert, self.a.key)
        ctx.check_hostname = not self.a.no_hostname_check
        raw = socket.create_connection((self.a.host, self.a.port), timeout=10)
        s = ctx.wrap_socket(raw, server_hostname=self.a.sni)
        s.settimeout(None)
        return s

    def on_cot(self, xml: bytes) -> None:
        try:
            ev = ET.fromstring(xml)  # noqa: S314 (CoT from the authenticated TAK server)
        except ET.ParseError:
            return
        typ, uid = ev.get("type", ""), ev.get("uid", "")
        if uid.startswith("MESH-") or uid == self.a.uid or f".MESH-" in uid or self.a.uid in uid:
            self.stats["dropped_echo"] += 1
            return
        det = ev.find("detail")
        if det is None:
            return
        contact = det.find("contact")
        if typ.startswith("a-f-") and contact is not None:
            cs = contact.get("callsign", uid)
            self.roster[cs] = uid
            now = time.time()
            if now - self.last_pli.get(uid, 0) < self.a.pli_interval:
                return
            self.last_pli[uid] = now
            pt = ev.find("point")
            from meshtastic.protobuf import atak_pb2
            t = atak_pb2.TAKPacket()
            t.contact.callsign = cs
            t.contact.device_callsign = uid[:64]
            t.pli.latitude_i = int(float(pt.get("lat")) * 1e7)
            t.pli.longitude_i = int(float(pt.get("lon")) * 1e7)
            t.pli.altitude = int(float(pt.get("hae", 0)) if float(pt.get("hae", 0)) < 9e6 else 0)
            self.lora_send(t)
            self.stats["tak_to_lora_pli"] += 1
            log("tak->lora pli", sender=cs)
        elif typ == "b-t-f":
            chat = det.find("__chat")
            rem = det.find("remarks")
            if chat is None or rem is None or not (rem.text or "").strip():
                return
            sender = chat.get("senderCallsign", "?")
            room = chat.get("chatroom", ALL)
            link = det.find("link")
            if link is not None:
                self.roster.setdefault(sender, link.get("uid"))
            dest = "^all" if room == ALL else self.mesh.get(room)
            if dest is None:
                return  # a DM between IP EUDs; not for the mesh
            from meshtastic.protobuf import atak_pb2
            t = atak_pb2.TAKPacket()
            t.contact.callsign = sender
            t.chat.message = rem.text.strip()[: self.a.max_chat]
            t.chat.to = room
            self.lora_send(t, dest)
            self.stats["tak_to_lora_chat"] += 1
            log("tak->lora chat", sender=sender, to=room, msg=t.chat.message, dest=dest)

    def keepalive(self) -> None:
        while True:
            self.tak_send(pli(self.a.callsign, self.a.uid, self.a.lat, self.a.lon, 0,
                              "FML IP-LoRa gateway (bench)"))
            time.sleep(30)

    def run(self) -> None:
        self.radio_up()
        threading.Thread(target=self.keepalive, daemon=True).start()
        threading.Thread(target=self.report, daemon=True).start()
        while True:
            try:
                s = self.connect()
                with self.lock:
                    self.sock = s
                # Announce at once, as ATAK does: OpenTAKServer delivers nothing
                # to a connection until it has seen that client's own SA, so
                # waiting for the 30 s keepalive lost traffic after a swap.
                self.tak_send(pli(self.a.callsign, self.a.uid, self.a.lat, self.a.lon, 0,
                                  "FML IP-LoRa gateway (bench)"))
                self.stats["connects"] += 1
                peer = s.getpeercert()
                cn = dict(x[0] for x in peer["subject"]).get("commonName")
                log("tak connected", server_cn=cn, host=self.a.host)
                buf = b""
                while True:
                    chunk = s.recv(65536)
                    if not chunk:
                        raise ConnectionError("server closed")
                    buf += chunk
                    while b"</event>" in buf:
                        one, buf = buf.split(b"</event>", 1)
                        start = one.find(b"<event")
                        if start >= 0:
                            self.on_cot(one[start:] + b"</event>")
            except (OSError, ConnectionError, ssl.SSLError) as e:
                with self.lock:
                    self.sock = None
                log("tak disconnected", err=str(e)[:120])
                time.sleep(2)

    def report(self) -> None:
        while True:
            time.sleep(60)
            log("stats", **self.stats)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="tak.field")
    p.add_argument("--port", type=int, default=8089)
    p.add_argument("--sni", default="tak.field")
    p.add_argument("--no-hostname-check", action="store_true",
                   help="COCON OTS presents CN=opentakserver without a tak.field SAN")
    p.add_argument("--cert", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--ca", required=True)
    p.add_argument("--dev", default=None)
    p.add_argument("--callsign", default="FML-GW-A")
    p.add_argument("--uid", default="fml-gw-a")
    p.add_argument("--lat", type=float, default=0.0)
    p.add_argument("--lon", type=float, default=0.0)
    p.add_argument("--pli-interval", type=float, default=60)
    p.add_argument("--max-chat", type=int, default=180)
    Gateway(p.parse_args()).run()


if __name__ == "__main__":
    main()
