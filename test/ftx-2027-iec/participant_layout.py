"""The pages a participant sees, on phone screens, in light and in dark.

setup_layout.py runs this beside the setup pages. Every page comes from the real
code or template with the example deployment. The browser is offline: an address of
the exercise is answered here, from what was rendered, so each page also runs its
own script. A page passes when nothing scrolls sideways, every control can be
tapped, all text can be read, and it has the shared look (ftx_look.py).
"""

from __future__ import annotations

import http
import json
import shutil
import subprocess
import sys
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from playwright.sync_api import Page, Route

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ftx_go  # noqa: E402
import ftx_join  # noqa: E402
import ftx_look  # noqa: E402
import ftx_person  # noqa: E402
import ftx_render  # noqa: E402
import ftx_setup as setup  # noqa: E402

EXAMPLES = ROOT / "os/ftx-2027-iec/examples"
WWW = "var/lib/fml-ftx/www"
ORIGIN = f"https://{ftx_look.WEB}"

#: WCAG 2.2 success criterion 1.4.3, Contrast (Minimum), level AA: "a contrast
#: ratio of at least 4.5:1", and for large text "at least 3:1". Large is "at least
#: 18 point or 14 point bold": 24 px, or 18.66 px in bold.
CONTRAST, CONTRAST_LARGE = 4.5, 3.0

#: The page tells the two kinds of phone apart by these.
AGENTS = {
    "iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)",
    "Android": "Mozilla/5.0 (Linux; Android 16)",
}
#: How far a phone has come, as ftx_go.py's /phone.json says it.
PHONES: dict[str, Any] = {
    "not connected": {"server": True, "tak": "never", "position": False},
    "no position": {"server": True, "tak": "on", "position": False},
    "connected": {"server": True, "tak": "on", "position": True},
    "server down": {"server": False, "tak": "never", "position": False},
    "a moment ago": {"server": True, "tak": "recent", "position": True},
    "came off": {"server": True, "tak": "before", "position": True},
    # The MULE answers with an error, and does not answer at all.
    "starting": http.HTTPStatus.BAD_GATEWAY,
    "silent": None,
}

#: What the signal line must say for each: Wi-Fi, TAK app, on the map.
LINES = {
    "not connected": ["done", "now", ""],
    "no position": ["done", "done", "now"],
    "connected": ["done", "done", "done"],
    "server down": ["done", "stop", ""],
    "a moment ago": ["done", "done", "done"],
    "came off": ["done", "now", ""],
    "starting": ["done", "", ""],
    "silent": ["", "", ""],
}

UNREADABLE = """([low, large]) => {
  const parts = c => (c.match(/[\\d.]+/g) || []).map(Number);
  const probe = document.createElement('i');
  probe.style.background = 'Canvas'; document.body.append(probe);
  const canvas = parts(getComputedStyle(probe).backgroundColor); probe.remove();
  const light = ([r, g, b]) => { const f = v => (v /= 255) <= .04045 ? v / 12.92 :
    ((v + .055) / 1.055) ** 2.4; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const behind = el => { for (; el; el = el.parentElement) {
    const c = parts(getComputedStyle(el).backgroundColor);
    if (c.length < 4 || c[3] === 1) return c; } return canvas; };
  const bad = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement, s = getComputedStyle(el);
    if (!walk.currentNode.data.trim() || !el.checkVisibility() ||
        ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(el.tagName)) continue;
    const ink = el instanceof SVGElement ? s.fill : s.color;
    const a = light(parts(ink)), b = light(behind(el));
    const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    const px = parseFloat(s.fontSize), bold = Number(s.fontWeight) >= 700;
    if (ratio < (px >= 24 || (bold && px >= 18.66) ? large : low))
      bad.push(`"${walk.currentNode.data.trim().slice(0, 40)}" ${ratio.toFixed(2)}`);
  }
  return bad; }"""


