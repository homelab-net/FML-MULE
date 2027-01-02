"""One page for every device: work out its next step and send it there (B-34).

Runs on every node behind nginx. A phone that joins the Wi-Fi asks its maker's
address whether there is internet; dnsmasq answers with this node, so the phone
opens the welcome page by itself. Once the person has seen it, the same check is
answered as passed: without that an iPhone keeps using mobile data for web pages,
where the names of this network do not exist (Program Owner's phone, 2026-12-19).
One visit counts on every node and after a restart: the host keeps the list, and
another node asks it (BB-62).

The order of the steps: a node nobody has set up goes to setup; a node that
cannot reach the TAK host, or whose TAK server is down, shows its status; a phone
with a TAK connection is offered the browser map and still the way to join
(BB-131); every other phone goes to the join
page, on the host's https address (Program Owner, 2026-12-21). The window a phone
opens by itself cannot show an https page with this network's own certificate, so
it gets one short page that says what to open. An address is not an identity: it
only chooses a page, and no page here holds a name, a password or a connection file.
"""

from __future__ import annotations

import argparse
import html
import http.client
import ipaddress
import json
import os
import socket
import struct
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_look

#: OpenTAKServer's TLS port for TAK apps.
TAK_PORT = 8089
#: A phone may pause its TAK app while the browser is open, so a connection seen
#: this recently still counts.
RECENT_S = 5 * 60
#: A phone seen on TAK within this time gets the reconnect help, not a first join.
KNOWN_S = 12 * 3600
#: How long a phone's internet check is answered as passed. One exercise day.
PASSED_S = 24 * 3600
SAMPLE_S = 10
HOST_TIMEOUT_S = 1.5
#: Linux, include/net/tcp_states.h: TCP_ESTABLISHED = 1, TCP_LISTEN = 10.
ESTABLISHED, LISTEN = "01", "0A"
#: ftx_presence.py: one file for each address a TAK app sent a position from.
POSITIONS = Path("/run/fml-ftx-phones")
#: Beside a phone's file there once it has sent a position (ftx_presence.FIX).
FIX = ".fix"
#: What a TAK app fetched from this node by plain HTTP, one line each: the address
#: and "tiles" or "layers" (templates/nginx-portal.conf, log_format ftx_seen). The
#: steps page shows it as the map and layer steps done (FINAL-SPRINT.md, part 2).
SEEN = Path("/var/log/nginx/ftx-seen.log")
SEEN_KINDS = ("tiles", "layers")
#: The most read from that log at one sample. Older lines are skipped: what a phone
#: fetched ten seconds ago is what the page asks about.
SEEN_READ = 1 << 20

#: The browser map, for a participant.
MAP_PATH = "/map?participant=1"

APPLE_HOST = "captive.apple.com"
#: What the iPhone expects when there is internet.
APPLE_PASS = b"<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>"


def connections(table: str, port: int = TAK_PORT) -> tuple[bool, set[str]]:
    """(is anything listening, peer addresses) for port, from /proc/net/tcp."""
    listening, peers = False, set()
    for line in table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 4 or int(fields[1].rsplit(":", 1)[1], 16) != port:
            continue
        if fields[3] == LISTEN:
            listening = True
        elif fields[3] == ESTABLISHED:
            # Printed as one hexadecimal number in the CPU's own byte order.
            raw = struct.pack("=I", int(fields[2].split(":")[0], 16))
            peers.add(socket.inet_ntoa(raw))
    return listening, peers


def host_let_through(address: str, phone: str) -> bool:
    """Whether the TAK host has shown this phone the welcome page."""
    try:
        with urllib.request.urlopen(
            f"http://{address}/through/{phone}", timeout=HOST_TIMEOUT_S
        ) as r:
            return bool(r.status == 204)
    except (OSError, http.client.HTTPException):
        return False


def host_answers(address: str, timeout: float = HOST_TIMEOUT_S) -> bool:
    """Whether the TAK host's web server takes a connection."""
    try:
        with socket.create_connection((address, 80), timeout):
            return True
    except OSError:
        return False


