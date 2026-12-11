#!/usr/bin/env python3
"""Log peer-mode TAK multicast (SA, GeoChat) heard on this host.

Records time, group, source, kind, uid and callsign. Never positions.
Usage: mcast_watch.py SECONDS OUT.jsonl
"""
import json, re, select, socket, struct, sys, time
from datetime import datetime, timezone

GROUPS = [("239.2.3.1", 6969, "sa"), ("224.10.10.1", 17012, "chat")]

def field(pat, text):
    m = re.search(pat, text)
    return m.group(1) if m else None

def describe(buf):
    if buf[:1] == b"\xbf":
        strings = re.findall(rb"[\x20-\x7e]{6,}", buf)[:4]
        return {"fmt": "protobuf", "len": len(buf), "strings": [s.decode() for s in strings]}
    x = buf.decode("utf-8", "replace")
    return {"fmt": "xml", "len": len(buf),
            "type": field(r'<event[^>]*\stype="([^"]+)"', x),
            "uid": field(r'<event[^>]*\suid="([^"]+)"', x),
            "callsign": field(r'callsign="([^"]+)"', x),
            "chatroom": field(r'chatroom="([^"]+)"', x),
            "endpoint": field(r'endpoint="([^"]+)"', x)}

def main():
    secs, out = float(sys.argv[1]), sys.argv[2]
    socks = {}
    for group, port, kind in GROUPS:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", port))
        mreq = struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton("0.0.0.0"))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        socks[s] = kind
    end = time.time() + secs
    with open(out, "a") as log:
        while time.time() < end:
            ready, _, _ = select.select(list(socks), [], [], 1)
            for s in ready:
                buf, (src, _) = s.recvfrom(65535)
                rec = {"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                       "kind": socks[s], "src": src, **describe(buf)}
                log.write(json.dumps(rec) + "\n")
                log.flush()

if __name__ == "__main__":
    main()