def check_readable(page: Page, where: str) -> None:
    """Check that every visible text stands out from what is behind it."""
    if bad := page.evaluate(UNREADABLE, [CONTRAST, CONTRAST_LARGE]):
        raise RuntimeError(f"{where}: hard to read: {bad}")


def check_look(page: Page, where: str, scheme: str) -> None:
    """Check the shared colours, and that the phone's dark setting is followed."""
    found = page.evaluate(
        "() => [getComputedStyle(document.documentElement).getPropertyValue('--bg'),"
        " getComputedStyle(document.body).backgroundColor, document.documentElement"
        ".lang, document.querySelectorAll('h1').length]"
    )
    shared, painted, language, headings = found
    red = int(painted.split("(")[1].split(",")[0])
    if not shared.strip() or (red < 0x80) != (scheme == "dark"):
        raise RuntimeError(f"{where}: not the shared look in {scheme}: {found}")
    if language != "en" or headings != 1:
        raise RuntimeError(f"{where}: needs its language and one title: {found}")


def check_line(page: Page, where: str, state: str) -> None:
    """Check that the signal line tells the truth, and that being in comes first."""
    page.wait_for_selector("#phone-check .checks")
    said = page.evaluate(
        "[...document.querySelectorAll('#trail li')].map(s => s.className)"
    )
    if said != LINES[state]:
        raise RuntimeError(f"{where}: the signal line says {said}")
    aloud = page.locator("#trail b").all_text_contents()
    unknown = "not yet" if isinstance(PHONES[state], dict) else "not known"
    if aloud != [f": {ftx_look.STATES[s] if s else unknown}" for s in LINES[state]]:
        raise RuntimeError(f"{where}: a screen reader hears {aloud}")
    arrived = page.locator("#trail + [role=status] > .arrived").count() == 1
    if arrived != (state == "connected"):
        raise RuntimeError(f"{where}: 'You are in' shown: {arrived}")


def rendered(root: Path) -> dict[str, bytes]:
    """Return the files the node serves, made from the example deployment."""
    out = root / "rendered"
    ftx_render.render(
        yaml.safe_load((EXAMPLES / "deployment.yml").read_text("utf-8")),
        yaml.safe_load((EXAMPLES / "nodes/mule-a.yml").read_text("utf-8")),
        {"WIFI_PSK": "example-only-passphrase"},
        out,
    )
    return {f"/{f.name}": f.read_bytes() for f in (out / WWW).iterdir() if f.is_file()}


def pages(files: dict[str, bytes]) -> dict[str, tuple[str, bytes]]:
    """Return every participant page by name: the address it has, and what it holds."""

    def welcome(first: str) -> bytes:
        return ftx_go.welcome_page("ftx.lan", first).encode()

    def file_page(agent: str) -> bytes:
        steps = ftx_person.steps("example", "example_name", agent, "example-word")
        return setup.page("Connect as example_name", steps)

    note = setup.problem("That is not the exercise code.")
    form = setup.card(ftx_join.form("once", "Rescue 12", "ABCD"))
    return {
        "welcome, iPhone": ("/welcome", welcome(ftx_go.CLOSE)),
        "welcome, Android": ("/welcome", welcome(ftx_go.STAY)),
        "welcome, kept": ("/stay", welcome(ftx_go.KEPT)),
        "not set up yet": (
            "/welcome",
            ftx_go.setup_mode_page(ftx_look.WEB, "ots.ftx.lan").encode(),
        ),
        "joining not ready": ("/join.html", ftx_go.away_page().encode()),
        "start page, new": ("/", ftx_go.home_page(server=True, tak="never").encode()),
        "start page, on TAK": ("/", ftx_go.home_page(server=True, tak="on").encode()),
        "start page, no TAK": (
            "/",
            ftx_go.home_page(server=False, tak="never").encode(),
        ),
        "on TAK already": ("/", ftx_go.choice_page("ots.ftx.lan").encode()),
        "join, iPhone": ("/join.html#iphone", files["/join.html"]),
        "join, Android": ("/join.html#android", files["/join.html"]),
        "back on TAK": ("/join.html#reconnect", files["/join.html"]),
        "sign up": (
            "/join/",
            setup.page(
                "Join the exercise", ftx_look.trail("done", "now", "") + note + form
            ),
        ),
        "file, iPhone": ("/file/example", file_page("iPhone")),
        "file, Android": ("/file/example", file_page("Android")),
        "file, computer": ("/file/example", file_page("Windows")),
        "file, unknown": ("/file/example", file_page("")),
        "already joined": (
            "/join/",
            setup.page(
                "You joined as example_name",
                ftx_person.joined("example_name", "/setup/file/example", "iPhone"),
            ),
        ),
        "node page": ("/index.html", files["/index.html"]),
        "out of range": ("/away.html", files["/away.html"]),
        "what you can do": ("/do.html", files["/do.html"]),
        "browser check": ("/browser-check.html", files["/browser-check.html"]),
    }


