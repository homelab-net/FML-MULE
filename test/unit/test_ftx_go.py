"""Tests for os/ftx-2027-iec/ftx_go.py: which page each device gets (B-34)."""

from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
import ftx_look  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "ftx_go", ROOT / "os" / "ftx-2027-iec" / "ftx_go.py"
)
assert _spec is not None and _spec.loader is not None
g = importlib.util.module_from_spec(_spec)
sys.modules["ftx_go"] = g
_spec.loader.exec_module(g)

HEAD = "  sl  local_address rem_address   st\n"
LISTENING = "   0: 00000000:1F99 00000000:0000 0A\n"
PHONE = "10.77.1.50"
#: 10.77.1.50 as a little-endian machine prints it.
CONNECTED = "   1: 01004D0A:1F99 32014D0A:D431 01\n"
JOIN, STATUS = "https://ots.ftx.lan/join.html", "/index.html"
MAP = "https://ots.ftx.lan/map?participant=1"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"
ANDROID = "Mozilla/5.0 (Linux; Android 16)"

Ask = Callable[..., tuple[int, str, bytes]]


class Bench:
    """A Go with a pretend node, connection table and clock."""

    def __init__(self, tmp: Path, role: str = "authority") -> None:
        """Start with the TAK server up and nobody connected."""
        self.now, self.table, self.up = 1000.0, HEAD + LISTENING, True
        self.marker, self.host_list = tmp / "setup-mode", set[str]()
        node = tmp / "node.json"
        address = "10.77.0.1" if role == "authority" else "10.77.0.2"
        node.write_text(
            json.dumps(
                {
                    "role": role,
                    "address": address,
                    "authority": "10.77.0.1",
                    "domain": "ftx.lan",
                }
            )
        )
        self.go = g.Go(
            node,
            self.marker,
            lambda: self.table,
            lambda _a: self.up,
            lambda: self.now,
            tmp / "phones.json",
            lambda _host, phone: phone in self.host_list,
            seen_log=tmp / "ftx-seen.log",
        )


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


@pytest.mark.skipif(sys.byteorder != "little", reason="the table is little-endian")
def test_connections_reads_only_the_tak_port() -> None:
    other = "   2: 01004D0A:01BB 33014D0A:D431 01\n"
    closing = "   3: 01004D0A:1F99 34014D0A:D431 06\n"
    table = HEAD + LISTENING + CONNECTED + other + closing
    assert g.connections(table) == (True, {PHONE})
    assert g.connections(HEAD) == (False, set())


def test_each_state_has_its_page(bench: Bench) -> None:
    go = bench.go
    assert go.target(PHONE) == JOIN  # never on TAK
    bench.table += CONNECTED
    assert go.target(PHONE) == MAP
    assert go.target("10.77.1.51") == JOIN  # someone else's connection
    bench.table = HEAD + LISTENING
    bench.now += g.RECENT_S - 1
    assert go.target(PHONE) == MAP  # the app is only paused
    bench.now += 2
    assert go.target(PHONE) == f"{JOIN}#reconnect"
    bench.now += g.KNOWN_S
    assert go.target(PHONE) == JOIN
    bench.table = HEAD
    assert go.target(PHONE) == STATUS  # the TAK server is down
    bench.marker.touch()
    assert go.target(PHONE) == "https://ots.ftx.lan/setup/"


def test_a_client_node_lets_the_host_decide(tmp_path: Path) -> None:
    bench = Bench(tmp_path, "access")
    assert bench.go.target(PHONE) == "http://ots.ftx.lan/"
    assert bench.go.target(PHONE, "join.html") == "http://ots.ftx.lan/join.html"
    bench.up = False
    assert bench.go.target(PHONE) == STATUS
    assert bench.go.target(PHONE, "join.html") == STATUS


@pytest.fixture
def ask(bench: Bench) -> Iterator[Ask]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), g.handler(bench.go))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def get(path: str, agent: str, address: str = PHONE) -> tuple[int, str, bytes]:
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        c.request("GET", path, headers={"User-Agent": agent, "X-Real-IP": address})
        r = c.getresponse()
        assert r.getheader("Cache-Control") == "no-store"
        return r.status, r.getheader("Location") or "", r.read()

    yield get
    server.shutdown()
    server.server_close()


APPLE = "/check/captive.apple.com/hotspot-detect.html"
GOOGLE = "/check/connectivitycheck.gstatic.com/generate_204"


