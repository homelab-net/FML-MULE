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
ORIGIN = "https://ots.ftx.lan"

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
        "not set up yet": ("/welcome", ftx_go.setup_mode_page("ots.ftx.lan").encode()),
        "joining not ready": ("/join.html", ftx_go.away_page().encode()),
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
    return json.dumps({"checked_at": now, "checks": checks}).encode()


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
