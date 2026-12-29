#!/usr/bin/env python3
"""End-to-end smoke test of an FTX 2027 lab node: enrollment, CoT, chat, maps.

Run with the OpenTAKServer virtualenv's Python, which carries ``cryptography``,
inside the private lab after the HTTPS trial in test/ftx-2027-iec/README.md.
The ordinary installed nginx site lacks the enrollment service SAN:

  sudo /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/lab_smoke.py \
      --secrets /etc/fml-ftx/ots-admin.env --out results.json

It drives the node the way a participant's phone does, with synthetic clients
in place of ATAK and iTAK:

1. replaces the default administrator password (os/ftx-2027-iec/ots_bootstrap.py);
2. creates two users through the administrator API;
3. enrolls each over 8446 with username and password, the request ATAK and
   iTAK make (``/Marti/api/tls/signClient/v2``), and refuses a wrong password;
4. connects both to the 8089 mutual-TLS CoT stream, announces each, and checks
   that a GeoChat to All Chat Rooms from one reaches the other with its sender;
5. refuses a CoT connection that presents no client certificate, and keeps
   the unauthenticated plain-TCP CoT port 8088 closed;
5a. connects with the installed LoRa gateway certificate, as the gateway does;
6. fetches tiles through nginx and Martin and compares them byte for byte with
   the MBTiles store, which proves the TMS row order end to end;
7. downloads the offline map file and the map source.

Every result is SIMULATED: synthetic clients on one machine, no radio, no phone.
It says nothing about RF, a real EUD, or Raspberry Pi performance.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "os" / "ftx-2027-iec"))
import ftx_start_points  # noqa: E402 (path set just above)
import ftx_team_points  # noqa: E402
import ots_bootstrap  # noqa: E402
from ftx_setup import host_opener  # noqa: E402

# A lab machine may carry an outbound proxy in its environment; the node is
# local, and a proxied request would test the proxy instead.
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "*"

CA = Path("/var/lib/ots/ca/ca.pem")
MAPS = Path("/var/lib/fml-ftx/maps")


class Results:
    """Collect one line per check, and whether it passed."""

    def __init__(self) -> None:
        """Start empty."""
        self.rows: list[dict[str, object]] = []

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        """Record and print one check."""
        self.rows.append({"check": name, "ok": ok, "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    @property
    def ok(self) -> bool:
        """Return whether every check passed."""
        return bool(self.rows) and all(r["ok"] for r in self.rows)


def lab_https_site(site: str) -> str:
    """Test the exercise web leaf on the two native HTTPS ports only."""
    native = "/var/lib/ots/ca/certs/opentakserver/opentakserver"
    pair = (
        f"    ssl_certificate {native}.pem;\n"
        f"    ssl_certificate_key {native}.nopass.key;"
    )
    for port in (8443, 8446):
        _, found, block = site.partition(f"listen {port} ssl;")
        if not found or block.split("\n}", 1)[0].count(pair) != 1:
            raise ValueError(f"unexpected native TLS site on {port}")
    if site.count(pair) != 2:
        raise ValueError("unexpected additional native TLS listener")
    return site.replace(pair, "    include /etc/nginx/snippets/ftx-browser-tls.conf;")


def server_context() -> ssl.SSLContext:
    """Require a matching SAN and the exercise CA."""
    ctx = ssl.create_default_context(cafile=str(CA))
    # Python SSLContext.hostname_checks_common_name defaults to true and
    # "falls back to verify the cert's subject common name" without a SAN.
    ctx.hostname_checks_common_name = False
    return ctx


# openssl/x509_vfy.h: "X509_V_ERR_HOSTNAME_MISMATCH                    62"
HOSTNAME_MISMATCH = 62


def require_name_mismatch(host: str, port: int) -> None:
    """No credentials or application data. A generic TLS failure cannot pass."""
    ctx = server_context()
    with socket.create_connection((host, port), timeout=10) as raw:
        try:
            with ctx.wrap_socket(raw, server_hostname="wrong.example.invalid"):
                raise RuntimeError(f"wrong TLS name accepted on {port}")
        except ssl.SSLCertVerificationError as error:
            if getattr(error, "verify_code", None) != HOSTNAME_MISMATCH:
                raise


def enroll(host: str, user: str, password: str, tmp: Path) -> tuple[Path, Path, int]:
    """Enroll one client the way ATAK/iTAK do; return (cert, key, HTTP status)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, user)]))
        .sign(key, hashes.SHA256())
    )
    # ATAK and iTAK send the CSR's base64 body without the PEM armour, and
    # OpenTAKServer 1.8.4 adds the BEGIN and END lines itself
    # (certificate_enrollment_api.py sign_csr_v2), so armour sent here would
    # be doubled and refused.
    pem = csr.public_bytes(serialization.Encoding.PEM).decode()
    body = "\n".join(ln for ln in pem.splitlines() if "-----" not in ln).encode()
    auth = base64.b64encode(f"{user}:{password}".encode()).decode()
    req = urllib.request.Request(
        f"https://{host}:8446/Marti/api/tls/signClient/v2?clientUid={uuid.uuid4()}",
        data=body,
        headers={
            "Authorization": f"Basic {auth}",
            "Accept": "application/json",
            # Without a content type urllib sends a form encoding, and Flask
            # then hands the endpoint an empty request.data.
            "Content-Type": "text/plain",
        },
        method="POST",
    )
    try:
        with host_opener(server_context()).open(req, timeout=30) as r:
            doc = json.loads(r.read())
            status = r.status
    except urllib.error.HTTPError as e:
        e.close()
        return Path(), Path(), e.code
    cert_pem = (
        "-----BEGIN CERTIFICATE-----\n"
        + doc["signedCert"].strip()
        + "\n-----END CERTIFICATE-----\n"
    )
    cert, keyf = tmp / f"{user}.pem", tmp / f"{user}.key"
    cert.write_text(cert_pem)
    keyf.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    keyf.chmod(0o600)
    return cert, keyf, status


