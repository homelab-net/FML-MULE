"""Tests for joining with the exercise code (os/ftx-2027-iec/ftx_join.py)."""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import re
import sys
import threading
import urllib.parse
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_setup_join", ROOT / "os" / "ftx-2027-iec" / "ftx_setup.py"
)
assert _spec is not None and _spec.loader is not None
su = importlib.util.module_from_spec(_spec)
sys.modules["ftx_setup_join"] = su
_spec.loader.exec_module(su)
FORM = {"callsign": "Rescue 12", "notice": "yes", "once": "a-form"}


class Server:
    """OpenTAKServer's accounts, in memory."""

    def __init__(self) -> None:
        """Start with one person."""
        self.users = {"ann"}

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
        """Answer the sign-in, add and delete calls."""
        if path == "/api/user/add":
            if body["username"] in self.users:
                return 400, {"error": "User already exists"}
            self.users.add(body["username"])
        elif path == "/api/user/delete":
            self.users.discard(body["username"])
        return 200, {}

    base = ""

    @property
    def opener(self) -> Server:
        """Stand in for urllib's opener too."""
        return self

    def open(self, _url: str, timeout: float = 10) -> io.BytesIO:
        """Serve the list of accounts."""
        rows = [{"username": n, "active": True} for n in ("administrator", *self.users)]
        return io.BytesIO(json.dumps(rows).encode())


@pytest.fixture
def node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    conf = tmp_path / "conf"
    for d in (conf, tmp_path / "maps", tmp_path / "setup" / "st"):
        d.mkdir(parents=True)
    (conf / "node.json").write_text(json.dumps({"domain": "ftx.lan"}))
    api, made = Server(), SimpleNamespace(broken=False, count=0)

    def files(_api: object, name: str, host: str) -> dict[str, bytes]:
        made.count += 1
        if made.broken:
            raise su.ftx_person.PersonError("HTTP 500")
        return {"iphone": f"{name}@{host}".encode(), "android": b"android"}

    monkeypatch.setattr(su.ftx_person, "connection_files", files)
    wiz = su.Wizard(
        su.Gate(lambda _pw: True),
        ModuleType("mb"),
        tmp_path / "setup" / "st",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=lambda: api,
        online=lambda: False,
        request=[].append,
        conf=conf,
    )
    srv = su.http.server.ThreadingHTTPServer(("127.0.0.1", 0), su.make_handler(wiz))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield SimpleNamespace(
        wiz=wiz, api=api, made=made, port=srv.server_address[1], conf=conf
    )
    srv.shutdown()


def ask(
    node: SimpleNamespace,
    method: str,
    path: str,
    form: dict[str, str] | None = None,
    agent: str = "",
) -> tuple[int, str, str]:
    """Return (status, where it sends the phone, page)."""
    c = http.client.HTTPConnection("127.0.0.1", node.port, timeout=5)
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": agent,
    }
    c.request(method, path, urllib.parse.urlencode(form or {}), headers)
    r = c.getresponse()
    return r.status, r.getheader("Location") or "", r.read().decode()


def test_joining_is_off_until_the_administrator_turns_it_on(
    node: SimpleNamespace,
) -> None:
    for method in ("GET", "POST"):
        status, _, page = ask(node, method, "/join/", {**FORM, "code": ""})
        assert status == 410 and "<form" not in page
    node.wiz.sign_up.turn_on()
    assert ask(node, "GET", "/join/")[0] == 200
    (node.conf / su.SETUP_MARKER).write_text("")
    assert ask(node, "GET", "/join/")[0] == 410  # no accounts exist yet
    (node.conf / su.SETUP_MARKER).unlink()
    node.wiz.sign_up.turn_off()
    assert ask(node, "POST", "/join/", FORM)[0] == 410
    assert node.api.users == {"ann"}


