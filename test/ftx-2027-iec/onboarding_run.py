#!/usr/bin/env python3
"""Go through onboarding as a new person with a phone would, and report each step.

The first real iPhone (2026-12-19) found faults the synthetic phones had hidden,
because those knew things a person does not: the server's internal name, its
certificate authority, a lower-case account. This run uses only what the
participant's instructions say, and is as strict as a phone:

- it looks up the IPv4, IPv6 and HTTPS records, and fails on "no such name";
- it checks every certificate against the name that was typed, and the age an
  iPhone accepts;
- the callsign is typed with a capital and spaces, as a phone's keyboard does;
- it joins TAK with only what is in the person's own connection file;
- a second person tries to take the first person's file.

It cannot tell how iTAK or ATAK itself behaves, or a phone's radio. Run it as root
on the TAK host, or anywhere with --password-file. It makes two accounts with the
prefix run_ and deletes them and their files. If joining with a code is off, it
turns it on for the run and off again.

    onboarding_run.py [--domain ftx.lan] [--out result.json]
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import html
import http.client
import http.cookiejar
import io
import json
import re
import secrets
import socket
import ssl
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

#: Apple, "Requirements for trusted certificates in iOS 13 and macOS 10.15"
#: (support 103769): a TLS server certificate must be valid 825 days or fewer.
APPLE_MAX_DAYS = 825
#: The address people are given (ftx_look.WEB).
WEB = "mule.local"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"
ANDROID = "Mozilla/5.0 (Linux; Android 16)"
RECORDS = {"IPv4": 1, "IPv6": 28, "HTTPS": 65}
PORTS = {"web": 443, "sign-up": 8446, "files": 8443, "TAK": 8089}


class Report:
    """Each step's outcome, printed as it happens."""

    def __init__(self) -> None:
        """Start empty."""
        self.rows: list[dict[str, Any]] = []

    def add(self, step: str, ok: bool, note: str = "") -> bool:
        """Record one step."""
        self.rows.append({"step": step, "ok": ok, "note": note})
        print(f"{'PASS' if ok else 'FAIL'}  {step}" + (f": {note}" if note else ""))
        return ok

    def attempt(self, step: str, do: Callable[[], str]) -> bool:
        """Record a step that raises when it fails and returns a note if not."""
        try:
            return self.add(step, True, do())
        except Exception as e:
            return self.add(step, False, f"{type(e).__name__}: {e}"[:200])

    def note(self, text: str) -> None:
        """Print something a person meets that is neither right nor wrong."""
        print(f"NOTE  {text}")


def lookup(server: str, name: str, record: int) -> tuple[int, int]:
    """(response code, answers) for one DNS question."""
    labels = b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
    question = struct.pack(">6H", 7, 256, 1, 0, 0, 0) + labels + b"\0"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.sendto(question + struct.pack(">2H", record, 1), (server, 53))
        head = struct.unpack(">6H", s.recv(512)[:12])
    return head[1] & 15, head[3]


def certificate(host: str, port: int) -> dict[str, Any]:
    """Return the names and lifetime of the certificate a phone is shown."""
    pem = ssl.get_server_certificate((host, port), timeout=6)
    with tempfile.NamedTemporaryFile("w", suffix=".pem") as f:
        f.write(pem)
        f.flush()
        # CPython's own parser; ssl offers no public one for an untrusted peer.
        got: dict[str, Any] = ssl._ssl._test_decode_cert(f.name)  # type: ignore[attr-defined]
    names = [v for k, v in got.get("subjectAltName", ()) if k == "DNS"]
    ends, starts = (ssl.cert_time_to_seconds(got[k]) for k in ("notAfter", "notBefore"))
    return {"names": names, "days": round((ends - starts) / 86400)}


def note_warning(report: Report, host: str) -> None:
    """Say if a phone's browser warns, since Browser below taps through it."""
    raw = socket.create_connection((host, 443), timeout=6)
    try:
        ssl.create_default_context().wrap_socket(raw, server_hostname=host).close()
    except ssl.SSLCertVerificationError as e:
        report.note(f"the browser shows a certificate warning: {e.verify_message}")