def test_an_iphone_passes_once_the_page_was_shown(ask: Ask) -> None:
    assert ask(APPLE, "CaptiveNetworkSupport")[:2] == (302, "http://10.77.0.1/welcome")
    status, _, body = ask("/welcome", IPHONE)
    # That window cannot open https with this certificate: it only says where to go.
    assert status == 200 and b"<b>mule.local</b>" in body and b"<b>Done</b>" in body
    assert b"<b>go.ftx.lan</b>" in body and b"<nav" not in body
    assert b"href" not in body
    status, _, body = ask(APPLE, "CaptiveNetworkSupport")
    assert status == 200 and b"<TITLE>Success</TITLE>" in body
    # Another phone still gets the page.
    assert ask(APPLE, "CaptiveNetworkSupport", "10.77.1.51")[0] == 302


def test_one_visit_counts_on_every_node_and_after_a_restart(
    ask: Ask, bench: Bench, tmp_path: Path
) -> None:
    """BB-62: each node kept its own list, and a restart emptied it."""
    ask("/welcome", IPHONE)
    bench.table += CONNECTED
    bench.go.sample()
    assert ask(f"/through/{PHONE}", "")[0] == 204
    assert ask("/through/10.77.1.51", "")[0] == 404
    assert ask("/through/not-an-address", "")[0] == 404
    # The time since start begins again; what is kept is how long ago it was.
    again = Bench(tmp_path)
    again.now = 5.0
    again.go.passed, again.go.seen = {}, {}
    again.go._recall()
    assert again.go.is_through(PHONE) and not again.go.is_through("10.77.1.51")
    assert again.go.target(PHONE) == MAP


def test_another_node_asks_the_host_and_sends_phones_there(tmp_path: Path) -> None:
    bench = Bench(tmp_path, "access")
    assert bench.go.welcome() == "http://10.77.0.1/welcome"
    assert not bench.go.is_through(PHONE)
    bench.host_list.add(PHONE)
    assert bench.go.is_through(PHONE)
    bench.host_list.clear()  # known here from now on, so the host may be away
    bench.up = False
    assert bench.go.is_through(PHONE)
    assert bench.go.welcome() == "http://10.77.0.2/welcome"


def test_a_damaged_list_does_not_stop_the_page(tmp_path: Path) -> None:
    (tmp_path / "phones.json").write_text("[1]")
    assert not Bench(tmp_path).go.is_through(PHONE)


def test_an_android_phone_keeps_the_page_until_it_asks(ask: Ask, bench: Bench) -> None:
    status, _, body = ask("/welcome", ANDROID)
    assert status == 200 and b'href="/stay"' in body and b"go.ftx.lan" in body
    assert ask(GOOGLE, ANDROID)[0] == 302
    status, _, body = ask("/stay", ANDROID)
    assert status == 200 and b"now keeps this Wi-Fi" in body and b"go.ftx.lan" in body
    assert ask(GOOGLE, ANDROID)[0] == 204
    bench.now += g.PASSED_S
    assert ask(GOOGLE, ANDROID)[0] == 302


def test_setup_mode_tells_the_address_and_lets_the_phone_through(
    ask: Ask, bench: Bench
) -> None:
    bench.marker.touch()
    status, _, body = ask("/welcome", ANDROID)
    assert status == 200 and b"https://mule.local/setup/" in body
    assert b"https://ots.ftx.lan/setup/" in body  # should that name not open
    assert ask(GOOGLE, ANDROID)[0] == 204