def status() -> bytes:
    """Return one node's checks, one of each state."""
    checks = [
        {"label": "TAK server", "state": "ok", "note": ""},
        {"label": "Link to the other node", "state": "bad", "note": "LoRa only"},
        {"label": "Clock", "state": "unknown", "note": "not set"},
    ]
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    extras = {"video": True, "voice": False, "recordings": True}
    return json.dumps({"checked_at": now, "checks": checks, "extras": extras}).encode()


def answer(files: dict[str, bytes], told: dict[str, Any]) -> Callable[[Route], None]:
    """Answer the exercise's addresses from what was rendered; fail anything else."""

    def reply(route: Route) -> None:
        at = urllib.parse.urlsplit(route.request.url)
        if at.path.endswith(".zip"):
            return route.fulfill(status=204)  # the download that starts by itself
        body = told.get(at.path, files.get(at.path))
        if at.netloc != urllib.parse.urlsplit(ORIGIN).netloc or body is None:
            return route.abort()
        if isinstance(body, int):
            return route.fulfill(status=body)
        if isinstance(body, dict):
            body = json.dumps(body)
        ends = {".js": "text/javascript", ".json": "application/json"}
        kind = ends.get(Path(at.path).suffix, "text/html; charset=utf-8")
        route.fulfill(status=200, body=body, content_type=kind)

    return reply


def visit(page: Page, address: str) -> None:
    """Open a page afresh and wait for what its own script fills in."""
    page.goto("about:blank")
    page.goto(ORIGIN + address, wait_until="load")
    for filled in ("#phone-check", "#status"):
        if page.locator(filled).count():
            page.wait_for_selector(f"{filled} :is(.checks, .ok)")


def open_page(page: Page, files: dict[str, bytes], name: str, state: str) -> None:
    """Show one page as the phone it is for would, this far along."""
    address, body = pages(files)[name]
    told = {
        address.partition("#")[0]: body,
        "/phone.json": PHONES[state],
        "/status.json": status(),
    }
    page.unroute_all()
    page.route("**/*", answer(files, told))
    if agent := next((AGENTS[a] for a in AGENTS if a in name), ""):
        page.context.new_cdp_session(page).send(
            "Emulation.setUserAgentOverride", {"userAgent": agent}
        )
    visit(page, address)
    if name.startswith(("file", "join,")):
        check_line(page, name, state)


def participant_pass(
    browser: Any,  # noqa: ANN401
    screens: list[tuple[str, dict[str, Any]]],
    root: Path,
    check_layout: Callable[[Page, str], None],
    shot: Callable[[Page, str], None] = lambda page, where: None,
) -> None:
    """Check every participant page, on every screen, in light and in dark."""
    files = rendered(root)
    for screen, options in screens:
        context = browser.new_context(**options)
        page = context.new_page()
        for name in pages(files):
            for state in PHONES if name.startswith("file") else ("connected",):
                open_page(page, files, name, state)
                for folded in (True, False):
                    if not folded:
                        page.evaluate(
                            "document.querySelectorAll('details')"
                            ".forEach(d => { d.open = true; })"
                        )
                    check_layout(page, f"{name}, {state}, on {screen}")
                    for scheme in ("light", "dark"):
                        page.emulate_media(color_scheme=scheme)
                        where = f"{name}, {state}, on {screen}, {scheme}"
                        if folded:
                            shot(page, where)
                        check_look(page, where, scheme)
                        check_readable(page, where)
        context.close()
        print(f"PASS  participant pages, light and dark, on {screen}")
    tak_map_pass(browser, [*screens, PC], check_layout, shot)