class Browser:
    """A person's browser: cookies, and redirects followed or reported."""

    def __init__(self, base: str, context: ssl.SSLContext | None = None) -> None:
        """Accept the certificate, as a person who tapped through would."""
        self.base, self.token = base, ""
        context = context or ssl._create_unverified_context()  # noqa: S323
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    def ask(
        self,
        path: str,
        body: bytes | None = None,
        kind: str = "application/json",
        method: str | None = None,
    ) -> tuple[int, str, bytes]:
        """(status, final address, body)."""
        url = path if path.startswith("http") else self.base + path
        request = urllib.request.Request(  # noqa: S310
            url,
            body,
            {
                "User-Agent": IPHONE,
                "Content-Type": kind,
                "Accept": "*/*",
                "Referer": self.base + "/",
                "X-XSRF-TOKEN": self.token,
                "X-CSRFToken": self.token,
            },
            method=method,
        )
        try:
            with self.opener.open(request, timeout=45) as r:
                return r.status, r.url, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.url or url, e.read()

    def form(self, path: str, **fields: str) -> tuple[int, str, bytes]:
        """Submit a web form."""
        data = urllib.parse.urlencode(fields).encode()
        return self.ask(path, data, "application/x-www-form-urlencoded")

    def post(self, path: str, fields: dict[str, Any]) -> tuple[int, str, bytes]:
        """Send JSON, as the server's own web pages do."""
        return self.ask(path, json.dumps(fields).encode())

    def sign_in(self, name: str, password: str) -> None:
        """Sign in to OpenTAKServer."""
        _, _, page = self.ask("/api/login")
        self.token = json.loads(page)["response"]["csrf_token"]
        status, _, page = self.post(
            "/api/login", {"username": name, "password": password}
        )
        if status != 200:
            raise RuntimeError(f"sign-in refused: HTTP {status}")
        self.token = json.loads(page)["response"].get("csrf_token", self.token)


def stamp(offset: float = 0) -> str:
    """Return a TAK timestamp."""
    when = dt.datetime.now(dt.UTC) + dt.timedelta(seconds=offset)
    return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def event(uid: str, callsign: str, text: str = "") -> bytes:
    """Return a position, or a message to All Chat Rooms when text is given."""
    room, kind, where = "All Chat Rooms", "a-f-G-U-C", uid
    detail = (
        f'<contact callsign="{callsign}" endpoint="*:-1:stcp"/>'
        '<__group name="Cyan" role="Team Member"/>'
    )
    if text:
        message = uuid.uuid4()
        kind, where = "b-t-f", f"GeoChat.{uid}.{room}.{message}"
        detail = (
            f'<__chat parent="RootContactGroup" groupOwner="false" '
            f'messageId="{message}" chatroom="{room}" id="{room}" '
            f'senderCallsign="{callsign}">'
            f'<chatgrp uid0="{uid}" uid1="{room}" id="{room}"/></__chat>'
            f'<link uid="{uid}" type="a-f-G-U-C" relation="p-p"/>'
            f'<remarks source="BAO.F.ATAK.{uid}" to="{room}" time="{stamp()}">'
            f"{text}</remarks>"
        )
    return (
        f'<event version="2.0" uid="{where}" type="{kind}" how="m-g" '
        f'time="{stamp()}" start="{stamp()}" stale="{stamp(300)}">'
        '<point lat="0.02" lon="0.02" hae="1" ce="10" le="10"/>'
        f"<detail>{detail}</detail></event>"
    ).encode()