def test_the_start_page_says_what_is_next_and_sends_nobody_on(
    ask: Ask, bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """mule.local opens it, for everyone (Program Owner, 2027-01-01)."""
    seen = {"server": True, "tak": "never"}
    monkeypatch.setattr(bench.go, "phone", lambda _address: dict(seen))

    def home() -> str:
        status, to, body = ask("/home", IPHONE)
        assert status == 200 and not to
        page = body.decode()
        assert "does <b>not</b> replace your radio or 911" in page
        for path, name in ftx_look.MENU:
            assert page.count(f'<a href="{path}">{name}</a>') == 2  # menu and list
        return page.split("Everything on this MULE")[0]

    assert 'class=button href="/join.html"' in home()
    for tak, said in (
        ("on", "is on TAK"),
        ("recent", "is on TAK"),
        ("before", "joined"),
    ):
        seen["tak"] = tak
        assert 'class=button href="/map?participant=1"' in home() and said in home()
    seen["server"] = False
    assert "TAK is not answering" in home() and "Try again" in home()
    assert "Use your voice radio until then." in home()


def test_the_common_page_redirects(ask: Ask, bench: Bench) -> None:
    assert ask("/", IPHONE)[:2] == (302, JOIN)
    bench.table += CONNECTED
    # BB-131: on TAK, the map is offered, and joining is still one tap away.
    status, _, body = ask("/", IPHONE)
    assert status == 200 and f'href="{MAP}"'.encode() in body
    assert f'href="{JOIN}"'.encode() in body


def test_the_old_join_address_leads_to_the_secure_one(ask: Ask, bench: Bench) -> None:
    """Printed QR codes hold it. Asking for the steps gets them, on TAK or not."""
    bench.table += CONNECTED
    assert ask("/join.html", IPHONE)[:2] == (302, JOIN)
    assert ask("/stay/join", ANDROID)[:2] == (302, "/join.html")
    assert ask(GOOGLE, ANDROID)[0] == 204
    bench.table = HEAD
    # Sent to the status page, whose link leads back here, a tap seemed to do nothing.
    status, _, body = ask("/join.html", IPHONE)
    assert status == 200 and b"You cannot join just now" in body


def test_a_phone_is_told_how_far_it_has_come(
    ask: Ask, bench: Bench, tmp_path: Path
) -> None:
    def told(address: str = PHONE) -> dict[str, object]:
        status, _, body = ask("/phone", IPHONE, address)
        assert status == 200
        found: dict[str, object] = json.loads(body)
        return found

    bench.go.positions = tmp_path / "phones"
    bench.go.positions.mkdir()
    nothing = {"map": False, "layers": False}
    assert told() == {"server": True, "tak": "never", "position": False} | nothing
    bench.table += CONNECTED
    assert told() == {"server": True, "tak": "on", "position": False} | nothing
    (bench.go.positions / PHONE).write_text("uid-1")
    assert told()["position"] is False  # known, but it has not said where it is
    (bench.go.positions / f"{PHONE}{g.FIX}").touch()
    assert told() == {"server": True, "tak": "on", "position": True} | nothing
    # Another phone learns nothing about this one.
    assert told("10.77.1.51")["tak"] == "never"
    # A made-up address must not become a path.
    assert told("../phones/" + PHONE)["position"] is False
    bench.table = HEAD + LISTENING
    bench.now += g.RECENT_S - 1
    # Perhaps only paused behind the browser: not "connected", nor lost.
    assert told() == {"server": True, "tak": "recent", "position": True} | nothing
    bench.now += 2
    assert told() == {"server": True, "tak": "before", "position": False} | nothing
    bench.table = HEAD
    assert told()["server"] is False


def test_the_map_and_layer_steps_are_seen_once_this_node_served_them(
    tmp_path: Path,
) -> None:
    """Part 2: the node checks what it can see, from nginx's ftx-seen log."""
    log = tmp_path / "ftx-seen.log"
    log.write_text(f"{PHONE} tiles\n")  # before this program started: not news
    bench = Bench(tmp_path)

    def phone(address: str = PHONE) -> tuple[object, object]:
        told = bench.go.phone(address)
        return told["map"], told["layers"]

    assert phone() == (False, False)
    with log.open("a") as f:
        f.write(f"{PHONE} tiles\n10.77.1.51 layers\nnot-an-address tiles\n")
        f.write(f"{PHONE} secrets\n{PHONE} lay")  # a line nginx is still writing
    assert phone() == (True, False)
    assert phone("10.77.1.51") == (False, True)
    assert phone("not-an-address") == (False, False)
    with log.open("a") as f:
        f.write("ers\n")
    assert phone() == (True, True)
    # A day later it is forgotten, as a connection is.
    bench.now += g.KNOWN_S + 1
    assert phone() == (False, False)


def test_a_rotated_seen_log_is_read_from_its_start(tmp_path: Path) -> None:
    log = tmp_path / "ftx-seen.log"
    log.write_text("10.77.1.9 tiles\n" * 50)
    bench = Bench(tmp_path)
    bench.go.sample()
    log.rename(tmp_path / "ftx-seen.log.1")  # logrotate, then nginx opens a new one
    log.write_text(f"{PHONE} layers\n")
    assert bench.go.phone(PHONE)["layers"] is True
    # A log that was missing at the start is read whole once it is there.
    later = tmp_path / "later"
    later.mkdir()
    other = Bench(later)
    other.go.sample()
    (later / "ftx-seen.log").write_text(f"{PHONE} tiles\n")
    assert other.go.phone(PHONE)["map"] is True


def test_what_a_phone_fetched_is_kept_over_a_restart(tmp_path: Path) -> None:
    log = tmp_path / "ftx-seen.log"
    log.write_text("")
    bench = Bench(tmp_path)
    bench.go.sample()
    log.write_text(f"{PHONE} tiles\n")
    assert bench.go.phone(PHONE)["map"] is True
    again = Bench(tmp_path)
    assert again.go.phone(PHONE)["map"] is True
