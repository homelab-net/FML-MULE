"""Private live OTS recipient control before RF; FML-ADR-048/070.

Only synthetic identities and positions. Uses stock CoT/GeoChat fields.
This exercises TCP/EUD routing, never claims LoRa delivery.
"""
import json
import select
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from xml.etree.ElementTree import Element, SubElement, tostring

CONTACTS = {"ALPHA": "FML-UID-ALPHA", "BRAVO": "FML-UID-BRAVO", "CHARLIE": "FML-UID-CHARLIE"}


def event(uid, kind):
    now = datetime.now(timezone.utc)
    stamp = lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ")
    root = Element("event", version="2.0", uid=uid, type=kind, how="h-g-i-g-o",
                   time=stamp(now), start=stamp(now), stale=stamp(now + timedelta(minutes=10)))
    SubElement(root, "point", lat="1", lon="1", hae="0", ce="9999999", le="9999999")
    return root, SubElement(root, "detail")


def presence(name):
    root, detail = event(CONTACTS[name], "a-f-G-U-C")
    SubElement(detail, "contact", callsign="FML-" + name, endpoint="*:-1:stcp")
    SubElement(detail, "__group", name="Cyan", role="Team Member")
    SubElement(detail, "uid", Droid="FML-" + name)
    return tostring(root) + b"\n"


def chat(recipient, marker, use_uid=False):
    sender = CONTACTS["ALPHA"]
    target = CONTACTS.get(recipient, "FML-UID-UNKNOWN")
    message_id = str(uuid.uuid4())
    root, detail = event(f"GeoChat.{sender}.{target}.{message_id}", "b-t-f")
    group = SubElement(detail, "__chat", id=target, chatroom="FML-" + recipient,
                       groupOwner="false", messageId=message_id, senderCallsign="FML-ALPHA")
    SubElement(group, "chatgrp", id=target, uid0=sender, uid1=target)
    SubElement(detail, "link", uid=sender, type="a-f-G-U-C", relation="p-p")
    SubElement(detail, "remarks", source="BAO.F.ATAK." + sender, to=target,
               time=root.get("time")).text = marker
    destination = SubElement(SubElement(detail, "marti"), "dest")
    destination.set("uid" if use_uid else "callsign", target if use_uid else "FML-" + recipient)
    return tostring(root) + b"\n"


def collect(connections, marker, duration):
    buffers = {name: bytearray() for name in connections}
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        ready, _, _ = select.select(list(connections.values()), [], [], min(0.5, deadline - time.monotonic()))
        for connection in ready:
            data = connection.recv(65536)
            if not data:
                raise RuntimeError("EUD connection closed")
            name = next(name for name, value in connections.items() if value is connection)
            buffers[name].extend(data)
    return {name: bytes(data).count(marker.encode()) for name, data in buffers.items()}


def main():
    connections = {}
    try:
        for name in CONTACTS:
            connection = socket.create_connection(("127.0.0.1", 8088), timeout=8)
            connections[name] = connection
        collect(connections, "unused", 5)
        # Native OTS declares recipient queues when a presence is processed
        # after its asynchronous broker connection opens. Wait before the
        # first identity: once uid is set, later PLIs skip parse_device_info.
        for name, connection in connections.items():
            connection.sendall(presence(name))
        collect(connections, "unused", 3)
        marker = "FML-SYNTHETIC-DM-" + uuid.uuid4().hex[:12]
        connections["ALPHA"].sendall(chat("BRAVO", marker))
        delivered = collect(connections, marker, 8)
        print(json.dumps({"transport": "TCP only", "target": "FML-BRAVO", "delivery_counts": delivered}), flush=True)
        assert delivered["BRAVO"] == 1 and delivered["CHARLIE"] == 0 and delivered["ALPHA"] == 0, delivered
        uid_marker = "FML-SYNTHETIC-UID-DM-" + uuid.uuid4().hex[:12]
        connections["ALPHA"].sendall(chat("BRAVO", uid_marker, use_uid=True))
        uid_delivered = collect(connections, uid_marker, 8)
        print(json.dumps({"recipient_field": "UID", "delivery_counts": uid_delivered}), flush=True)
        assert uid_delivered["BRAVO"] == 1 and uid_delivered["CHARLIE"] == 0 and uid_delivered["ALPHA"] == 0, uid_delivered
        unknown = "FML-SYNTHETIC-UNKNOWN-" + uuid.uuid4().hex[:12]
        connections["ALPHA"].sendall(chat("UNKNOWN", unknown))
        rejected = collect(connections, unknown, 5)
        print(json.dumps({"unknown_recipient_delivery_counts": rejected}), flush=True)
        assert all(value == 0 for value in rejected.values()), rejected
        print("Named EUD positive and wrong-recipient controls passed", flush=True)
    finally:
        for connection in connections.values():
            connection.close()


if __name__ == "__main__":
    main()