class Phone:
    """A TAK app that knows only its connection file."""

    def __init__(self, package: bytes, folder: Path, callsign: str) -> None:
        """Read the server, the trust and the identity out of the file."""
        self.callsign, self.uid = callsign, f"RUN-{uuid.uuid4()}"
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            settings = z.read("config.pref").decode()
            entry = dict(re.findall(r'key="(\w+)"[^>]*>([^<]*)<', settings))
            self.host, port, _ = entry["connectString0"].split(":")
            self.port = int(port)
            files = {}
            for key, secret in (
                ("caLocation", "caPassword"),
                ("certificateLocation", "clientPassword"),
            ):
                name = entry[key].rsplit("/", 1)[-1]
                p12, pem = (
                    folder / f"{callsign}-{name}",
                    folder / f"{callsign}-{key}.pem",
                )
                p12.write_bytes(z.read(name))
                subprocess.run(  # noqa: S603
                    ["openssl", "pkcs12", "-legacy", "-in", str(p12), "-nodes",  # noqa: S607
                     "-passin", "stdin", "-out", str(pem)],
                    input=html.unescape(entry[secret]).encode(),
                    check=True,
                    capture_output=True,
                )  # fmt: skip
                files[key] = pem
        self.context = ssl.create_default_context(cafile=str(files["caLocation"]))
        self.context.load_cert_chain(str(files["certificateLocation"]))
        self.link: ssl.SSLSocket | None = None

    def connect(self, check_name: bool = True, first: str = "") -> None:
        """Connect to the address in the file, perhaps with a message first."""
        self.context.check_hostname = check_name
        raw = socket.create_connection((self.host, self.port), timeout=8)
        self.link = self.context.wrap_socket(raw, server_hostname=self.host)
        if first:
            # A person can type before the phone knows where it is (BB-57).
            self.link.sendall(event(self.uid, self.callsign, first))
            time.sleep(2)
        self.link.sendall(event(self.uid, self.callsign))

    def hears(self, text: str, seconds: float) -> bool:
        """Whether text arrives in time."""
        assert self.link is not None
        got, end = b"", time.monotonic() + seconds
        while time.monotonic() < end:
            self.link.settimeout(max(0.1, end - time.monotonic()))
            with contextlib.suppress(TimeoutError):
                part = self.link.recv(65536)
                if not part:
                    return False
                got += part
            if text.encode() in got:
                return True
        return False


def check_names(report: Report, domain: str, servers: list[str]) -> None:
    """Look up every name a person is told, the way an iPhone does."""
    for server in servers:
        for host in (WEB, *(f"{n}.{domain}" for n in ("go", "ots", "enroll"))):
            bad = []
            for label, record in RECORDS.items():
                try:
                    code, answers = lookup(server, host, record)
                except OSError as e:
                    bad.append(f"{label}: {e}")
                    continue
                if code or (label == "IPv4" and not answers):
                    bad.append(f"{label}: " + ("no such name" if code else "nothing"))
            report.add(f"{host} exists on {server}", not bad, ", ".join(bad))


def check_internet_test(report: Report, server: str) -> None:
    """Check that the phone's own test leads to the page, then passes."""

    def run() -> str:
        code, answers = lookup(server, "captive.apple.com", 1)
        if code or not answers:
            raise RuntimeError("not answered, so a phone with mobile data uses that")
        return ""

    report.attempt(f"the join page opens by itself on {server}", run)


def check_one_visit(report: Report, servers: list[str]) -> None:
    """Check that the page seen once, through any node, counts on all of them."""

    def get(server: str, host: str, path: str, agent: str) -> tuple[int, str, bytes]:
        c = http.client.HTTPConnection(server, 80, timeout=10)
        c.request("GET", path, headers={"Host": host, "User-Agent": agent})
        r = c.getresponse()
        return r.status, r.getheader("Location") or "", r.read()

    def ask(server: str, host: str, path: str) -> tuple[int, str]:
        return get(server, host, path, IPHONE)[:2]

    def window(agent: str, says: bytes, path: str = "/welcome") -> None:
        for server in servers:
            status, _, page = get(server, server, path, agent)
            if status != 200 or says not in page or b"<b>go." not in page:
                raise RuntimeError(f"{server}{path}: HTTP {status}, not the short page")

    def shown() -> str:
        window(IPHONE, b"<b>Done</b>")
        window(ANDROID, b'href="/stay"')
        window(ANDROID, b"now keeps this Wi-Fi", "/stay")
        return ""

    def run() -> str:
        probe = ("captive.apple.com", "/hotspot-detect.html")
        code, where = ask(servers[-1], *probe)
        if code == 302:
            page = urllib.parse.urlsplit(where)
            ask(str(page.hostname), str(page.hostname), page.path)
        stuck = [s for s in servers if ask(s, *probe)[0] != 200]
        if stuck:
            raise RuntimeError(f"the page would open again on {', '.join(stuck)}")
        return ""

    report.attempt("the page opens once, not again on another node", run)
    report.attempt("the window says where to go, on iPhone and Android", shown)