def cot_connect(host: str, cert: Path | None, key: Path | None) -> ssl.SSLSocket:
    """Open the 8089 mutual-TLS CoT stream."""
    ctx = server_context()
    if cert and key:
        ctx.load_cert_chain(str(cert), str(key))
    raw = socket.create_connection((host, 8089), timeout=10)
    # OTS 1.8.4 blueprints/cli.py: ca.issue_certificate("opentakserver", True)
    # certificate_authority.py sign_csr uses DNS.1 for this non-IP name.
    # This checks the OTS identity, not a deployment-domain SAN on 8089.
    s = ctx.wrap_socket(raw, server_hostname="opentakserver")
    s.settimeout(2)
    return s


def now(offset: float = 0) -> str:
    """CoT timestamp."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + offset))


def sa(uid: str, callsign: str, lat: float, lon: float) -> bytes:
    """Build an ATAK-style SA, with takv and a contact endpoint.

    iTAK needs both before it will reply to a contact
    (docs/evidence/TBR-NET-02/2026-10-18-itak-reply-rule-and-two-way-dm-across-lora.md).
    """
    return (
        f'<event version="2.0" uid="{uid}" type="a-f-G-U-C" how="m-g" '
        f'time="{now()}" start="{now()}" stale="{now(300)}">'
        f'<point lat="{lat}" lon="{lon}" hae="1800" ce="10" le="10"/>'
        f'<detail><contact callsign="{callsign}" endpoint="*:-1:stcp"/>'
        f'<takv device="lab" platform="FTX-SMOKE" os="linux" version="0"/>'
        f'<__group name="Cyan" role="Team Member"/></detail></event>'
    ).encode()


def geochat(uid: str, callsign: str, text: str, msg_id: str) -> bytes:
    """Build a GeoChat to All Chat Rooms in ATAK's wire shape."""
    return (
        f'<event version="2.0" uid="GeoChat.{uid}.All Chat Rooms.{msg_id}" '
        f'type="b-t-f" how="h-g-i-g-o" time="{now()}" start="{now()}" '
        f'stale="{now(86400)}"><point lat="0" lon="0" hae="0" ce="9999999" '
        f'le="9999999"/><detail><__chat parent="RootContactGroup" '
        f'groupOwner="false" messageId="{msg_id}" chatroom="All Chat Rooms" '
        f'id="All Chat Rooms" senderCallsign="{callsign}"><chatgrp uid0="{uid}" '
        f'uid1="All Chat Rooms" id="All Chat Rooms"/></__chat>'
        f'<link uid="{uid}" type="a-f-G-U-C" relation="p-p"/>'
        f'<remarks source="BAO.F.ATAK.{uid}" to="All Chat Rooms" '
        f'time="{now()}">{text}</remarks></detail></event>'
    ).encode()


def point(uid: str, note: str, to: str = "") -> bytes:
    """Return a point on the map with a note, for everyone or for one callsign."""
    dest = f'<marti><dest callsign="{to}"/></marti>' if to else ""
    return (
        f'<event version="2.0" uid="{uid}" type="b-m-p-s-m" how="h-g-i-g-o" '
        f'time="{now()}" start="{now()}" stale="{now(3600)}">'
        '<point lat="38.02" lon="-97.98" hae="9999999.0" ce="9999999.0" '
        f'le="9999999.0"/><detail><contact callsign="TEST POINT"/>'
        f"<remarks>{note}</remarks>{dest}</detail></event>"
    ).encode()


def removal(uid: str) -> bytes:
    """Return the event that takes a point off everyone's map."""
    return (
        f'<event version="2.0" uid="{uuid.uuid4()}" type="t-x-d-d" how="m-g" '
        f'time="{now()}" start="{now()}" stale="{now(3600)}">'
        '<point lat="0" lon="0" hae="0" ce="9999999.0" le="9999999.0"/>'
        f'<detail><link uid="{uid}" relation="p-p"/></detail></event>'
    ).encode()