# --- The browser map's TAK-style parts (B-111 to B-114) --------------------------

FTX = ROOT / "os/ftx-2027-iec"
#: A computer's screen, beside the phones.
PC = ("PC", {"viewport": {"width": 1440, "height": 900}})
#: The setup page's switch is on, or off (the map as it was before B-111).
TAK_STATES = ("people", "card", "off")
#: What leaflet.css (1.9) does for the corners; the page check has no Leaflet.
LEAFLET = """body{margin:0}.leaflet-container{position:relative;overflow:hidden}
.leaflet-top,.leaflet-bottom{position:absolute;z-index:1000;pointer-events:none}
.leaflet-top{top:0}.leaflet-right{right:0}.leaflet-bottom{bottom:0}.leaflet-left{left:0}
.leaflet-control{position:relative;z-index:800;pointer-events:auto;float:left;clear:both}
.leaflet-right .leaflet-control{float:right}
.leaflet-top .leaflet-control{margin-top:10px}
.leaflet-bottom .leaflet-control{margin-bottom:10px}
.leaflet-left .leaflet-control{margin-left:10px}
.leaflet-right .leaflet-control{margin-right:10px}"""

#: Builds the parts with the map's own functions (patch-ots-map.mjs) and made-up people.
TAK_SCRIPT = """
// In a function: set_content reuses the page's window, so a second load of global
// consts would throw "already been declared" and stop the script.
(() => {
const state = document.body.dataset.state;
// Not "top": a page's global const may not reuse window.top, which is not configurable.
const topLeft = document.querySelector('.leaflet-top.leaflet-left');
const bottom = document.querySelector('.leaflet-bottom.leaflet-left');
const now = Date.now();
function control(tag, classes, parent) {
  const el = document.createElement(tag);
  el.className = 'leaflet-control leaflet-bar ' + classes;
  parent.append(el);
  return el;
}
function tool(name, label, open) {
  const details = control('details', 'ftx-tool ftx-' + name, bottom);
  const summary = document.createElement('summary');
  summary.textContent = label;
  const panel = document.createElement('div');
  panel.className = 'ftx-tool-panel';
  details.append(summary, panel);
  details.open = open;
  return panel;
}
const link = control('div', 'ftx-connection', topLeft);
link.dataset.connected = 'true';
link.textContent = 'Connected';
tool('chat', 'Chat', false);
tool('location', 'Share location', false);
if (state !== 'off') {
  const north = control('div', 'ftx-north', topLeft);
  north.setAttribute('role', 'img');
  north.setAttribute('aria-label', 'North is up');
  north.textContent = 'N';
  takSwitches(document.querySelector('.ftx-switches'), {});
  const centre = control('div', 'ftx-centre', bottom);
  centre.textContent = 'Centre ' + takLatLon(39.2001, -98.4);
  const own = control('div', 'ftx-own', bottom);
  own.setAttribute('role', 'group');
  own.setAttribute('aria-label', 'You');
  takOwnBox(own, 'ALPHA (web)', true,
    {latitude: 39.20105, longitude: -98.4019, accuracy: 8, speed: 0, heading: 45});
  const people = [
    {uid: 'b', callsign: 'BRAVO', team: 'Cyan', role: 'Team Lead',
     colour: takColour('Cyan'), stamp: now - 360000, connected: true},
    {uid: 'c', callsign: 'CHARLIE', team: 'Dark Green', role: '',
     colour: takColour('Dark Green'), stamp: now, connected: false},
  ];
  const list = document.createElement('ul');
  list.className = 'ftx-people-list';
  tool('people', 'People', state === 'people').append(list);
  takPeople(list, people, now);
  const card = control('div', 'ftx-card', bottom);
  card.hidden = state !== 'card';
  takCard(card, people[0], now, true);
} else {
  document.querySelector('.ftx-switches').remove();
}
})();
"""