def on_tak_already() -> bool:
    """Say if this machine has a connection to a TAK port, as a gateway does."""
    rows = [r.split() for r in Path("/proc/net/tcp").read_text().splitlines()[1:]]
    return any(r[2].endswith(f":{8089:04X}") and r[3] == "01" for r in rows)


def check_certificates(
    report: Report, host: str, ports: dict[str, int] = PORTS
) -> None:
    """Check each certificate against what was typed."""
    for label, port in ports.items():

        def run(port: int = port) -> str:
            got = certificate(host, port)
            wrong = []
            if host not in got["names"]:
                wrong.append(f"made out to {', '.join(got['names'])}")
            if got["days"] > APPLE_MAX_DAYS:
                wrong.append(f"valid {got['days']} days, an iPhone's limit is 825")
            if wrong:
                raise ValueError("; ".join(wrong))
            return f"{got['days']} days"

        report.attempt(f"the {label} certificate ({port}) suits {host}", run)


def admin_page(base: str, password: str) -> tuple[Browser, str, str]:
    """Sign in on the setup page: (browser, form token, page)."""
    admin = Browser(base)
    admin.form("/setup/login", password=password)
    _, _, page = admin.ask("/setup/")
    csrf = re.search(r"name=csrf value=([\w-]+)", page.decode())
    if not csrf:
        raise RuntimeError("the setup page did not open after signing in")
    return admin, csrf[1], page.decode()


def shown_code(page: str) -> str:
    """Return the exercise code on the setup page, or "" while joining is off."""
    code = re.search(r"id=exercise-code>([A-Z0-9-]+)<", page)
    return code[1] if code else ""


def set_joining(base: str, password: str, on: bool) -> str:
    """Turn joining with a code on or off; return the code."""
    admin, csrf, _ = admin_page(base, password)
    _, _, page = admin.form("/setup/signup", csrf=csrf, set="on" if on else "off")
    return shown_code(page.decode())


def join_link(go: str, base: str) -> str:
    """Return where the Join button on the join page leads."""
    _, url, page = Browser(base).ask(go + "join.html")
    if not url.startswith("https://"):
        raise RuntimeError(f"the join page is not https: {url}")
    link = re.search(r'class="button" href="([^"]*/join/)">Get your', page.decode())
    if not link:
        raise RuntimeError("the join page has no button to get a file")
    return urllib.parse.urljoin(url, link[1])


def map_file(base: str, go: str) -> str:
    """Download the first map file the join page offers, as a phone does."""
    _, url, page = Browser(base).ask(go + "join.html")
    file = re.search(r'href="(/sources/[^"]+\.xml)"', page.decode())
    if not file and b"/sources/" in page:
        raise RuntimeError("the join page shows its map buttons as code")
    if not file:
        return "no maps on this node"
    status, _, body = Browser(base).ask(urllib.parse.urljoin(url, file[1]))
    if status != 200 or b"<customMapSource" not in body:
        raise RuntimeError(f"HTTP {status}, not a map file")
    return ""


def submit(
    base: str, link: str, callsign: str, code: str, phone: Browser | None = None
) -> tuple[int, str, str, str]:
    """Fill in the form and tap Join twice: (status, address, page, problem)."""
    phone = phone or Browser(base)
    status, _, page = phone.ask(link)
    once = re.search(r'name=once value="([\w-]+)"', page.decode())
    if status != 200 or not once:
        raise RuntimeError(f"no form: HTTP {status}")
    fields = {"once": once[1], "callsign": callsign, "code": code, "notice": "yes"}
    status, url, page = phone.form(link, **fields)
    if status == 200 and phone.form(link, **fields)[1] != url:
        raise RuntimeError("a second tap on Join gave another answer")
    note = re.search(r'class="note bad"[^>]*>([^<]*)<', page.decode())
    return status, url, page.decode(), html.unescape(note[1]) if note else ""


#: The four steps after the join form (ftx_person.path), in their order.
PATH_STEPS = ("connect", "map", "layers", "check")


