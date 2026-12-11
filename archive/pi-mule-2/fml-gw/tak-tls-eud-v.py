#!/usr/bin/env python3
"""Synthetic TAK EUD over mutual TLS, for end-to-end tests through tak.field.

  tak-tls-eud.py --cert C --key K --ca CA [--host H] run --callsign X --seconds N
                 [--chat-every S --chat-tag T]

Connects like a real EUD, sends its PLI every 30 s, optionally sends a GeoChat
to All Chat Rooms every S seconds ("<tag> <n> <epoch>"), and logs every GeoChat
and PLI it receives as one JSON line (no coordinates). Reconnects on loss, so it
rides through a tak.field authority swap.
"""
import argparse
import json
import socket
import ssl
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from importlib import import_module  # noqa: E402

gw = import_module("fml-lora-gw")


def log(ev, **kw):
    print(json.dumps({"ev": ev, "t": round(time.time(), 3), **kw}), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="tak.field")
    p.add_argument("--port", type=int, default=8089)
    p.add_argument("--sni", default="tak.field")
    p.add_argument("--cert", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--ca", required=True)
    p.add_argument("--callsign", default="FML-IP-SIM")
    p.add_argument("--uid", default="fml-ip-sim")
    p.add_argument("--seconds", type=float, default=300)
    p.add_argument("--chat-every", type=float, default=0)
    p.add_argument("--chat-tag", default="ip")
    a = p.parse_args()
    state = {"sock": None, "n": 0}
    lock = threading.Lock()

    def send(b):
        with lock:
            if state["sock"]:
                try:
                    state["sock"].sendall(b)
                    return True
                except OSError:
                    pass
        return False

    def talker():
        last_pli = last_chat = 0
        while True:
            now = time.time()
            if now - last_pli >= 30 and send(gw.pli(a.callsign, a.uid, 0.0, 0.0, 0)):
                last_pli = now
            if a.chat_every and now - last_chat >= a.chat_every and state["sock"]:
                state["n"] += 1
                msg = f"{a.chat_tag} {state['n']} {now:.3f}"
                ok = send(gw.geochat(a.callsign, a.uid, gw.ALL, gw.ALL, msg))
                log("tx chat", msg=msg, ok=ok)
                last_chat = now
            time.sleep(0.5)

    def reader():
        while True:
            try:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.load_verify_locations(a.ca)
                ctx.load_cert_chain(a.cert, a.key)
                ctx.check_hostname = False
                s = ctx.wrap_socket(socket.create_connection((a.host, a.port), timeout=10),
                                    server_hostname=a.sni)
                s.settimeout(None)
                cn = dict(x[0] for x in s.getpeercert()["subject"]).get("commonName")
                san = [v for k, v in s.getpeercert().get("subjectAltName", ()) if k == "IP Address"]
                with lock:
                    state["sock"] = s
                # Announce at once on every (re)connect, as ATAK does.
                send(gw.pli(a.callsign, a.uid, 0.0, 0.0, 0))
                log("connected", server_cn=cn, server_ip_san=san)
                buf = b""
                while True:
                    c = s.recv(65536)
                    if not c:
                        raise ConnectionError("closed")
                    buf += c
                    while b"</event>" in buf:
                        one, buf = buf.split(b"</event>", 1)
                        i = one.find(b"<event")
                        if i < 0:
                            continue
                        try:
                            ev = ET.fromstring(one[i:] + b"</event>")  # noqa: S314
                        except ET.ParseError:
                            continue
                        typ, uid = ev.get("type", ""), ev.get("uid", "")
                        if uid == a.uid:
                            continue
                        chat = ev.find("detail/__chat")
                        if typ == "b-t-f" and chat is not None:
                            rem = ev.find("detail/remarks")
                            grp = chat.find("chatgrp"); log("rx chat", sender=chat.get("senderCallsign"), uid0=(grp.get("uid0") if grp is not None else None),
                                room=chat.get("chatroom"), msg=(rem.text if rem is not None else None))
                        elif typ.startswith("a-f-"):
                            c2 = ev.find("detail/contact")
                            log("rx pli", callsign=c2.get("callsign") if c2 is not None else None, uid=uid)
            except (OSError, ConnectionError, ssl.SSLError) as e:
                with lock:
                    state["sock"] = None
                log("disconnected", err=str(e)[:100])
                time.sleep(2)

    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=talker, daemon=True).start()
    time.sleep(a.seconds)


if __name__ == "__main__":
    main()