class Go:
    """What this node knows, and the page that follows from it."""

    def __init__(
        self,
        node: Path,
        setup_mode: Path,
        read_table: Callable[[], str] = Path("/proc/net/tcp").read_text,
        reach: Callable[[str], bool] = host_answers,
        clock: Callable[[], float] = time.monotonic,
        memory: Path | None = None,
        ask_host: Callable[[str, str], bool] = host_let_through,
        positions: Path = POSITIONS,
        seen_log: Path = SEEN,
    ) -> None:
        """Set up; sample() is called on a timer by serve()."""
        self.node_path, self.setup_mode = node, setup_mode
        self.read_table, self.reach, self.clock = read_table, reach, clock
        self.seen: dict[str, float] = {}
        self.peers: set[str] = set()
        self.passed: dict[str, float] = {}
        self.listening = False
        self.memory, self.ask_host = memory, ask_host
        self.positions = positions
        self.seen_log = seen_log
        #: Address, then kind, then when this node last served it.
        self.fetched: dict[str, dict[str, float]] = {}
        #: Where the log was read to: (inode, offset). None until the first sample,
        #: which starts at its end: a phone is asked about what it does from now.
        self._read_to: tuple[int, int] | None = None
        self._lock, self._log_lock = threading.Lock(), threading.Lock()
        self._recall()

    def _recall(self) -> None:
        """Read back what was known before a restart."""
        if self.memory is None:
            return
        try:
            kept = json.loads(self.memory.read_text("utf-8"))
            now = self.clock()
            self.seen = {a: now - float(s) for a, s in kept["seen"].items()}
            self.passed = {a: now - float(s) for a, s in kept["passed"].items()}
            self.fetched = {
                a: {k: now - float(s) for k, s in kinds.items() if k in SEEN_KINDS}
                for a, kinds in kept.get("fetched", {}).items()
            }
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as e:
            print(f"earlier phones not read: {e}", flush=True)

    def _remember(self) -> None:
        """Keep both lists over a restart, as ages: the clock may be wrong then."""
        if self.memory is None:
            return
        now = self.clock()
        ages = {
            "seen": {a: round(now - t) for a, t in self.seen.items()},
            "passed": {a: round(now - t) for a, t in self.passed.items()},
            "fetched": {
                a: {k: round(now - t) for k, t in kinds.items()}
                for a, kinds in self.fetched.items()
            },
        }
        new = self.memory.with_suffix(".new")
        try:
            new.write_text(json.dumps(ages), "utf-8")
            os.replace(new, self.memory)
        except OSError as e:
            print(f"phones not kept: {e}", flush=True)

    def other_host(self) -> str | None:
        """Return the TAK host's address, or None when this node is the host."""
        node = self.node()
        if node["role"] == "authority" or node["address"] == node["authority"]:
            return None
        return str(node["authority"])

    def welcome(self) -> str:
        """Return the welcome page's address: on the host, which keeps the list.

        An address, not a name: a phone may ask another node's name server, and
        the page must be shown by the node that then answers the check.
        """
        host = self.other_host()
        if host is None or self.setup_mode.exists() or not self.reach(host):
            host = str(self.node()["address"])
        return f"http://{host}/welcome"

    def node(self) -> dict[str, Any]:
        """Return the node's settings as they are now: its role can change."""
        data: dict[str, Any] = json.loads(self.node_path.read_text())
        return data

    def sample(self) -> None:
        """Note which addresses have a TAK connection, and what they fetched."""
        listening, peers = connections(self.read_table())
        with self._log_lock:
            lines = self._new_seen()
        now = self.clock()
        with self._lock:
            before = set(self.seen)
            kept = {a: t for a, t in self.seen.items() if now - t < KNOWN_S}
            self.seen = {**kept, **dict.fromkeys(peers, now)}
            self.listening, self.peers = listening, set(peers)
            had = {a: set(k) for a, k in self.fetched.items()}
            self.fetched = {
                a: {k: t for k, t in kinds.items() if now - t < KNOWN_S}
                for a, kinds in self.fetched.items()
            }
            for address, kind in lines:
                self.fetched.setdefault(address, {})[kind] = now
            self.fetched = {a: k for a, k in self.fetched.items() if k}
            fetched = {a: set(k) for a, k in self.fetched.items()}
            if set(self.seen) != before or fetched != had:
                self._remember()

    def _new_seen(self) -> list[tuple[str, str]]:
        """Return (address, kind) for each line nginx wrote since the last sample.

        A log rotated away (logrotate's nginx rule takes /var/log/nginx/*.log) has
        another inode, and one cut short is read again from its start. A missing
        or unreadable log is no news: the person confirms the step instead.
        """
        try:
            with self.seen_log.open("rb") as f:
                inode = os.fstat(f.fileno()).st_ino
                end = f.seek(0, os.SEEK_END)
                at = self._read_to
                if at is None:
                    self._read_to = (inode, end)
                    return []
                start = at[1] if at[0] == inode and at[1] <= end else 0
                start = max(start, end - SEEN_READ)
                f.seek(start)
                data = f.read(end - start)
        except OSError:
            if self._read_to is None:
                self._read_to = (-1, 0)  # a log made later is read from its start
            return []
        # Only whole lines; the rest is read next time.
        whole = data.rfind(b"\n") + 1
        self._read_to = (inode, start + whole)
        found = []
        for line in data[:whole].decode("ascii", "replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and valid(parts[0]) and parts[1] in SEEN_KINDS:
                found.append((parts[0], parts[1]))
        return found

    def let_through(self, address: str) -> None:
        """Answer this phone's internet check as passed from now on."""
        now = self.clock()
        with self._lock:
            kept = {a: t for a, t in self.passed.items() if now - t < PASSED_S}
            self.passed = {**kept, address: now}
            self._remember()

    def is_through(self, address: str) -> bool:
        """Whether this phone has seen the welcome page, on this node or the host."""
        with self._lock:
            at = self.passed.get(address)
        if at is not None and self.clock() - at < PASSED_S:
            return True
        host = self.other_host()
        if host is None or not self.ask_host(host, address):
            return False
        self.let_through(address)
        return True

    def phone(self, address: str) -> dict[str, Any]:
        """Say how far the phone at this address has come, for its own page.

        "recent" is a connection lost a moment ago: a phone may pause its TAK app
        while the browser is in front. The position is one that connection sent,
        not how old it is.
        """
        self.sample()
        with self._lock:
            at, connected = self.seen.get(address), address in self.peers
        if at is None:
            tak = "never"
        elif connected:
            tak = "on"
        else:
            tak = "recent" if self.clock() - at < RECENT_S else "before"
        sent = valid(address) and (self.positions / f"{address}{FIX}").exists()
        with self._lock:
            fetched = set(self.fetched.get(address, {}))
        return {
            "server": self.listening,
            "tak": tak,
            "position": tak in ("on", "recent") and sent,
            # Only what this node served: a phone on another node's Wi-Fi takes
            # its maps there, and the person confirms the step instead.
            "map": "tiles" in fetched,
            "layers": "layers" in fetched,
        }

    def target(self, address: str, page: str = "") -> str:
        """Return the page the device at this address needs next.

        page is "join.html" for someone who asked for the join steps: they get
        them even with a TAK connection, unless the host cannot serve them.
        """
        node = self.node()
        ots = f"ots.{node['domain']}"
        join = f"https://{ots}/join.html"
        if self.setup_mode.exists():
            return f"https://{ots}/setup/"
        host = self.other_host()
        if host is not None:
            # Only the host sees TAK connections. It sees the phone's own
            # address too, so it decides.
            return f"http://{ots}/{page}" if self.reach(host) else "/index.html"
        self.sample()
        if not self.listening:
            return "/index.html"
        if page:
            return join
        with self._lock:
            at = self.seen.get(address)
        if at is None:
            return join
        if self.clock() - at < RECENT_S:
            return f"https://{ots}{MAP_PATH}"
        return f"{join}#reconnect"


def setup_mode_page(ots: str, other: str) -> str:
    """Say where the administrator sets this node up; other is the second way in."""
    return ftx_look.document(
        "Set up this MULE",
        "<h1>This MULE is not set up yet</h1>"
        "<section class=card><h2>You are the administrator</h2>"
        "<p>Open your browser (Safari or Chrome) and go to:</p>"
        f"<p class='address long'><b>https://{html.escape(ots)}/setup/</b></p>"
        "<p class=hint>It does not open? Go to "
        f"<b>https://{html.escape(other)}/setup/</b> instead.</p></section>"
        "<p class=note>If you are a participant, wait for the administrator.</p>",
        with_menu=False,
    )


def welcome_page(domain: str, first: str) -> str:
    """Return the window a phone opens by itself on joining the Wi-Fi."""
    other = html.escape(f"go.{domain}")
    return ftx_look.document(
        "Join the exercise",
        "<h1>You are on the exercise Wi-Fi</h1>"
        "<p class=safety>This is an exercise system. It does <b>not</b> replace your "
        f"radio or 911.</p>{ftx_look.trail('done', 'now', '')}{first}"
        "<section class=card><h2>Then open Safari or Chrome</h2><p>Go to:</p>"
        f"<p class=address><b>{ftx_look.WEB}</b></p>"
        "<p class=hint>Your browser warns <b>once</b> that the connection is not "
        "private, because this network has its own certificate. Check that the "
        f"address is <b>{ftx_look.WEB}</b>, then continue. Stop at any other warning "
        "and ask the administrator.</p>"
        f"<p class=hint>It does not open? Go to <b>{other}</b> instead. The address is "
        f"then <b>{html.escape(f'ots.{domain}')}</b>.</p></section>",
        with_menu=False,
    )


CLOSE = (
    "<section class=card><h2>First, close this window</h2>"
    "<p>Tap <b>Done</b>, or Cancel and then use this Wi-Fi.</p></section>"
)
STAY = (
    "<section class=card><h2>First, stay connected</h2>"
    '<div class=next><a class=button href="/stay">Keep this Wi-Fi</a></div>'
    "<p class=hint>Your phone may leave a Wi-Fi without internet. This window may "
    "close.</p></section>"
)
KEPT = "<p class=arrived>This phone now keeps this Wi-Fi.</p><br>"


def away_page() -> str:
    """Tell someone who asked to join while the host cannot take them."""
    return ftx_look.document(
        "Joining is not ready",
        "<h1>You cannot join just now</h1>"
        f"{ftx_look.trail('done', 'stop', '')}"
        "<section class=card><p>The TAK server is not answering. It may be starting, "
        "or another MULE may be taking over, which takes some minutes.</p>"
        '<div class=next><a class=button href="/join.html">Try again</a></div>'
        "<p class=hint>Give it five minutes. If it still does not work, tell the "
        "administrator.</p></section>"
        '<a class=go href="/index.html">This MULE\'s status</a>',
    )


def choice_page(ots: str) -> str:
    """Offer the map to a phone already on TAK, and still the way to join.

    A phone on TAK went straight to the map, and someone on a borrowed or shared
    phone, or whose app was connected as someone else, could not join (the iPhone
    session of 2026-12-30, BB-131).
    """
    at = html.escape(ots)
    return ftx_look.document(
        "Open the map or join",
        "<h1>This phone is on TAK</h1>"
        f"{ftx_look.trail('done', 'done', '')}"
        "<section class=card><p>Your TAK app has been connected from this phone.</p>"
        f'<div class=next><a class=button href="https://{at}{MAP_PATH}">'
        "Open the map</a></div>"
        "<p class=hint>The map in this browser. It asks you to sign in if this browser "
        "has not joined.</p></section>"
        f'<a class=go href="https://{at}/join.html">Join, or join as someone else</a>',
    )


def home_page(*, server: bool, tak: str) -> str:
    """Return the start page at mule.local: the next step, then every page there is.

    server and tak are what Go.phone() knows: whether the TAK server takes
    connections, and whether this phone's TAK app has one. It sends nobody on by
    itself, so someone who wants another page can always choose it.
    """
    joined = tak != "never"
    if not server:
        first = (
            "<section class=card><h2>TAK is not answering</h2><p>The main MULE may "
            "be starting, or another one may be taking over. Allow about 6 minutes. "
            "<b>Use your voice radio until then.</b></p><p>Your TAK app connects "
            "again by itself.</p>"
            '<div class=next><a class=button href="/">Try again</a></div></section>'
        )
    elif joined:
        again = (
            ""
            if tak in ("on", "recent")
            else "<p>This phone was on TAK earlier. Open your TAK app: it connects "
            "again by itself within a minute.</p>"
        )
        first = (
            f"<section class=card><h2>This phone is on TAK</h2>{again}"
            '<div class=next><a class=button href="/map?participant=1">Open the map'
            '</a></div><p><a href="/join.html">Join again, or as someone else</a></p>'
            "</section>"
        )
        if again:
            first = first.replace("is on TAK", "has joined")
    else:
        first = (
            "<section class=card><h2>New here?</h2>"
            '<div class=next><a class=button href="/join.html">Join with this phone</a>'
            "</div><p class=hint>Have iTAK or ATAK installed, your callsign and the "
            "exercise code.</p></section>"
        )
    states = ("done", "stop" if not server else "done" if joined else "now", "")
    return ftx_look.document(
        "Start page",
        "<h1>Start here</h1><p class=safety>This is an exercise system. It does "
        f"<b>not</b> replace your radio or 911.</p>{ftx_look.trail(*states)}{first}"
        "<section class=card><h2>Everything on this MULE</h2>"
        f"<nav class=places aria-label='Every page'>{ftx_look.places()}</nav>"
        "</section>",
    )


def valid(address: str) -> bool:
    """Whether this is an IPv4 address."""
    try:
        ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return True


def handler(go: Go) -> type[BaseHTTPRequestHandler]:
    """Build the request handler around one Go."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(
            self,
            status: int,
            body: bytes = b"",
            location: str | None = None,
            kind: str = "text/html; charset=utf-8",
        ) -> None:
            self.send_response(status)
            # A remembered answer would send the next person to an old step.
            self.send_header("Cache-Control", "no-store")
            if location:
                self.send_header("Location", location)
            if status != 204:
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _welcome(self, domain: str, first: str) -> None:
            page = welcome_page(domain, first)
            self._reply(200, page.encode())

        def do_GET(self) -> None:
            """Answer a phone's internet check, or send it to its page."""
            address = self.headers.get("X-Real-IP", "")
            path = self.path.split("?")[0]
            domain = go.node()["domain"]
            if path.startswith("/check/"):
                if not go.is_through(address):
                    self._reply(302, location=go.welcome())
                elif path.startswith(f"/check/{APPLE_HOST}/"):
                    self._reply(200, APPLE_PASS)
                else:
                    self._reply(204)
            elif path.startswith("/through/"):
                # Another node asks. Only whether a page was shown is told.
                phone = path.removeprefix("/through/")
                self._reply(204 if valid(phone) and go.is_through(phone) else 404)
            elif path == "/welcome":
                # An iPhone leaves the Wi-Fi if its window is closed before the
                # check passes, so it passes as soon as the page is shown. An
                # Android phone closes the window then, so it gets a button.
                iphone = "iPhone" in self.headers.get("User-Agent", "")
                if iphone:
                    go.let_through(address)
                if go.setup_mode.exists():
                    go.let_through(address)
                    page = setup_mode_page(ftx_look.WEB, f"ots.{domain}")
                    self._reply(200, page.encode())
                else:
                    self._welcome(domain, CLOSE if iphone else STAY)
            elif path == "/phone":
                # Only about the phone that asks, by the address nginx saw.
                told = json.dumps(go.phone(address)).encode()
                self._reply(200, told, kind="application/json")
            elif path == "/home":
                # mule.local itself (nginx-ots.conf).
                now = go.phone(address)
                self._reply(
                    200, home_page(server=now["server"], tak=now["tak"]).encode()
                )
            elif path == "/stay":
                go.let_through(address)
                self._welcome(domain, KEPT)
            elif path == "/stay/join":
                # The same button on the https join page (nginx-ots.conf).
                go.let_through(address)
                self._reply(302, location="/join.html")
            elif path == "/join.html":
                where = go.target(address, "join.html")
                if where == "/index.html":
                    self._reply(200, away_page().encode())
                else:
                    self._reply(302, location=where)
            else:
                where = go.target(address)
                if where == f"https://ots.{domain}{MAP_PATH}":
                    self._reply(200, choice_page(f"ots.{domain}").encode())
                else:
                    self._reply(302, location=where)

        do_HEAD = do_GET

        def log_message(self, format: str, *args: object) -> None:
            """Keep participants' addresses out of the journal; nginx logs."""

    return Handler


def serve(go: Go, listen: tuple[str, int]) -> None:
    """Sample on a timer and answer requests until stopped."""

    def sampler() -> None:
        while True:
            try:
                go.sample()
            except (OSError, ValueError) as e:
                print(f"connections not read: {e}", flush=True)
            time.sleep(SAMPLE_S)

    threading.Thread(target=sampler, daemon=True).start()
    ThreadingHTTPServer(listen, handler(go)).serve_forever()


def main() -> None:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description="Send each device to its next step")
    p.add_argument("--node", type=Path, default=Path("/etc/fml-ftx/node.json"))
    p.add_argument("--setup-mode", type=Path, default=Path("/etc/fml-ftx/setup-mode"))
    p.add_argument("--port", type=int, default=8092)
    p.add_argument("--memory", type=Path, default=Path("/var/lib/ftx-go/phones.json"))
    a = p.parse_args()
    serve(Go(a.node, a.setup_mode, memory=a.memory), ("127.0.0.1", a.port))


if __name__ == "__main__":
    main()