def test_a_person_joins_with_a_callsign_and_the_code(node: SimpleNamespace) -> None:
    code = node.wiz.sign_up.turn_on()
    typed = f" {code[:4].lower()} {code[4:]}"
    status, link, _ = ask(node, "POST", "/join/", {**FORM, "code": typed})
    assert status == 303 and link.startswith("/setup/file/")
    assert "rescue_12" in node.api.users
    status, _, page = ask(node, "GET", link, agent="Mozilla/5.0 (iPhone) Safari/604")
    assert status == 200 and "iphone.zip" in page.split("<details>")[0]
    assert "android.zip" not in page.split("<details>")[0]
    assert "location.href" in page and "id=map-password" in page
    assert ask(node, "GET", link + "/iphone.zip")[2] == "rescue_12@ots.ftx.lan"


def test_a_second_tap_gets_the_same_link(node: SimpleNamespace) -> None:
    form = {**FORM, "code": node.wiz.sign_up.turn_on()}
    assert ask(node, "POST", "/join/", form)[1] == ask(node, "POST", "/join/", form)[1]
    assert node.made.count == 1


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"code": "AAAA-AAAA"}, "code is not right"),
        ({"code": ""}, "code is not right"),
        ({"notice": ""}, "Tick the box"),
        ({"callsign": "Ann"}, "is taken"),
        ({"callsign": "administrator"}, "reserved"),
        ({"callsign": "GW mule"}, "reserved"),
        ({"callsign": " "}, "Type one callsign"),
        ({"callsign": "<b>"}, "letters, digits"),
        ({"callsign": "two\nnames"}, None),
    ],
)
def test_what_is_refused_and_why(
    node: SimpleNamespace, change: dict[str, str], says: str | None
) -> None:
    form = {**FORM, "code": node.wiz.sign_up.turn_on(), **change}
    status, _, page = ask(node, "POST", "/join/", form)
    if says is None:
        assert status == 303 and "two_names" in node.api.users
        return
    assert status == 400 and says in page and node.api.users == {"ann"}
    assert "<b>" not in page.split("<form")[1]
    # What was typed is still there, so it is corrected and not typed again.
    assert f'value="{su.html.escape(form["code"])}"' in page


def test_a_failed_file_frees_the_callsign(node: SimpleNamespace) -> None:
    form = {**FORM, "code": node.wiz.sign_up.turn_on()}
    node.made.broken = True
    status, _, page = ask(node, "POST", "/join/", form)
    assert status == 400 and "try again" in page and node.api.users == {"ann"}
    node.made.broken = False
    assert ask(node, "POST", "/join/", form)[0] == 303


def test_guessing_is_limited(node: SimpleNamespace) -> None:
    good = node.wiz.sign_up.turn_on()
    for _ in range(su.ftx_join.ATTEMPTS):
        assert ask(node, "POST", "/join/", {**FORM, "code": "AAAAAAAA"})[0] == 400
    assert ask(node, "POST", "/join/", {**FORM, "code": good})[0] == 429


def test_the_code_is_kept_and_a_new_one_replaces_it(node: SimpleNamespace) -> None:
    first = node.wiz.sign_up.turn_on()
    kept = su.ftx_join.SignUp(node.wiz.sign_up.path)
    assert kept.accepts(first)
    second = kept.turn_on()
    assert not node.wiz.sign_up.accepts(first) and node.wiz.sign_up.accepts(second)
    kept.path.write_text("damaged")
    assert kept.code() is None and not kept.accepts("")


def test_the_qr_address_fills_in_the_code_safely(node: SimpleNamespace) -> None:
    node.wiz.sign_up.turn_on()
    page = ask(node, "GET", '/join/?code="><script>x')[2]
    assert "<script>x" not in page
    assert 'value="ABCDEFGH"' in ask(node, "GET", "/join/?code=ABCDEFGH")[2]


def test_only_the_administrator_turns_it_on(node: SimpleNamespace) -> None:
    ask(node, "POST", "/setup/signup", {"set": "on"})
    assert node.wiz.sign_up.code() is None
    panel = su.ftx_join.panel("token", "ABCDEFGH", None)
    assert re.search(r"id=exercise-code>ABCD-EFGH<", panel)
