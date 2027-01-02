"""Tests for joining with the exercise code (os/ftx-2027-iec/ftx_join.py)."""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import re
import shutil
import subprocess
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
    panel = su.ftx_join.panel("token", "ABCDEFGH")
    assert re.search(r"id=exercise-code>ABCD-EFGH<", panel)


def test_the_wifi_code_is_read_back_exactly() -> None:
    """The five characters that end or split a field are escaped (BB-78)."""
    text = su.ftx_join.wifi_text("A;B", 'p:a,s"s\\w')
    assert text == 'WIFI:T:WPA;S:A\\;B;P:p\\:a\\,s\\"s\\\\w;;'


def test_the_administrator_can_show_everything_a_person_needs(
    node: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    (node.conf / "deployment.yml").write_text("wifi:\n  ssid: Winter <FTX>\n")
    (node.conf / "join-secrets.env").write_text("MESH_SAE=no\nWIFI_PSK=let me&in\n")
    drawn: list[str] = []
    monkeypatch.setattr(su, "qr_svg", lambda text: drawn.append(text) or "<svg/>")
    page = ask(node, "GET", "/setup/invite")[2]
    assert "let me" not in page and not drawn  # not signed in
    code = node.wiz.sign_up.turn_on()
    page = node.wiz.invite_page().decode()
    assert "let me&amp;in" in page and "Winter &lt;FTX&gt;" in page
    assert su.ftx_join.shown(code) in page and "MESH" not in page
    assert drawn == [
        "WIFI:T:WPA;S:Winter <FTX>;P:let me&in;;",
        f"https://mule.local/join/#code={code}",
    ]
    # The host is down, or the QR code will not scan: another way in, and one warning.
    assert "go to <b>mule.local</b>" in page and "warns <b>once</b>" in page
    assert "<b>http://go.ftx.lan</b>" in page  # for a phone that cannot open it
    node.wiz.sign_up.turn_off()
    (node.conf / "join-secrets.env").unlink()
    page = node.wiz.invite_page().decode()
    assert code not in page and "cannot read the Wi-Fi password" in page


def _run_page(
    page: str, answers: list[int], stored: dict[str, str], logout: int = 200
) -> dict[str, Any]:
    """Run the person's page's own scripts against a stand-in for the TAK server."""
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    shown = {
        i: su.html.unescape(re.search(rf"id={i}>([^<]*)<", page)[1])
        for i in ("map-user", "map-password")
    }
    program = """
const [scripts, shown, answers, stored, out] = JSON.parse(process.argv[1]);
const els = {}, calls = [], loads = [], store = (o) => ({
  getItem: (k) => (k in o ? o[k] : null), setItem: (k, v) => { o[k] = String(v); },
  removeItem: (k) => { delete o[k]; }});
globalThis.window = globalThis;
globalThis.document = {getElementById: (i) => (els[i] ??= {textContent: shown[i] ?? "",
  hidden: true, open: false})};
globalThis.localStorage = store(stored); globalThis.sessionStorage = store({});
globalThis.location = {set href(v) { calls.push("GO " + v); }};
globalThis.addEventListener = (_, f) => loads.push(f);
globalThis.fetch = async (path, o) => {
  await new Promise((r) => setTimeout(r, 20)); calls.push(path + " " + o.body);
  const s = path.endsWith("logout") ? out : answers.shift();
  return {ok: s < 300, status: s};};
for (const s of scripts) (0, eval)(s);
loads.forEach((f) => f());
setTimeout(() => { console.log(JSON.stringify({calls, stored,
  said: els["map-state"]?.textContent,
  open: els["map-open"]?.hidden === false, manual: els["map-manual"]?.open === true}));
  process.exit(0); }, 300);
"""
    given = json.dumps([scripts, shown, answers, stored, logout])
    out = subprocess.run(  # noqa: S603 (our own page)
        [str(shutil.which("node")), "-e", program, given],
        capture_output=True,
        text=True,
        check=True,
    )
    return dict(json.loads(out.stdout))


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_joining_signs_the_browser_in_to_the_map(node: SimpleNamespace) -> None:
    """BB-79: the same phone was asked for a password it had only just been shown."""
    code = node.wiz.sign_up.turn_on()
    link = ask(node, "POST", "/join/", {**FORM, "code": code})[1]
    page = ask(node, "GET", link, agent="iPhone")[2]
    assert 'href="/map?participant=1"' in page
    got = _run_page(page, [200], {})
    who = json.loads(got["calls"][0].removeprefix("/api/login "))
    assert who["username"] == "rescue_12" and who["password"] and who["remember"]
    # The file is fetched only after it, or leaving the page could cut it off.
    assert got["calls"][1].startswith("GO ") and got["calls"][1].endswith("iphone.zip")
    assert got["stored"] == {"loggedIn": "true", "username": "rescue_12"}
    assert got["open"] and not got["manual"]
    # Someone else was signed in here: they are signed out first.
    got = _run_page(page, [400, 200], {"loggedIn": "true", "username": "ann"})
    assert got["calls"][1].startswith("/api/logout")
    assert got["stored"]["username"] == "rescue_12"
    # It did not work: say so, show the password, and still hand over the file.
    got = _run_page(page, [500, 500], {})
    assert got["manual"] and not got["open"] and "loggedIn" not in got["stored"]
    assert got["calls"][-1].endswith("iphone.zip")
    # The person before must not stay named on a map this person then opens.
    ann = {"loggedIn": "true", "username": "ann"}
    got = _run_page(page, [400, 500], dict(ann))
    assert got["manual"] and not got["open"] and got["stored"] == {}
    # They could not be signed out: say so, and do not try to sign in over them.
    got = _run_page(page, [400, 200], dict(ann), logout=500)
    assert got["manual"] and not got["open"] and got["stored"] == ann
    assert "Someone else is still signed in" in got["said"]
    assert sum(c.startswith("/api/login") for c in got["calls"]) == 1
    # The server was only restarting: nobody else is signed in, so do not say so.
    got = _run_page(page, [502], {}, logout=502)
    assert got["manual"] and not got["open"] and "Someone" not in got["said"]
    got = _run_page(page, [], {"administrator": "true", "username": "administrator"})
    assert len(got["calls"]) == 1 and got["stored"]["username"] == "administrator"


def test_only_the_persons_page_may_call_the_server(node: SimpleNamespace) -> None:
    code = node.wiz.sign_up.turn_on()
    link = ask(node, "POST", "/join/", {**FORM, "code": code})[1]
    for path, may in ((link, True), ("/join/", False), ("/setup/", False)):
        c = http.client.HTTPConnection("127.0.0.1", node.port, timeout=5)
        c.request("GET", path)
        policy = c.getresponse().getheader("Content-Security-Policy") or ""
        assert ("connect-src 'self'" in policy) is may


def _get(node: SimpleNamespace, path: str, cookie: str = "") -> tuple[int, str, str]:
    """Return (status, the cookie it sets, page)."""
    c = http.client.HTTPConnection("127.0.0.1", node.port, timeout=5)
    c.request("GET", path, headers={"Cookie": cookie} if cookie else {})
    r = c.getresponse()
    return r.status, r.getheader("Set-Cookie") or "", r.read().decode()


def test_a_browser_that_joined_is_shown_who_not_an_empty_form(
    node: SimpleNamespace,
) -> None:
    """BB-132: going back to the join page offered the form again."""
    code = node.wiz.sign_up.turn_on()
    link = ask(node, "POST", "/join/", {**FORM, "code": code})[1]
    _, set_cookie, _ = _get(node, link)
    cookie = set_cookie.split(";")[0]
    assert cookie.startswith(su.ftx_person.JOINED_COOKIE + "=rescue_12/")
    assert all(a in set_cookie for a in ("Secure", "HttpOnly", "SameSite=Lax"))
    status, _, page = _get(node, "/join/", cookie)
    assert status == 200 and "You joined as rescue_12" in page
    assert "action=/join/" not in page and f'href="{link}"' in page
    assert "id=phone-check" in page and 'data-path="rescue_12"' in page
    # Someone else on this browser still can.
    status, _, page = _get(node, "/join/?again=1", cookie)
    assert status == 200 and "<form" in page
    # Once the link has ended, the page says so and still shows the checks.
    node.wiz.links.clock = lambda: 10.0**12
    page = _get(node, "/join/", cookie)[2]
    assert "Your link has ended" in page and link not in page
    assert "id=phone-check" in page


@pytest.mark.parametrize(
    "cookie",
    [
        "ftxjoined=<b>x</b>/tok",
        "ftxjoined=rescue_12",
        "other=rescue_12/tok",
        "ftxjoined=a/b/c",
    ],
)  # fmt: skip
def test_a_cookie_not_made_here_shows_the_form(
    node: SimpleNamespace, cookie: str
) -> None:
    node.wiz.sign_up.turn_on()
    status, _, page = _get(node, "/join/", cookie)
    assert status == 200 and "<form" in page and "You joined" not in page


def test_a_browser_that_joined_is_shown_who_while_joining_is_off(
    node: SimpleNamespace,
) -> None:
    """OpenTAKServer's sign-in leads here (nginx-ots.conf), joining on or off."""
    code = node.wiz.sign_up.turn_on()
    link = ask(node, "POST", "/join/", {**FORM, "code": code})[1]
    cookie = _get(node, link)[1].split(";")[0]
    node.wiz.sign_up.turn_off()
    status, _, page = _get(node, "/join/", cookie)
    assert status == 200 and "You joined as rescue_12" in page
    assert "Sign in to the map" in page and 'value="rescue_12"' in page
    assert _get(node, "/join/?again=1", cookie)[0] == 410
    assert _get(node, "/join/")[0] == 410


def _sign_in(page: str, status: int, stored: dict[str, str]) -> dict[str, Any]:
    """Run the joined page's map sign-in against a stand-in for the TAK server."""
    script = re.findall(r"<script>(.*?)</script>", page, re.S)[-1]
    program = """
const [script, status, stored] = JSON.parse(process.argv[1]);
const els = {}, calls = [], handlers = {};
const el = (i) => (els[i] ??= {value: i === "map-user" ? "rescue_12" : "pw",
  hidden: i === "map-open", textContent: "",
  addEventListener: (k, f) => { handlers[k] = f; }});
globalThis.document = {getElementById: el};
globalThis.localStorage = {getItem: (k) => (k in stored ? stored[k] : null),
  setItem: (k, v) => { stored[k] = String(v); }};
globalThis.fetch = async (path, o) => { calls.push(path + " " + o.body);
  return {ok: status < 300, status}; };
(0, eval)(script);
(async () => { if (handlers.submit) await handlers.submit({preventDefault() {}});
  console.log(JSON.stringify({calls, stored, said: el("map-state").textContent,
    open: !el("map-open").hidden, form: !el("map-sign-in").hidden})); })();
"""
    out = subprocess.run(  # noqa: S603 (our own page)
        [
            str(shutil.which("node")),
            "-e",
            program,
            json.dumps([script, status, stored]),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return dict(json.loads(out.stdout))


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_joined_page_signs_the_browser_in_to_the_map() -> None:
    page = su.ftx_person.joined("rescue_12", None)
    got = _sign_in(page, 200, {})
    sent = json.loads(got["calls"][0].removeprefix("/api/login "))
    assert sent["password"] == "pw"  # noqa: S105 (the stand-in's typed text)
    assert got["stored"] == {"loggedIn": "true", "username": "rescue_12"}
    assert got["open"] and not got["form"]
    got = _sign_in(page, 400, {})
    assert "did not work" in got["said"] and not got["open"] and got["stored"] == {}
    got = _sign_in(page, 502, {})
    assert "did not answer" in got["said"]


def test_a_synthetic_phone_follows_the_path_from_the_form_to_the_layers(
    node: SimpleNamespace, tmp_path: Path
) -> None:
    """Part 2's pass mark, in one process: the form, the four steps, what the MULE sees.

    The real setup page makes the account and the steps; ftx_go.py, on a pretend
    connection table and nginx's ftx-seen log, says what the phone has done.
    """
    spec = importlib.util.spec_from_file_location(
        "ftx_go", ROOT / "os" / "ftx-2027-iec" / "ftx_go.py"
    )
    assert spec is not None and spec.loader is not None
    go_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(go_module)
    code = node.wiz.sign_up.turn_on()
    link = ask(node, "POST", "/join/", {**FORM, "code": code})[1]
    page = ask(node, "GET", link, agent="iPhone")[2]
    steps = re.findall(r'class="card step" id=step-(\w+)', page)
    assert steps == ["connect", "map", "layers", "check"]
    (tmp_path / "node.json").write_text(
        json.dumps(
            {"role": "authority", "address": "10.77.0.1", "authority": "10.77.0.1",
             "domain": "ftx.lan"}
        )
    )  # fmt: skip
    seen = tmp_path / "ftx-seen.log"
    seen.write_text("")
    table = [
        "  sl  local_address rem_address   st\n   0: 00000000:1F99 00000000:0000 0A\n"
    ]
    go = go_module.Go(
        tmp_path / "node.json",
        tmp_path / "setup-mode",
        lambda: table[0],
        seen_log=seen,
        positions=tmp_path,
    )
    phone = "10.77.1.50"
    told = go.phone(phone)
    assert (told["tak"], told["map"], told["layers"]) == ("never", False, False)
    # 1. The app connects with the file (10.77.1.50 in /proc/net/tcp's own order).
    table[0] += "   1: 01004D0A:1F99 32014D0A:D431 01\n"
    (tmp_path / f"{phone}{go_module.FIX}").touch()
    # 2. and 3. It asks for the map, and the layer file is taken (nginx's lines).
    seen.write_text(f"{phone} tiles\n{phone} layers\n")
    told = go.phone(phone)
    assert told["tak"] == "on" and told["position"] and told["map"] and told["layers"]
    # 4. is the person's: the page asks them to say that someone answered.
    assert "Someone answered" in page


def test_the_notice_says_what_administrators_see_before_the_join_button() -> None:
    page = su.ftx_join.form("once")
    notice = page.index("Administrators can see where you are")
    assert notice < page.index("<button class=primary>Join")
    for part in ("text of private messages", "who you message", "30 days"):
        assert part in page
    # A file from the administrator skips that form: the steps say it too.
    assert su.ftx_join.ftx_look.NOTICE in su.ftx_person.steps("t", "someone")