def join_with_code(
    base: str, link: str, callsign: str, code: str, phone: Browser | None = None
) -> tuple[str, bytes]:
    """Join with the code as a new person: (browser map password, iPhone file)."""
    status, url, page, problem = submit(base, link, callsign, code, phone)
    if status != 200:
        raise RuntimeError(f"HTTP {status}: {problem}")
    found = tuple(re.findall(r'class="card step" id=step-(\w+)', page))
    if found != PATH_STEPS:
        raise RuntimeError(f"the page after the form has the steps {found}")
    file = re.search(r'href="([^"]+/iphone\.zip)"', page)
    secret = re.search(r"id=map-password>([^<]+)<", page)
    if not file or not secret:
        raise RuntimeError("no file was offered")
    status, _, data = Browser(base).ask(urllib.parse.urljoin(url, file[1]))
    if status != 200:
        raise RuntimeError(f"the file: HTTP {status}")
    return html.unescape(secret[1]), data


def joined_again(phone: Browser, link: str, name: str) -> str:
    """Check that the same browser, back on the join page, is shown who joined."""
    status, _, page = phone.ask(link)
    text = page.decode()
    if status != 200 or f"You joined as {name}" not in text or "name=once" in text:
        raise RuntimeError(f"HTTP {status}, not the page for someone who joined")
    return ""


def ots_pages_lead_to_ours(base: str) -> str:
    """Check that OpenTAKServer's own pages send a participant's browser to ours."""
    for page, ours in (("/login", "/join/"), ("/dashboard", "/join/"),
                       ("/video_streams", "/map?participant=1")):  # fmt: skip
        status, url, _ = Browser(base).ask(page)
        if not url.endswith(ours):
            raise RuntimeError(f"{page} opened {url} (HTTP {status})")
    return ""


def map_seen(base: str, go: str, domain: str) -> str:
    """Ask for a tile as a TAK app does, then wait for the MULE to have seen it."""
    _, _, page = Browser(base).ask(go + "join.html")
    found = re.search(r'href="/sources/([a-z0-9-]+)\.xml"', page.decode())
    if not found:
        return "no maps on this node"
    with contextlib.suppress(urllib.error.URLError):
        urllib.request.urlopen(
            f"http://maps.{domain}/tiles/{found[1]}/1/0/0", timeout=10
        ).close()
    for _ in range(12):  # nginx writes it within 5 s; ftx_go reads every 10 s
        told = json.loads(Browser(base).ask("/phone.json")[2])
        if told.get("map"):
            return ""
        time.sleep(2.5)
    raise RuntimeError("the MULE did not see the map tile asked for")


def refused(base: str, link: str, callsign: str, code: str, why: str) -> str:
    """Check that the form says no, for this reason."""
    status, _, _, problem = submit(base, link, callsign, code)
    if status == 200 or why not in problem:
        raise PermissionError(f"HTTP {status}: {problem}")
    return problem


def phone_file(base: str, password: str, name: str) -> bytes:
    """Get a person's file: the administrator makes the link, a phone opens it."""
    admin, csrf, _ = admin_page(base, password)
    _, _, page = admin.form("/setup/phone-file", csrf=csrf, name=name)
    link = re.search(r"<code>(https://[^<]+/setup/file/[\w-]+)</code>", page.decode())
    if not link:
        raise RuntimeError("the setup page gave no link")
    phone = Browser(base)
    status, url, page = phone.ask(html.unescape(link[1]))
    file = re.search(r'href="([^"]+/iphone\.zip)"', page.decode())
    if status != 200 or not file:
        raise RuntimeError(f"the link opened no download: HTTP {status}")
    status, _, data = phone.ask(urllib.parse.urljoin(url, file[1]))
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    return data


def packages(person: Browser) -> list[dict[str, Any]]:
    """Return every file this person is shown."""
    _, _, page = person.ask("/api/data_packages?per_page=200")
    listed: list[dict[str, Any]] = json.loads(page)["results"]
    return listed


def download(person: Browser, owner: str) -> bytes:
    """Download the owner's iTAK file."""
    wanted = f"{owner}_CONFIG_iTAK.zip".lower()
    for item in packages(person):
        if item["filename"].lower() == wanted:
            path = "/api/data_packages/download?hash=" + item["hash"]
            status, _, body = person.ask(path)
            if status == 200:
                return body
            raise RuntimeError(f"HTTP {status}")
    raise RuntimeError("not in the list")