class EventReader:
    """Read CoT events across successive observation windows on one stream."""

    def __init__(self, stream: ssl.SSLSocket) -> None:
        """Retain incomplete frames until the next read."""
        self.stream = stream
        self.pending = b""
        self.closed = False

    def feed(self, chunk: bytes) -> list[ET.Element]:
        """Decode complete XML events without discarding the trailing fragment."""
        parts = (self.pending + chunk).split(b"</event>")
        self.pending = parts.pop()
        events = []
        for part in parts:
            start = part.find(b"<event")
            if start >= 0:
                try:
                    event = ET.fromstring(part[start:] + b"</event>")  # noqa: S314
                except ET.ParseError:
                    continue
                events.append(event)
        return events

    def read_until(
        self, enough: Callable[[list[ET.Element]], bool], seconds: float
    ) -> list[ET.Element]:
        """Collect events until they are enough and 3 s more, or for ``seconds``.

        A Raspberry Pi 4 needs about 17 s to share a changed list of starting
        points (two Pi 4s, 2026-12-22), a virtual machine a few.
        """
        events: list[ET.Element] = []
        end = time.monotonic() + seconds
        while not self.closed and time.monotonic() < end and not enough(events):
            events += self.read(1)
        return events + self.read(3)

    def read(self, seconds: float) -> list[ET.Element]:
        """Collect events until the deadline or a closed stream."""
        events = []
        end = time.monotonic() + seconds
        while not self.closed and time.monotonic() < end:
            try:
                chunk = self.stream.recv(65536)
            except (TimeoutError, ssl.SSLWantReadError):
                continue
            if not chunk:
                self.closed = True
                break
            events.extend(self.feed(chunk))
        return events


def read_events(s: ssl.SSLSocket, seconds: float) -> list[ET.Element]:
    """Collect events for a single observation window."""
    return EventReader(s).read(seconds)


def matching_chat(events: list[ET.Element], message_id: str) -> list[ET.Element]:
    """Select chat by its actual message identity, retaining duplicate deliveries."""
    return [
        event
        for event in events
        if event.get("type") == "b-t-f"
        and any(
            chat.get("messageId") == message_id
            for chat in event.findall("detail/__chat")
        )
    ]


def tile_check(host: str, map_id: str, results: Results) -> None:
    """Compare tiles served through nginx/Martin with the store's own bytes."""
    db = sqlite3.connect(f"file:{MAPS / (map_id + '.mbtiles')}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles "
        "ORDER BY zoom_level DESC LIMIT 5"
    ).fetchall()
    db.close()
    matched = 0
    for z, x, row, data in rows:
        y = (2**z - 1) - row  # TMS -> XYZ
        url = f"http://{host}/tiles/{map_id}/{z}/{x}/{y}"
        with urllib.request.urlopen(url, timeout=10) as r:
            matched += r.read() == bytes(data)
    results.add(
        f"tiles for {map_id} served byte-identical in XYZ order",
        matched == len(rows) and matched > 0,
        f"{matched}/{len(rows)}",
    )
    # Past the deepest stored zoom the last picture is enlarged (BB-87).
    z, x, row, data = rows[0]
    near = (
        f"http://{host}/tiles/{map_id}/{z + 2}/{x * 4 + 1}/{(2**z - 1 - row) * 4 + 1}"
    )
    try:
        with urllib.request.urlopen(near, timeout=10) as r:
            body, kind = r.read(), r.headers.get_content_type()
    except urllib.error.HTTPError as e:
        body, kind = b"", f"HTTP {e.code}"
    results.add(
        f"tiles for {map_id} are drawn closer than they are stored",
        kind.startswith("image/") and body[:3] == bytes(data)[:3] and body != data,
        kind,
    )


def check_join(host: str, form: bytes, results: Results) -> bool:
    """Only explicit retirement passes. An outage proves nothing."""
    retired = False
    try:
        direct = host_opener(server_context())
        request = urllib.request.Request(f"https://{host}/join/", data=form)
        with direct.open(request, timeout=20) as response:
            detail = f"HTTP {response.status}"
    except urllib.error.HTTPError as error:
        retired = error.code == 410
        detail = f"HTTP {error.code}"
        error.close()
    except OSError as error:
        detail = type(error).__name__
    results.add("public account creation retired", retired, detail)
    return retired


def required_maps(directory: Path, results: Results) -> list[Path]:
    """Fail rather than silently omit all map checks when no maps are staged."""
    files = sorted(directory.glob("*.mbtiles"))
    results.add("at least one offline map is staged", bool(files), str(len(files)))
    return files


def enroll_clients(
    api: ots_bootstrap.Api,
    host: str,
    roles: tuple[str, ...],
    run: str,
    directory: Path,
    results: Results,
) -> dict[str, tuple[Path, Path]]:
    """Create and enroll synthetic clients through the existing native APIs."""
    creds = {}
    for role in roles:
        name, pw = f"{role}{run}", secrets.token_urlsafe(12)
        status, _body = api.post(
            "/api/user/add",
            {
                "username": name,
                "password": pw,
                "confirm_password": pw,
                "roles": ["user"],
            },
        )
        results.add(f"create user {role}", status == 200, f"HTTP {status}")
        if status != 200:
            continue
        cert, key, status = enroll(host, name, pw, directory)
        results.add(f"enroll {role} over 8446", status == 200, f"HTTP {status}")
        if status == 200:
            creds[role] = (cert, key)
    return creds


