#!/usr/bin/env python3
"""Reconnecting TAK probe for the tak.field failover campaign.

  tak-probe.py send|recv <host> <port> <cert.pem> <key.pem> <ca.pem> <seconds> <log.jsonl> [peer_uid]

send: a position report every second; reconnects 0.5 s after any failure.
recv: logs every event, and every report whose uid is peer_uid, with a UTC
      timestamp; reconnects the same way. Recovery after a fault is measured
      as (first peer report received after the fault) - (fault time).
Placeholder position only, never a real location.
"""
import json
import socket
import ssl
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

role, host, port, cert, key, ca, secs, logf = sys.argv[1:9]
peer = sys.argv[9] if len(sys.argv) > 9 else None
port, secs = int(port), int(secs)
UID = f'FML-PROBE-{role.upper()}-{socket.gethostname()}'
log = open(logf, 'a')


def now():
    return datetime.now(UTC)


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def note(**kw):
    log.write(json.dumps({'at': iso(now()), 'role': role, **kw}) + '\n')
    log.flush()


def pli():
    t = now()
    return (f'<event version="2.0" uid="{UID}" type="a-f-G-U-C" how="h-e" time="{iso(t)}" '
            f'start="{iso(t)}" stale="{iso(t + timedelta(seconds=60))}">'
            f'<point lat="0.0" lon="0.0" hae="0" ce="10" le="10"/>'
            f'<detail><contact callsign="{UID[-16:]}"/><__group name="Cyan" role="Team Member"/>'
            f'<remarks>seq {uuid.uuid4().hex[:8]}</remarks></detail></event>').encode()


ctx = ssl.create_default_context(cafile=ca)
ctx.check_hostname = False  # bench backends: CN takserver / takserver-b behind one name
ctx.load_cert_chain(cert, key)
end = time.time() + secs
while time.time() < end:
    try:
        raw = socket.create_connection((host, port), timeout=3)
        s = ctx.wrap_socket(raw, server_hostname=host)
        s.settimeout(1.0)
        note(event='connected', tls=s.version())
        buf, next_tx = b'', 0.0
        while time.time() < end:
            if role == 'send' and time.time() >= next_tx:
                s.sendall(pli())
                next_tx = time.time() + 1
            try:
                data = s.recv(65536)
            except (TimeoutError, socket.timeout):
                continue
            if not data:
                raise ConnectionError('closed by peer')
            buf += data
            while b'</event>' in buf:
                chunk, buf = buf.split(b'</event>', 1)
                i = chunk.find(b'<event')
                if i < 0:
                    continue
                try:
                    ev = ET.fromstring(chunk[i:] + b'</event>')
                except ET.ParseError:
                    continue
                if role == 'recv' and (peer is None or ev.get('uid') == peer):
                    note(event='rx', uid=ev.get('uid'), type=ev.get('type'))
        s.close()
    except Exception as e:  # noqa: BLE001 - every failure is logged, then retried
        note(event='disconnected', reason=f'{type(e).__name__}: {e}'[:160])
        time.sleep(0.5)
note(event='done')