def clean_up(base: str, password: str, prefix: str) -> str:
    """Delete this run's accounts and files."""
    admin = Browser(base)
    admin.sign_in("administrator", password)
    for item in packages(admin):
        if item["filename"].lower().startswith(prefix):
            admin.ask("/api/data_packages?hash=" + item["hash"], method="DELETE")
    _, _, page = admin.ask("/api/users?per_page=200")
    for user in json.loads(page)["results"]:
        if user["username"].lower().startswith(prefix):
            admin.post("/api/user/delete", {"username": user["username"]})
    _, _, page = admin.ask("/api/users?per_page=200")
    left = [
        u["username"]
        for u in json.loads(page)["results"]
        if u["username"].lower().startswith(prefix)
    ]
    if left or any(i["filename"].lower().startswith(prefix) for i in packages(admin)):
        raise RuntimeError(f"left behind: {left}")
    return ""


def start_page(base: str) -> str:
    """Type the one address people are given; its page leads to joining (B-115)."""
    _, url, page = Browser(base).ask(f"http://{WEB}/")
    if url != f"https://{WEB}/" or b"Start here" not in page:
        raise RuntimeError(f"opened {url}")
    if b'href="/join.html"' not in page or b"<summary>Menu" not in page:
        raise RuntimeError("no way to join, or no menu")
    return url