def tak_source() -> str:
    """Return the TAK-style map's functions as the browser map has them, as JS."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("the TAK-style check needs Node.js for patch-ots-map.mjs")
    module = json.dumps((FTX / "patch-ots-map.mjs").as_uri())
    # Node.js, found on PATH, and a fixed script naming this repository's own file.
    return subprocess.run(  # noqa: S603
        [node, "--input-type=module", "-e",
         f"import {{takBrowserSource}} from {module};"
         " process.stdout.write(takBrowserSource);"],
        capture_output=True, text=True, check=True, timeout=60,
    ).stdout  # fmt: skip


def tak_page(state: str, source: str) -> str:
    """Return the participant map's corners, with the TAK-style parts or without."""
    css = (FTX / "ftx-participant.css").read_text("utf-8")
    on = "" if state == "off" else " ftx-tak-map"
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width, initial-scale=1">'
        f"<title>Map</title><style>{LEAFLET}</style><style>{css}</style></head>"
        f'<body class="ftx-participant-map ftx-can-chat ftx-can-check-in{on}"'
        f" data-state={state}><div class=ftx-map-paper>"
        '<div class=leaflet-container style="height:100dvh">'
        "<div class='leaflet-top leaflet-left'></div>"
        "<div class='leaflet-top leaflet-right'><div class='leaflet-control"
        " leaflet-control-layers leaflet-control-layers-expanded'>"
        "<section class=leaflet-control-layers-list><label><span>Local map"
        "</span></label>"
        "<fieldset class=ftx-switches></fieldset></section></div></div>"
        "<div class='leaflet-bottom leaflet-left'></div></div></div>"
        f"<script>{source}\n{TAK_SCRIPT}</script></body></html>"
    )


def tak_map_pass(
    browser: Any,  # noqa: ANN401
    screens: list[tuple[str, dict[str, Any]]],
    check_layout: Callable[[Page, str], None],
    shot: Callable[[Page, str], None] = lambda page, where: None,
) -> None:
    """Check the TAK-style parts on every screen, in light and in dark, on and off.

    On, the map is dark whatever the phone says (B-111). Off, it follows the phone, as
    before, and none of the parts is there.
    """
    source = tak_source()
    dark = ftx_look_dark_bg()
    for screen, options in screens:
        context = browser.new_context(**options)
        page = context.new_page()
        for state in TAK_STATES:
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                page.set_content(tak_page(state, source))
                where = f"browser map, TAK-style {state}, on {screen}, {scheme}"
                parts = page.locator(".ftx-own, .ftx-north, .ftx-people, .ftx-switches")
                if (parts.count() == 0) != (state == "off"):
                    raise RuntimeError(f"{where}: the TAK-style parts: {parts.count()}")
                bg = page.evaluate(
                    "getComputedStyle(document.body).getPropertyValue('--bg').trim()"
                )
                if (bg == dark) != (state != "off" or scheme == "dark"):
                    raise RuntimeError(f"{where}: the map's colours are {bg}")
                shot(page, where)
                check_layout(page, where)
                check_readable(page, where)
        context.close()
        print(f"PASS  browser map, TAK-style on and off, light and dark, on {screen}")


def ftx_look_dark_bg() -> str:
    """Return the dark background the participant pages share (ftx-participant.css)."""
    css = (FTX / "ftx-participant.css").read_text("utf-8")
    dark = css.split("@media (prefers-color-scheme: dark)", 1)[1]
    return dark.split("--bg:", 1)[1].split(";", 1)[0].strip()
