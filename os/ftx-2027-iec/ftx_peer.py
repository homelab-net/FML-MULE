#!/usr/bin/env python3
"""Tell another TAK host this one's takeover number before either serves (BB-68).

Two nodes that both believe they are the host can start together: after a
takeover, when both were switched off and on. Neither has an address yet, so
neither answers the other's question for it, and the first to finish its start-up
check (ftx_failover.py gate) used to win, whatever its takeover number.

So every host sends its number to the whole bridge every SEND_S, from before that
check until it stops being the host. The frames need no address. They are signed
with a key made from the nodes' shared secret (NODES_KEY), because phones share
this network. Each also returns the last random value heard from the other node,
and a number counts only when it comes with one of this node's own latest values:
a frame someone recorded and sent again carries an old one. A frame that is
missing, false or old leaves the number unknown, never wrong.

What it hears goes to PEER_FILE for the start-up check and the 15 s check. Runs
as root on the host only (units/ftx-peer.service).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import secrets
import socket
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

CONF = Path("/etc/fml-ftx")
STATE = Path("/var/lib/fml-ftx")
PEER_FILE = Path("/run/fml-ftx-peer.json")
#: Exists while this host's start-up check has failed (units/ftx-host-gate.service).
#: It serves nobody then, so it must not make another host step down.
GATE_FAILED = Path("/run/fml-ftx-host-gate-failed")
BRIDGE = "br0"
#: IEEE 802, "Local Experimental EtherType 1": for private use on one network.
ETHERTYPE = 0x88B5
SEND_S = 2.0
#: How long a number counts after it was heard: five lost frames in a row.
FRESH_S = 10.0
#: This node's latest values that still count when they come back.
VALUES = int(FRESH_S / SEND_S)
MAGIC = b"FTXPEER1"
VALUE_BYTES = 16
_BODY = struct.Struct(f"!{len(MAGIC)}s6s{VALUE_BYTES}s{VALUE_BYTES}sI")
_MAC_BYTES = hashlib.sha256().digest_size
_ETHERNET = 14


def peer_key(nodes_key: str) -> bytes:
    """Derive this message's own key from NODES_KEY (base64)."""
    raw = base64.b64decode(nodes_key, validate=True)
    if not raw:
        raise ValueError("no NODES_KEY")
    return hmac.new(raw, b"ftx-peer", hashlib.sha256).digest()


def frame(key: bytes, mac: bytes, value: bytes, echo: bytes, epoch: int) -> bytes:
    """Return the Ethernet frame that says this host's takeover number."""
    body = _BODY.pack(MAGIC, mac, value, echo, epoch)
    head = b"\xff" * 6 + mac + struct.pack("!H", ETHERTYPE)
    return head + body + hmac.new(key, body, hashlib.sha256).digest()


def read_frame(key: bytes, data: bytes) -> tuple[bytes, bytes, bytes, int] | None:
    """Return (sender, its value, the value it returns, number), or None."""
    end = _ETHERNET + _BODY.size
    if len(data) < end + _MAC_BYTES:
        return None
    if data[12:14] != struct.pack("!H", ETHERTYPE):
        return None
    body = data[_ETHERNET:end]
    sent = data[end : end + _MAC_BYTES]
    if not hmac.compare_digest(sent, hmac.new(key, body, hashlib.sha256).digest()):
        return None
    magic, mac, value, echo, epoch = _BODY.unpack(body)
    return (mac, value, echo, epoch) if magic == MAGIC else None


class Talk:
    """What this host says, and what it has heard from another."""

    def __init__(self, key: bytes, mac: bytes) -> None:
        """Start with nothing heard."""
        self.key, self.mac = key, mac
        self.values: tuple[bytes, ...] = ()
        self.last = bytes(VALUE_BYTES)

    def say(self, epoch: int) -> bytes:
        """Return the next frame, with a new random value."""
        value = secrets.token_bytes(VALUE_BYTES)
        self.values = (*self.values, value)[-VALUES:]
        return frame(self.key, self.mac, value, self.last, epoch)

    def hear(self, data: bytes) -> int | None:
        """Take a frame; return the other host's number if it is live."""
        got = read_frame(self.key, data)
        if got is None or got[0] == self.mac:
            return None
        _mac, self.last, echo, epoch = got
        return epoch if echo in self.values else None


def note(epoch: int, now: float, path: Path = PEER_FILE) -> None:
    """Record the other host's number and when it was heard."""
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps({"epoch": epoch, "heard_monotonic": now}) + "\n")
    os.replace(tmp, path)


def heard_epoch(now: float, path: Path = PEER_FILE) -> int | None:
    """Return another host's takeover number if it was heard just now."""
    try:
        value = json.loads(path.read_text("utf-8"))
        number, at = value["epoch"], value["heard_monotonic"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if type(number) is not int or type(at) not in (int, float):
        return None
    age = now - at
    return number if math.isfinite(age) and 0 <= age < FRESH_S else None


def talk(key: bytes, own: int | None) -> None:
    """Send this number, if any, and listen on the bridge until something fails."""
    raw = Path(f"/sys/class/net/{BRIDGE}/address").read_text().strip()
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETHERTYPE)) as s:
        s.bind((BRIDGE, ETHERTYPE))
        me = Talk(key, bytes.fromhex(raw.replace(":", "")))
        due = time.monotonic()
        while True:
            now = time.monotonic()
            if now >= due:
                if own is not None and not GATE_FAILED.exists():
                    s.send(me.say(own))
                due = now + SEND_S
            s.settimeout(max(0.01, due - time.monotonic()))
            try:
                data = s.recv(2048)
            except TimeoutError:
                continue
            epoch = me.hear(data)
            if epoch is not None:
                note(epoch, time.monotonic())


def main() -> int:
    """Run until stopped; the bridge can appear after this starts."""
    import ftx_replica as rp

    # Read once. A host that steps down stores the winner's number while it still
    # holds the address; saying that one would make the winner step down as well.
    # Every change of role ends in a restart, so the number is never out of date.
    own: int | None = rp.epoch(STATE)
    said = ""
    if rp.cut_role_change(CONF) is not None:
        # The power failed while this node changed roles, and it goes back to being
        # the standby (BB-70). Its number can still be the higher one, and saying it
        # would make the host that serves step down too: nobody would serve.
        own = None
    while True:
        try:
            shared = rp.read_env(CONF / "secrets.env").get("NODES_KEY", "")
            talk(peer_key(shared), own)
        except (OSError, ValueError) as e:
            if str(e) != said:
                said = str(e)
                print(f"not talking to other hosts yet: {said}", file=sys.stderr)
            time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