def onboard(report: Report, domain: str, password: str, folder: Path) -> None:
    """Two people, from the page on their phone to a message between them."""
    base, go = f"https://{WEB}", f"http://go.{domain}/"
    report.attempt(
        "the address people type opens the start page", lambda: start_page(base)
    )
    prefix = f"run_{secrets.token_hex(3)}_"
    typed = [prefix + "ann", prefix + "bo"]
    made: dict[str, str] = {}
    exercise: dict[str, str] = {}

    def page_is(wanted: str) -> Callable[[], str]:
        def run() -> str:
            _, url, page = Browser(base).ask(go)
            # The web map answers any address with its own page, so look inside.
            steps = b"Get your iTAK file" in page
            if wanted not in url or steps != (wanted == "/join"):
                raise RuntimeError(f"opened {url}, join steps: {steps}")
            return url

        return run

    def offers_map() -> str:
        # BB-131: a phone on TAK gets both, not a redirect to the map alone.
        _, url, page = Browser(base).ask(go)
        if b"/map?participant=1" not in page or b"join.html" not in page:
            raise RuntimeError(f"opened {url} without both ways")
        return url

    if on_tak_already():
        # Its radio gateway is a TAK client, so the page rightly opens the map.
        report.note("new phone to the join steps: not checked, this node is on TAK")
    else:
        report.attempt(
            "the common page sends a new phone to the join steps", page_is("/join")
        )

    def turn_on() -> str:
        exercise["before"] = shown_code(admin_page(base, password)[2])
        exercise["code"] = exercise["before"] or set_joining(base, password, True)
        exercise["link"] = join_link(f"{base}/", base)
        if not exercise["code"]:
            raise RuntimeError("no code is shown")
        return "already on" if exercise["before"] else "off before"

    if not report.attempt("the administrator has an exercise code to give", turn_on):
        return
    report.attempt("a map file downloads", lambda: map_file(base, go))
    code, link = exercise["code"], exercise["link"]

    def closed() -> str:
        set_joining(base, password, False)
        status, _, _ = Browser(base).ask(link)
        if status != 410:
            raise PermissionError(f"HTTP {status}")
        return ""

    try:
        people, files, phones = {}, {}, {}
        browsers: dict[str, Browser] = {}
        report.attempt(
            "a wrong code is refused",
            lambda: refused(base, link, typed[0], "AAAA-AAAA", "not right"),
        )
        for name in typed:
            short = name.rpartition("_")[2]

            def sign_up(name: str = name) -> str:
                # As a person types: a capital, a space for "_", a lower-case code.
                spoken = name.capitalize().replace("_", " ")
                browsers[name] = Browser(base)
                made[name], files[name] = join_with_code(
                    base, link, spoken, code.lower(), browsers[name]
                )
                return ""

            def sign_in(name: str = name) -> str:
                people[name] = Browser(base)
                people[name].sign_in(name, made[name])
                return ""

            if report.attempt(f"{short} joins with the code and gets a file", sign_up):
                report.attempt(f"{short} can sign in to the browser map", sign_in)
                report.attempt(
                    f"{short}'s browser, back on the join page, is shown who joined",
                    lambda name=name: joined_again(browsers[name], link, name),
                )
        report.attempt(
            "a callsign in use is refused",
            lambda: refused(base, link, typed[0], code, "taken"),
        )
        report.attempt(
            "OpenTAKServer's own pages lead a participant to ours",
            lambda: ots_pages_lead_to_ours(base),
        )
        report.attempt(
            "the MULE sees the map asked for, for the steps page",
            lambda: map_seen(base, go, domain),
        )
        if len(people) < 2:
            return

        def replace() -> str:
            files[typed[0]] = phone_file(base, password, typed[0])
            return ""

        report.attempt("the administrator can replace a lost file", replace)

        def steal() -> str:
            status, _, _ = people[typed[1]].post(
                "/api/certificate", {"username": next(iter(made))}
            )
            with contextlib.suppress(RuntimeError):
                download(people[typed[1]], typed[0])
                raise PermissionError("downloaded the other person's private key")
            if status == 200:
                raise PermissionError("made a new identity for the other person")
            return ""

        report.attempt("a person cannot take someone else's file", steal)
        for name, package in files.items():

            def join(name: str = name, package: bytes = package) -> str:
                phones[name] = Phone(package, folder, name)
                phones[name].connect()
                return ""

            if not report.attempt(
                f"{name.rpartition('_')[2]}'s app connects with the file", join
            ):
                with contextlib.suppress(Exception):
                    phones[name].connect(check_name=False)

        def steal_by_app() -> str:
            # The apps' port serves the same pages to anyone with a certificate.
            thief, victim = typed[1], next(iter(made))
            app = Browser(f"https://ots.{domain}:8443", phones[thief].context)
            app.sign_in(thief, made[thief])
            status, _, _ = app.post("/api/certificate", {"username": victim})
            if status == 200:
                raise PermissionError("made a new identity for the other person")
            return f"HTTP {status}"

        report.attempt("nor through the apps' own port", steal_by_app)
        live = [p for p in phones.values() if p.link]
        if len(live) == 2:
            time.sleep(3)
            for sender, reader in (live, live[::-1]):
                assert sender.link is not None
                text = f"check {secrets.token_hex(4)}"
                sender.link.sendall(event(sender.uid, sender.callsign, text))
                report.add("a message to everyone arrives", reader.hears(text, 12))
            sender, reader = live
            assert sender.link is not None
            sender.link.close()
            text = f"early {secrets.token_hex(4)}"
            # A new phone to the server: it has never sent a position.
            # Its own callsign too: the server refuses one that another device holds.
            sender.uid, sender.callsign = f"RUN-{uuid.uuid4()}", sender.callsign + "2"
            sender.connect(check_name=False, first=text)
            report.add(
                "a message typed before the first position arrives",
                reader.hears(text, 12),
            )
            report.attempt("the common page now offers the map and still the join",
                           offers_map)  # fmt: skip
        for phone in live:
            if phone.link:
                phone.link.close()
    finally:
        if not exercise["before"]:
            report.attempt("joining is refused once turned off", closed)
        report.attempt("the run's accounts and files are deleted",
                       lambda: clean_up(base, password, prefix))  # fmt: skip


def main() -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--domain", default="ftx.lan")
    p.add_argument("--dns", action="append", help="a node's address; repeat for more")
    p.add_argument(
        "--password-file", type=Path, default=Path("/etc/fml-ftx/ots-admin.env")
    )
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    password = a.password_file.read_text().strip().partition("=")[2].strip("'\"")
    report, servers = Report(), a.dns or ["10.77.0.1", "10.77.0.2"]
    check_names(report, a.domain, servers)
    for server in servers:
        check_internet_test(report, server)
    check_one_visit(report, servers)
    check_certificates(report, f"ots.{a.domain}")
    check_certificates(report, WEB, {"web": PORTS["web"]})
    note_warning(report, WEB)
    with tempfile.TemporaryDirectory() as folder:
        onboard(report, a.domain, password, Path(folder))
    failed = [r for r in report.rows if not r["ok"]]
    print(f"{len(report.rows) - len(failed)} passed, {len(failed)} failed")
    if a.out:
        a.out.write_text(json.dumps(report.rows, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