def api_read(api: ots_bootstrap.Api, path: str) -> tuple[int, object]:
    """Read an existing OTS endpoint; do not print its response or token."""
    request = urllib.request.Request(  # noqa: S310 (lab loopback HTTP)
        api.base + path, headers={"Accept": "application/json"}
    )
    try:
        with api.opener.open(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, None


def participant_role_ok(profile: object, username: str) -> bool:
    """Check upstream /api/me identity and the ordinary user role."""
    if not isinstance(profile, dict):
        return False
    roles = profile.get("roles")
    if not isinstance(roles, list):
        return False
    return (
        profile.get("username") == username
        and profile.get("active") is True
        and len(roles) == 1
        and isinstance(roles[0], dict)
        and roles[0].get("name") == "user"
    )


def map_state_ok(payload: object) -> bool:
    """Check the four collections returned by the pinned OTS map endpoint."""
    return isinstance(payload, dict) and all(
        isinstance(payload.get(key), list)
        for key in ("euds", "markers", "rb_lines", "casevacs")
    )


def check_web_access(
    admin: ots_bootstrap.Api, username: str, password: str, results: Results
) -> None:
    """Verify native OTS account access using separate lab sessions."""
    anonymous = ots_bootstrap.Api(admin.base)
    for path in ("/api/me", "/api/map_state", "/api/users/all"):
        status, _ = api_read(anonymous, path)
        results.add("anonymous denied " + path, status in (401, 403))
    participant = ots_bootstrap.Api(admin.base)
    logged_in = participant.login(username, password)
    results.add("participant web login", logged_in)
    if not logged_in:
        return
    status, profile = api_read(participant, "/api/me")
    results.add(
        "participant profile has only ordinary user role",
        status == 200 and participant_role_ok(profile, username),
    )
    status, _ = api_read(participant, "/api/users/all")
    results.add("participant denied administrator roster", status in (401, 403))
    status, _ = api_read(admin, "/api/users/all")
    results.add("administrator can read roster", status == 200)
    status, payload = api_read(participant, "/api/map_state")
    results.add(
        "participant can read map state", status == 200 and map_state_ok(payload)
    )


# Flask-Security-Too 5.8.3 core.py, English CI authentication messages.
DISABLED_ACCOUNT = "Account is disabled."
GENERIC_AUTHN_FAILED = "Authentication failed - identity or password/passcode invalid"


def login_denied(api: ots_bootstrap.Api, username: str, password: str) -> bool:
    """Distinguish rejection of a previously valid login from a failed API."""
    status, body = api.post("/api/login", {"username": username, "password": password})
    if status in (401, 403):
        return True
    # Flask-Security-Too 5.8.3 views.login and utils.base_render_json
    # return 400 with field_errors. OTS enables generic responses.
    if status != 400 or not isinstance(body, dict):
        return False
    response = body.get("response")
    if not isinstance(response, dict):
        return False
    fields = response.get("field_errors")
    # forms.form_errors_munge moves login errors to the form level.
    # utils.json_error_response serializes that under the empty key.
    if fields == {"": [GENERIC_AUTHN_FAILED]}:
        return True
    return bool(
        isinstance(fields, dict)
        and fields
        and set(fields) <= {"username", "email", "password"}
        and all(
            messages in ([GENERIC_AUTHN_FAILED], [DISABLED_ACCOUNT])
            for messages in fields.values()
        )
    )


def check_account_revocation(
    admin: ots_bootstrap.Api, username: str, password: str, results: Results
) -> None:
    """Exercise blocking of the synthetic join account, then restore it."""
    participant = ots_bootstrap.Api(admin.base)
    logged_in = participant.login(username, password)
    results.add("synthetic account login before block", logged_in)
    if not logged_in:
        return
    status, body = admin.post("/api/user/deactivate", {"username": username})
    blocked = status == 200 and body.get("success") is True
    results.add("synthetic account deactivated", blocked)
    if not blocked:
        return
    try:
        fresh = ots_bootstrap.Api(admin.base)
        results.add(
            "blocked account refused fresh login",
            login_denied(fresh, username, password),
        )
        status, _ = api_read(participant, "/api/me")
        results.add("blocked account existing session denied", status in (401, 403))
    finally:
        status, body = admin.post("/api/user/activate", {"username": username})
        results.add(
            "synthetic account restored", status == 200 and body.get("success") is True
        )
    fresh = ots_bootstrap.Api(admin.base)
    results.add("restored account accepts login", fresh.login(username, password))


def check_missed_points(
    host: str, creds: dict[str, tuple[Path, Path]], results: Results
) -> None:
    """Share points while a phone is away; it must catch up once (ftx_presence)."""
    run = secrets.token_hex(3)
    kept, private, gone = (f"POINT-{n}-{run}" for n in ("kept", "private", "gone"))
    # A name of its own: the server names a queue after each, so one name for both
    # reads as two sessions of the same phone.
    here, away = f"HERE-{run}", f"AWAY-{run}"

    def arrive() -> tuple[ssl.SSLSocket, EventReader]:
        phone = cot_connect(host, *creds["bravo"])
        phone.sendall(sa(away, f"BRAVO-A-{run}", 38.06, -98.14))
        return phone, EventReader(phone)

    def notes(uid: str) -> list[str | None]:
        return [e.findtext("detail/remarks") for e in heard if e.get("uid") == uid]

    sender = cot_connect(host, *creds["alpha"])
    sender.sendall(sa(here, f"ALPHA-H-{run}", 38.05, -98.15))
    phone, reader = arrive()
    # A Pi 4 is still looking up what the phone missed 3 s after it arrives.
    time.sleep(8)
    sender.sendall(point(f"POINT-live-{run}", "seen live"))
    heard = reader.read(5)
    live = notes(f"POINT-live-{run}")
    results.add(
        "a connected phone gets a shared point", live == ["seen live"], str(live)
    )
    # Its last position, so that what it has already seen is not sent again.
    phone.sendall(sa(away, f"BRAVO-A-{run}", 38.06, -98.14))
    time.sleep(2)
    phone.close()
    time.sleep(3)
    for data in (
        point(kept, "first note"),
        point(kept, "latest note"),
        point(private, "for one person", to=f"ALPHA-H-{run}"),
        point(gone, "taken back"),
        removal(gone),
    ):
        sender.sendall(data)
    time.sleep(3)
    phone, reader = arrive()
    heard = reader.read(8)
    got = notes(kept)
    results.add(
        "a phone that was away gets the latest note on a point it missed",
        got == ["latest note"],
        str(got),
    )
    results.add("it does not get a point sent to one person", not notes(private))
    results.add("it does not get a point that was removed", not notes(gone))
    phone.sendall(sa(away, f"BRAVO-A-{run}", 38.06, -98.14))
    time.sleep(2)
    phone.close()
    time.sleep(3)
    phone, reader = arrive()
    heard = reader.read(6)
    results.add("coming back again does not repeat it", not notes(kept))
    phone.close()
    sender.close()


def check_team_edits(
    host: str, creds: dict[str, tuple[Path, Path]], results: Results
) -> None:
    """Edit a place in the team's mission as iTAK does; everyone gets it (BB-82)."""
    run = secrets.token_hex(3)
    me, team, other = f"EDIT-{run}", f"TEAM-{run}", f"OTHER-{run}"
    context = server_context()
    context.load_cert_chain(*creds["alpha"])

    def ask(method: str, path: str, body: object = None) -> int:
        joint = "&" if "?" in path else "?"
        web = http.client.HTTPSConnection(host, 8443, timeout=20, context=context)
        try:
            web.request(
                method,
                f"/Marti/api/missions/{path}{joint}creatorUid={me}",
                None if body is None else json.dumps(body),
                {"Content-Type": "application/json", "User-Agent": "iTAK/2.12.3"},
            )
            return web.getresponse().status
        finally:
            web.close()

    def edit(uid: str, note: str) -> bytes:
        return point(uid, note).replace(
            b"</detail>", f'<marti><dest uid="{me}"/></marti></detail>'.encode()
        )

    def arrive(uid: str) -> tuple[ssl.SSLSocket, EventReader]:
        phone = cot_connect(host, *creds["bravo"])
        phone.sendall(sa(uid, f"BRAVO-{uid}", 38.06, -98.14))
        return phone, EventReader(phone)

    def notes(events: list[ET.Element], uid: str) -> list[str | None]:
        return [e.findtext("detail/remarks") for e in events if e.get("uid") == uid]

    sender = cot_connect(host, *creds["alpha"])
    sender.sendall(sa(me, f"ALPHA-E-{run}", 38.05, -98.15))
    phone, reader = arrive(f"MATE-{run}")
    time.sleep(3)
    own = f"TEST-{run}"
    names = {ftx_team_points.TEAM_MISSION: team, own: other}
    for name, uid in names.items():
        ask("PUT", urllib.parse.quote(name))
        sender.sendall(edit(uid, "as it was added"))
        time.sleep(2)
        code = ask("PUT", urllib.parse.quote(name) + "/contents", {"uids": [uid]})
        results.add(f"a place goes into {name!r}", code == 200, f"HTTP {code}")
    reader.read(3)
    for uid in (team, other, f"LOOSE-{run}"):
        sender.sendall(edit(uid, "edited"))
    sender.sendall(edit(team, "edited"))  # sent back unchanged
    heard = reader.read(6)
    got = [e for e in heard if e.get("uid") == team]
    results.add(
        "an edit of a team point reaches others once, without a Send",
        notes(heard, team) == ["edited"] and got[0].find(".//dest") is None,
        str(notes(heard, team)),
    )
    results.add(
        "an edit in another mission, or in none, stays private",
        not notes(heard, other) and not notes(heard, f"LOOSE-{run}"),
    )
    late, late_reader = arrive(f"LATE-{run}")
    events = late_reader.read(8)
    results.add(
        "a phone that joins later gets the edited note",
        notes(events, team) == ["edited"] and not notes(events, other),
        str(notes(events, team)),
    )
    for name, uid in names.items():
        code = ask("DELETE", f"{urllib.parse.quote(name)}/contents?uid={uid}")
        results.add(f"a place comes out of {name!r}", code == 200, f"HTTP {code}")
    sender.sendall(edit(team, "after it was taken out"))
    results.add(
        "a place taken out of the mission is private again",
        not notes(reader.read(5), team),
    )
    for name in names:
        code = ask("DELETE", urllib.parse.quote(name))
        results.add(
            f"{name!r} can be deleted by who made it", code == 200, f"HTTP {code}"
        )
    for stream in (sender, phone, late):
        stream.close()


#: A photo's name on an iPhone, and one file of each other kind (B-61).
SAME_NAME = "image.jpg"
OTHER_KINDS = ("heic", "mp4", "mov", "gpx", "geojson", "csv", "docx", "mbtiles")


def check_files(
    api: ots_bootstrap.Api,
    host: str,
    creds: dict[str, tuple[Path, Path]],
    results: Results,
) -> None:
    """Send range lines and files as TAK apps do; others get each one whole (B-61)."""
    run = secrets.token_hex(3)
    context = server_context()
    context.load_cert_chain(*creds["alpha"])

    def ask(
        method: str, path: str, body: bytes = b"", kind: str = ""
    ) -> tuple[int, bytes]:
        web = http.client.HTTPSConnection(host, 8443, timeout=30, context=context)
        try:
            web.request(method, path, body or None, {"Content-Type": kind or "a/b"})
            answer = web.getresponse()
            return answer.status, answer.read()
        finally:
            web.close()

    def fetch(digest: str) -> bytes:
        return ask("GET", f"/Marti/sync/content?hash={digest}")[1]

    def form(name: str, data: bytes) -> tuple[bytes, str]:
        edge = secrets.token_hex(8)
        head = (
            f'--{edge}\r\nContent-Disposition: form-data; name="assetfile"; '
            f'filename="{name}"\r\nContent-Type: application/zip\r\n\r\n'
        )
        body = head.encode() + data + f"\r\n--{edge}--\r\n".encode()
        return body, f"multipart/form-data; boundary={edge}"

    photos = [f"photo {n} of {run}".encode() * 99 for n in (1, 2)]
    for photo in photos:
        ask("POST", f"/Marti/sync/upload?name={SAME_NAME}&creatorUid=A-{run}", photo)
    whole = [fetch(hashlib.sha256(p).hexdigest()) == p for p in photos]
    results.add("two files with one name both arrive", whole == [True] * 2, str(whole))

    packages = []
    for photo in photos:
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr(SAME_NAME, photo)
        packages.append(packed.getvalue())
        digest = hashlib.sha256(packages[-1]).hexdigest()
        body, kind = form(f"package-{run}.zip", packages[-1])
        ask("POST", f"/Marti/sync/missionupload?hash={digest}", body, kind)
    whole = [fetch(hashlib.sha256(p).hexdigest()) == p for p in packages]
    results.add(
        "two data packages with one name both arrive", whole == [True] * 2, str(whole)
    )
    refused = [
        kind
        for kind in OTHER_KINDS
        if ask("POST", f"/Marti/sync/upload?name={run}.{kind}", run.encode())[0] != 200
    ]
    results.add(
        "photos, videos, routes and documents are taken", not refused, str(refused)
    )
    code = ask("POST", f"/Marti/sync/upload?name={run}.exe", b"MZ")[0]
    results.add("a program is refused", code == 400, f"HTTP {code}")

    sender, phone = (cot_connect(host, *creds[n]) for n in ("alpha", "bravo"))
    sender.sendall(sa(f"RB-A-{run}", f"RBA-{run}", 38.05, -98.15))
    phone.sendall(sa(f"RB-B-{run}", f"RBB-{run}", 38.06, -98.14))
    time.sleep(3)
    reader = EventReader(phone)
    details = {
        f"LINE-whole-{run}": '<range value="120.5"/><bearing value="45.0"/>'
        '<bearingUnits value="0"/>',
        f"LINE-units-{run}": '<range value="120.5"/><bearing value="45.0"/>',
        f"LINE-odd-{run}": '<range value="120.5"/><bearing value="45.0"/>'
        '<rangeUnits value="9"/><northRef value="9"/>',
        f"LINE-bare-{run}": "",
    }
    for uid, detail in details.items():
        line = point(uid, "line").decode().replace("</detail>", detail + "</detail>")
        sender.sendall(re.sub(r'type="[^"]+"', 'type="u-rb-a"', line, count=1).encode())
    seen = {e.get("uid") for e in reader.read(8)}
    lost = [uid for uid in details if uid not in seen]
    results.add("a range and bearing line reaches others", not lost, str(lost))
    status, state = api_read(api, "/api/map_state")
    lines = state.get("rb_lines", []) if isinstance(state, dict) else []
    shown = {e.get("uid") for e in lines if e.get("end_latitude")}
    results.add(
        "the browser map gets a line with its end",
        {f"LINE-{k}-{run}" for k in ("whole", "units", "odd")} <= shown,
        f"HTTP {status}, {len(shown)} lines",
    )
    sender.close()
    phone.close()


def check_start_points(
    host: str, creds: dict[str, tuple[Path, Path]], results: Results
) -> None:
    """Share starting points as the setup page does; every phone gets them once."""
    if ftx_start_points.read()["points"]:
        print("SKIP  starting points: this node has a list in use")
        return
    run = secrets.token_hex(3)
    keep, edited, dropped = (str(uuid.uuid4()) for _ in range(3))

    def arrive(uid: str) -> tuple[ssl.SSLSocket, EventReader]:
        phone = cot_connect(host, *creds["bravo"])
        phone.sendall(sa(uid, f"BRAVO-{uid}", 38.06, -98.14))
        return phone, EventReader(phone)

    def notes(events: list[ET.Element]) -> dict[str, list[str | None]]:
        ours = {keep: [], edited: [], dropped: []}
        for e in events:
            if e.get("uid") in ours:
                ours[e.get("uid")].append(e.findtext("detail/remarks"))
        return ours

    def taken_off(events: list[ET.Element]) -> set[str | None]:
        off = [e for e in events if e.get("type") == "t-x-d-d"]
        return {link.get("uid") for e in off for link in e.iter("link")}

    def listed(*uids: str) -> list[dict[str, object]]:
        return [
            {"uid": u, "label": "TEST", "note": "start", "lat": 38.02, "lon": -97.98}
            for u in uids
        ]

    here, reader = arrive(f"START-H-{run}")
    time.sleep(8)  # as above: until it has been told what it missed
    try:
        ftx_start_points.share("Smoke test", listed(keep, edited, dropped))
        got = notes(reader.read_until(lambda e: all(notes(e).values()), 45))
        results.add(
            "connected phones get new starting points",
            all(v == ["start"] for v in got.values()),
            str(list(got.values())),
        )
        ftx_start_points.share("Smoke test", listed(keep, edited))
        here.sendall(point(edited, "somebody's own note"))
        gone = taken_off(reader.read_until(lambda e: dropped in taken_off(e), 45))
        results.add(
            "a point taken off the list is taken off the map",
            dropped in gone and keep not in gone,
        )
        late, late_reader = arrive(f"START-L-{run}")
        got = notes(late_reader.read(8))
        results.add(
            "a new phone gets each point once, and somebody's later note",
            got == {keep: ["start"], edited: ["somebody's own note"], dropped: []},
            str(list(got.values())),
        )
        late.sendall(sa(f"START-L-{run}", f"BRAVO-START-L-{run}", 38.06, -98.14))
        time.sleep(2)
        late.close()
        time.sleep(3)
        late, late_reader = arrive(f"START-L-{run}")
        got = notes(late_reader.read(6))
        results.add("coming back does not repeat them", not any(got.values()))
        late.sendall(sa(f"START-L-{run}", f"BRAVO-START-L-{run}", 38.06, -98.14))
        time.sleep(2)
        late.close()
        time.sleep(3)
        ftx_start_points.share("Smoke test", listed(edited))
        reader.read_until(lambda e: keep in taken_off(e), 45)
        late, late_reader = arrive(f"START-L-{run}")
        gone = taken_off(late_reader.read(8))
        results.add("a phone that was away is told a point was taken off", keep in gone)
        late.close()
    finally:
        ftx_start_points.share("", [])
        here.close()


def main(argv: list[str]) -> int:
    """Run every check; exit 0 only if all pass."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--secrets", required=True, type=Path)
    p.add_argument("--host", default="ots.ftx.lan")
    p.add_argument("--maps-host", default="maps.ftx.lan")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    res = Results()
    tmp = Path(tempfile.mkdtemp(prefix="ftx-smoke-"))

    gw_user = json.loads(Path("/etc/fml-ftx/node.json").read_text())["node"]
    gw_user = "gw_" + gw_user.replace("-", "_")
    rc = ots_bootstrap.main(
        ["--secrets", str(a.secrets), "--wait", "120", "--create-user", gw_user]
    )
    res.add("default admin password replaced and new one verified", rc == 0)
    api = ots_bootstrap.Api("http://127.0.0.1:8081")
    admin_pw = ots_bootstrap.read_secret(a.secrets, "OTS_ADMIN_PASSWORD")
    res.add(
        "published default password refused afterwards",
        not ots_bootstrap.Api("http://127.0.0.1:8081").login(
            "administrator", "password"
        ),
    )
    res.add("admin login", api.login("administrator", admin_pw))

    for port in (443, 8446, 8443, 8089):
        require_name_mismatch(a.host, port)
        print(f"PASS  wrong server name rejected on {port}")

    # Fresh names each run, so a rerun never meets last run's passwords.
    run = secrets.token_hex(3)
    creds = enroll_clients(api, a.host, ("alpha", "bravo"), run, tmp, res)
    _, _, bad = enroll(a.host, f"alpha{run}", "wrong-password", tmp)
    res.add("enrollment with a wrong password refused", bad == 401, f"HTTP {bad}")

    # Reuse the same name to detect creation even on an error response.
    joiner, join_pw = f"join{run}", secrets.token_urlsafe(12)
    form = urllib.parse.urlencode(
        {"username": joiner, "password": join_pw, "password2": join_pw}
    ).encode()
    check_join(a.host, form, res)
    status, _ = api.post(
        "/api/user/add",
        {
            "username": joiner,
            "password": join_pw,
            "confirm_password": join_pw,
            "roles": ["user"],
        },
    )
    res.add("administrator issues participant account", status == 200, f"HTTP {status}")
    if status == 200:
        check_web_access(api, joiner, join_pw, res)
        _, _, status = enroll(a.host, joiner, join_pw, tmp)
        res.add(
            "an administrator-issued account enrolls over 8446",
            status == 200,
            f"HTTP {status}",
        )
        check_account_revocation(api, joiner, join_pw, res)

    try:
        cot_connect(a.host, None, None).recv(1)
        res.add("CoT stream refuses a client with no certificate", False)
    except (ssl.SSLError, OSError) as e:
        res.add(
            "CoT stream refuses a client with no certificate", True, type(e).__name__
        )

    try:
        socket.create_connection((a.host, 8088), timeout=3).close()
        res.add("plain-TCP CoT port 8088 is closed", False, "connection accepted")
    except OSError:
        res.add("plain-TCP CoT port 8088 is closed", True)

    gw_dir = Path("/etc/fml-ftx/gw")
    if (gw_dir / "gw.pem").exists() and len(creds) == 2:
        listener = cot_connect(a.host, *creds["bravo"])
        listener.sendall(sa(f"lst-{run}", f"LISTEN-{run}", 38.0, -98.1))
        g = cot_connect(a.host, gw_dir / "gw.pem", gw_dir / "gw.key")
        guid = f"fml-ftx-gw-{run}"
        g.sendall(sa(guid, f"GW-{run}", 0.0, 0.0))
        seen = read_events(listener, 8)
        res.add(
            "the installed gateway certificate is accepted (its user exists)",
            any(e.get("uid") == guid for e in seen),
        )
        g.close()
        listener.close()

    if len(creds) == 2:
        ua, ub = f"ANDROID-{uuid.uuid4().hex[:12]}", f"{uuid.uuid4()}"
        sa_ = cot_connect(a.host, *creds["alpha"])
        sb = cot_connect(a.host, *creds["bravo"])
        # Callsigns unique per run: OpenTAKServer 1.8.4 holds euds.callsign
        # UNIQUE, so a second device reusing a callsign is silently dropped
        # (checked separately below).
        ca, cb = f"ALPHA-{run}", f"BRAVO-{run}"
        sa_.sendall(sa(ua, ca, 38.05, -98.15))
        sb.sendall(sa(ub, cb, 38.06, -98.14))
        time.sleep(3)
        text, mid = f"smoke {secrets.token_hex(4)}", str(uuid.uuid4())
        sa_.sendall(geochat(ua, ca, text, mid))
        reader = EventReader(sb)
        seen = reader.read(10)
        got_sa = any(e.get("uid") == ua for e in seen)
        got_chat = matching_chat(seen, mid)
        res.add("bravo receives alpha's position over 8089", got_sa)
        res.add("bravo receives alpha's All Chat Rooms message", bool(got_chat))
        res.add(
            "chat text intact",
            any(e.findtext("detail/remarks") == text for e in got_chat),
        )
        if got_chat:
            chat = got_chat[0].find("detail/__chat")
            sender = chat.get("senderCallsign") if chat is not None else None
            res.add("the message keeps its sender", sender == ca, str(sender))
        sa_.close()

        # Defect characterization, not a requirement: a new device (new uid)
        # announcing a callsign another EUD already holds. Passes when the
        # defect reproduces, so a fixed upstream shows up as a failure here.
        dup = cot_connect(a.host, *creds["alpha"])
        uc = f"ANDROID-{uuid.uuid4().hex[:12]}"
        dup.sendall(sa(uc, cb, 38.07, -98.13))
        time.sleep(3)
        seen = reader.read(6)
        res.add("bravo stream stays connected", not reader.closed)
        res.add(
            "known OTS 1.8.4 defect: reused callsign on a new device is dropped",
            not any(e.get("uid") == uc for e in seen),
        )
        # The drop is reported for the administrator (ftx_callsign.py,
        # Program Owner 2026-12-18), which is what makes it no longer silent.
        report = Path("/var/lib/fml-ftx/ots-reports/callsign-conflicts.json")
        try:
            clashes = json.loads(report.read_text())
        except (OSError, ValueError):
            clashes = []
        res.add(
            "the reused callsign is reported for the administrator",
            any(e.get("callsign") == cb and e.get("uid") == uc for e in clashes),
        )
        dup.close()
        sb.close()
        check_missed_points(a.host, creds, res)
        check_team_edits(a.host, creds, res)
        check_start_points(a.host, creds, res)
        check_files(api, a.host, creds, res)

    for m in required_maps(MAPS, res):
        tile_check(a.maps_host, m.stem, res)
        with urllib.request.urlopen(
            f"http://{a.maps_host}/maps/{m.name}", timeout=10
        ) as r:
            res.add(
                f"offline file {m.name} downloads whole",
                r.read() == m.read_bytes(),
            )
        with urllib.request.urlopen(
            f"http://{a.maps_host}/sources/{m.stem}.xml", timeout=10
        ) as r:
            src = ET.fromstring(r.read())  # noqa: S314
            res.add(
                f"map source {m.stem}.xml names the local tile URL",
                f"maps.{a.host.split('.', 1)[1]}/tiles/{m.stem}/"
                in (src.findtext("url") or ""),
            )
            # A phone browser shows text/xml inline unless told to save it,
            # and ATAK can only import a file the phone saved.
            res.add(
                f"map source {m.stem}.xml is offered as a download",
                (r.headers.get("Content-Disposition") or "").startswith("attachment"),
            )

    with urllib.request.urlopen(f"http://{a.maps_host}/index.html", timeout=10) as r:
        res.add("participant portal serves", r.status == 200)

    if a.out:
        a.out.write_text(
            json.dumps(
                {"when": now(), "tier": "SIMULATED", "results": res.rows}, indent=2
            )
            + "\n"
        )
    print("ALL PASS" if res.ok else "SOME CHECKS FAILED")
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
