"""One page for every device: work out its next step and send it there (B-34).

Runs on every node behind nginx. A phone that joins the Wi-Fi asks its maker's
address whether there is internet; dnsmasq answers with this node, so the phone
opens the welcome page by itself. Once the person has seen it, the same check is
answered as passed: without that an iPhone keeps using mobile data for web pages,
where the names of this network do not exist (Program Owner's phone, 2026-12-19).

The order of the steps: a node nobody has set up goes to setup; a node that
cannot reach the TAK host, or whose TAK server is down, shows its status; a phone
with a TAK connection goes to the browser map; every other phone goes to the join
page. An address is not an identity: it only chooses a page, and no page here
holds a name, a password or a connection file.
"""

from __future__ import annotations

import argparse
import html
import json
import socket
import struct
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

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
    ) -> None:
        """Set up; sample() is called on a timer by serve()."""
        self.node_path, self.setup_mode = node, setup_mode
        self.read_table, self.reach, self.clock = read_table, reach, clock
        self.seen: dict[str, float] = {}
        self.passed: dict[str, float] = {}
        self.listening = False
        self._lock = threading.Lock()

    def node(self) -> dict[str, Any]:
        """Return the node's settings as they are now: its role can change."""
        data: dict[str, Any] = json.loads(self.node_path.read_text())
        return data

    def sample(self) -> None:
        """Note which addresses have a TAK connection."""
        listening, peers = connections(self.read_table())
        now = self.clock()
        with self._lock:
            kept = {a: t for a, t in self.seen.items() if now - t < KNOWN_S}
            self.seen = {**kept, **dict.fromkeys(peers, now)}
            self.listening = listening

    def let_through(self, address: str) -> None:
        """Answer this phone's internet check as passed from now on."""
        now = self.clock()
        with self._lock:
            kept = {a: t for a, t in self.passed.items() if now - t < PASSED_S}
            self.passed = {**kept, address: now}

    def is_through(self, address: str) -> bool:
        """Whether this phone has seen the welcome page."""
        with self._lock:
            at = self.passed.get(address)
        return at is not None and self.clock() - at < PASSED_S

    def target(self, address: str) -> str:
        """Return the page the device at this address needs next."""
        node = self.node()
        ots = f"ots.{node['domain']}"
        if self.setup_mode.exists():
            return f"https://{ots}/setup/"
        if node["role"] != "authority" and node["address"] != node["authority"]:
            # Only the host sees TAK connections. It sees the phone's own
            # address too, so it decides.
            if self.reach(node["authority"]):
                return f"http://{ots}/"
            return "/index.html"
        self.sample()
        if not self.listening:
            return "/index.html"
        with self._lock:
            at = self.seen.get(address)
        if at is None:
            return "/join.html"
        if self.clock() - at < RECENT_S:
            return f"https://{ots}/map?participant=1"
        return "/join.html#reconnect"


SETUP_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Set up this MULE</title></head>
<body style="font-family:system-ui,sans-serif;margin:1.5rem;line-height:1.5">
<h1>This MULE is not set up yet</h1>
<p>If you are the administrator, open your browser (Safari or Chrome) and go to:</p>
<p><b>https://{ots}/setup/</b></p>
<p>If you are a participant, wait for the administrator.</p>
</body></html>
"""


def handler(go: Go) -> type[BaseHTTPRequestHandler]:
    """Build the request handler around one Go."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(
            self, status: int, body: bytes = b"", location: str | None = None
        ) -> None:
            self.send_response(status)
            # A remembered answer would send the next person to an old step.
            self.send_header("Cache-Control", "no-store")
            if location:
                self.send_header("Location", location)
            if status != 204:
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self) -> None:
            """Answer a phone's internet check, or send it to its page."""
            address = self.headers.get("X-Real-IP", "")
            path = self.path.split("?")[0]
            domain = go.node()["domain"]
            if path.startswith("/check/"):
                if not go.is_through(address):
                    self._reply(302, location=f"http://go.{domain}/welcome")
                elif path.startswith(f"/check/{APPLE_HOST}/"):
                    self._reply(200, APPLE_PASS)
                else:
                    self._reply(204)
            elif path == "/welcome":
                # An iPhone leaves the Wi-Fi if its window is closed before the
                # check passes, so it passes as soon as the page is shown. An
                # Android phone closes the window then, so it gets a button.
                if "iPhone" in self.headers.get("User-Agent", ""):
                    go.let_through(address)
                if go.setup_mode.exists():
                    go.let_through(address)
                    page = SETUP_PAGE.format(ots=html.escape(f"ots.{domain}"))
                    self._reply(200, page.encode())
                else:
                    self._reply(302, location="/join.html")
            elif path == "/stay":
                go.let_through(address)
                self._reply(302, location="/join.html")
            else:
                self._reply(302, location=go.target(address))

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
    a = p.parse_args()
    serve(Go(a.node, a.setup_mode), ("127.0.0.1", a.port))


if __name__ == "__main__":
    main()
