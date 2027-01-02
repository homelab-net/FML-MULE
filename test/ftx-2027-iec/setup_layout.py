"""Exercise the setup wizard on phone screens with synthetic data and Chromium.

Usage: python test/ftx-2027-iec/setup_layout.py in the browser test environment,
inside a network namespace with only loopback up (the CI job does this).

Two passes. The pages pass renders every setup page, filled the way a busy
exercise fills them, on emulated phones and a tablet, and checks for sideways
scrolling and for controls too small to tap. The served pass runs the real
page server and signs in through it, so the pages carry their real headers,
including the content security policy, and the area picker must still work
under it.
"""

from __future__ import annotations

import io
import json
import math
import re
import secrets
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import zxingcpp
from PIL import Image
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ftx_again  # noqa: E402
import ftx_callsign  # noqa: E402
import ftx_places  # noqa: E402
import ftx_points  # noqa: E402
import ftx_recordings  # noqa: E402
import ftx_setup as setup  # noqa: E402
import participant_layout  # noqa: E402

#: The screens checked: two common phones and a small one (Playwright's own
#: device descriptors: viewport, scale, touch and mobile layout), the
#: narrowest width a phone browser still uses, and a tablet.
DEVICES = ("iPhone SE", "Pixel 5", "iPhone 13")
EXTRA_WIDTHS = (320, 768)

#: WCAG 2.2 success criterion 2.5.8, Target Size (Minimum), level AA: "The
#: size of the target for pointer inputs is at least 24 by 24 CSS pixels".
#: Its "Inline" exception covers a link in a sentence, so links are not
#: measured; every button, field, list and summary is.
#: What a person can reach with a keyboard.
CONTROLS = "a[href], button, input:not([type=hidden]), select, textarea, summary"
MIN_TARGET_PX = 24
TARGETS = "button, select, summary, a.get, input:not([type=hidden]), textarea"

#: Made fresh each run, so nothing that looks like a credential is committed.
PASSWORD = secrets.token_urlsafe(12)


class FakeOts:
    """OpenTAKServer's login, user list and user add, for page content only."""

    def __init__(self, users: list[str]) -> None:
        """Hold synthetic accounts; every other one is blocked."""
        self.users = users
        self.opener = self
        self.base = ""

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
        """Accept the administrator login and any new user."""
        if path == "/api/login":
            return (200 if body.get("username") == "administrator" else 401), {}
        if path == "/api/user/add":
            return 200, {}
        return 404, {}

    def open(self, url: str, timeout: float = 10) -> io.BytesIO:
        """Serve /api/users/all."""
        rows = [{"username": "administrator", "active": True}]
        rows += [
            {"username": n, "active": i % 2 == 0} for i, n in enumerate(self.users)
        ]
        return io.BytesIO(json.dumps(rows).encode())


def radios_and_ports(net: Path) -> Path:
    """Lay out a node as Linux lists it: long names, and one part that needs a note."""
    drivers = {
        "wlxaabbccddeef0": "brcmfmac",
        "wlxaabbccddeef1": "mt76x2u",
        "wlxaabbccddeef2": "mt76x2u",
        "halow0": "morse",
        "enxaabbccddeef3": "r8152",
    }
    for name, driver in drivers.items():
        module = net.parent / "module" / driver
        module.mkdir(parents=True, exist_ok=True)
        (net / name / "device/driver").mkdir(parents=True)
        (net / name / "device/driver/module").symlink_to(module)
        if name.startswith("wlx"):
            (net / name / "phy80211").mkdir()
            address = ":".join(name[n : n + 2] for n in range(3, 15, 2))
            (net / name / "phy80211/macaddress").write_text(address + "\n")
    return net


def wizard(root: Path, gate: setup.Gate) -> setup.Wizard:
    """Build a host's wizard with long names, many accounts and every warning shown."""
    (root / "node.yml").write_text("role: authority\n")
    (root / "maps").mkdir(exist_ok=True)
    users = [f"participant_{n:02d}_with_a_long_name" for n in range(24)]
    api = FakeOts(users)
    report = root / "callsign-conflicts.json"
    now = time.time()
    for n in range(4):
        ftx_callsign.record(
            report, f"EXAMPLE-CALLSIGN-{n}", f"ANDROID-{n:016x}", "other", now
        )
    w = setup.Wizard(
        gate,
        setup.tools_module(ROOT / "tools"),
        root / "staging",
        root / "maps",
        admin_password=lambda: "",
        api=lambda: api,
        online=lambda: False,
        request=[].append,
        conf=root,
        radios=lambda: ["/dev/serial/by-id/" + "usb-Example_Radio_Device-if00" * 3],
        heard=lambda: [
            {"node": f"!{n:08x}", "callsign": f"EXAMPLE-RADIO-USER-{n}"}
            for n in range(6)
        ],
        replica_dir=root / "replica",
        callsign_report=report,
        sys_net=radios_and_ports(root / "net"),
    )
    for n in range(3):
        w.registry.request(f"10.99.0.{n + 10}")
    return w


def start_points(w: setup.Wizard, root: Path) -> str:
    """Fill the Starting points page with long names, a search and a shared list."""
    kind = ftx_points.LAYERS[0]
    places = [
        ftx_points.Place(
            f"id{n}", f"EXAMPLE PLACE {n} " + "LONG NAME " * 5, 38.0, -98.0, "x"
        )
        for n in range(60)
    ]
    kml = ftx_points.kml(kind, places, "2026-12-22", "a made-up area")
    layer = {"id": kind.ident, "state": ftx_places.OK, "count": 60, "day": "2026-12-22"}
    request = {"area": [-98.5, 37.5, -97.5, 38.5], "layers": [layer]}
    ftx_places.install(request | {"files": {kind.ident: kml}}, root / "places")
    step = w.start_page
    step.places, step.path = root / "places", root / "points.json"
    for n in range(3):
        step.act(
            {"do": "drop", "label": f"POINT {n} " + "W" * 40, "position": "38,-98"}
        )
    step.act({"do": "share", "name": "N" * 60})
    step.act({"do": "remove", "uid": step.points()[0]["uid"]})
    return step.body("example", {"kind": kind.ident, "page": "2"})


def card_pass(browser: Any, card: bytes) -> None:  # noqa: ANN401
    """Check that the join card prints on one page and both its codes read back."""
    page = browser.new_page(color_scheme="dark")  # paper is white all the same
    page.set_content(card.decode())
    for paper in ("Letter", "A4"):
        sheets = len(re.findall(rb"/Type\s*/Page\b", page.pdf(format=paper)))
        if sheets != 1:
            raise RuntimeError(f"the join card takes {sheets} pages of {paper}")
    page.emulate_media(media="print")
    if page.locator(".noprint >> visible=true").count():
        raise RuntimeError("the join card prints its buttons")
    participant_layout.check_readable(page, "the printed join card")
    # A person holds the phone closer than this: twice the printed size.
    picture = Image.open(io.BytesIO(page.screenshot(full_page=True)))
    read = sorted(code.text for code in zxingcpp.read_barcodes(picture))
    if [text[:20] for text in read] != ["WIFI:T:WPA;S:WWWWWWW", "https://mule.local/j"]:
        raise RuntimeError(f"the join card's codes read as {read}")
    page.close()
    print("PASS  the join card prints on one page and both codes read back")


def join_card(w: setup.Wizard, conf: Path) -> bytes:
    """Return the card with sign-up on and the longest Wi-Fi password."""
    (conf / "node.json").write_text(json.dumps({"domain": "ftx.lan"}))
    (conf / "join-secrets.env").write_text(f"WIFI_PSK={'w' * setup.MAX_PASSWORD}\n")
    w.sign_up.turn_on()
    return w.invite_page()


def again(w: setup.Wizard) -> dict[str, bytes]:
    """Return the radios page in each of its states, and another MULE's page."""
    record = w.staging
    record.mkdir(parents=True, exist_ok=True)
    long = "/dev/serial/by-id/usb-" + "Example_Radio_Device_" * 3
    radios = [f"{long}{n:016x}-if00" for n in range(3)]
    w.radios = lambda: radios
    out = {"radios found": w.radios_page("example", "Tick a radio first")}
    ftx_again.finish(record, radios[0], "", "radio !0000abcd\n")
    ftx_again.finish(
        record, radios[1], ftx_again.other_firmware("firmware 2.8.1\n", "2.7.26")
    )
    out["radios, one ready and one not"] = w.radios_page("example")
    ftx_again.begin(record, radios)
    out["radios being set up"] = w.radios_page("example")
    (record / ftx_again.RECORD).unlink()
    w.radios = list
    out["radios, none"] = w.radios_page("example")
    out["another MULE, by cable"] = w.mules_page("example")
    w.join_code = lambda: "EXAMPLE-" * 5 + "CODE"
    out["another MULE"] = w.mules_page("example")
    return out


def recordings() -> dict[str, bytes]:
    """Return the recordings page, full and after a takeover, and its question."""
    item = {
        "id": "1800714720-000000",
        "who": "alpha_team_lead",
        "began": 1800714720.0,
        "seconds": 3 * 3600,
        "state": "recorded",
        "stopped": "full",
        "files": [f"18007{n}4721-000000.mp4" for n in range(3)],
    }
    found = {"room": "card", "list": [item, {**item, "state": "recording"}]}
    return {
        "recordings": setup.page(
            "Recordings",
            ftx_recordings.page_body(
                found, took=True, note="The recording was deleted."
            ),
            sub="Live camera turns recorded on this MULE",
            link="<a href=./>Back</a>",
        ),
        "delete a recording": setup.page(
            "Delete a recording",
            ftx_recordings.confirm_body(found, item["id"], "example") or "",
        ),
        "recordings switch": setup.page(
            "Radios", ftx_recordings.card(Path("/nonexistent"), "example", found)
        ),
    }


def pages(root: Path) -> dict[str, bytes]:
    """Every setup page, rendered from the real code with synthetic inputs."""
    w = wizard(root / "pages", setup.Gate(lambda _: False))
    # JSON is YAML; the longest Wi-Fi name allowed is 32 bytes.
    (root / "pages/deployment.yml").write_text(json.dumps({"wifi": {"ssid": "W" * 32}}))
    return {
        "first Wi-Fi password": w.ap_password_page("the two passwords differ"),
        "setup mode": w.setup_home(),
        "this node's parts": w.parts_page("wlan9 is not plugged in. Look again."),
        "host details": w.host_form_page("the two passwords do not match"),
        "host": w.home("example"),
        "people": w.people_page("example"),
        "starting points": setup.page(
            "Starting points", start_points(w, root / "pages")
        ),
        "join card": join_card(w, root / "pages"),
        "new users": w.users({"names": "alpha_team_lead\nbravo\ncharlie_long_name"}),
        "disconnect review": setup.disconnect_page("example", "example-review"),
        "map plan": w.make_plan({"position": "38.03390, -98.02140"}, "example"),
        **again(w),
        **recordings(),
        # The node's page, not the wizard's: every kind, with a large count.
        "places": ftx_places.page(
            {
                "area": [-98.93871, 37.30634, -97.10129, 38.75366],
                "layers": [
                    {
                        "id": kind.ident,
                        "state": ftx_places.OK,
                        "count": 75171,
                        "day": "2026-12-22",
                        "file": ftx_points.file_name(kind),
                    }
                    for kind in ftx_points.LAYERS
                ],
            }
        ).encode(),
    }


def screens(driver: Any) -> list[tuple[str, dict[str, Any]]]:  # noqa: ANN401
    """Playwright context options for each screen checked."""
    out = [(name, dict(driver.devices[name])) for name in DEVICES]
    for width in EXTRA_WIDTHS:
        out.append(
            (
                f"{width}px",
                {"viewport": {"width": width, "height": 760}, "has_touch": True},
            )
        )
    return out


def check_layout(page: Page, where: str) -> None:
    """Check that nothing scrolls sideways, and that every control big enough to tap."""
    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
        raise RuntimeError(f"{where}: the page scrolls sideways")
    small = page.evaluate(
        """([sel, min]) => [...document.querySelectorAll(sel)]
          .filter(el => el.offsetParent !== null)
          .map(el => [el.outerHTML.slice(0, 60), el.getBoundingClientRect()])
          .filter(([, r]) => r.width < min || r.height < min)
          .map(([h, r]) => `${h} ${Math.round(r.width)}x${Math.round(r.height)}`)""",
        [TARGETS, MIN_TARGET_PX],
    )
    if small:
        raise RuntimeError(f"{where}: too small to tap: {small}")


def check_access(page: Page, where: str) -> None:
    """Check text at twice the size, names for screen readers, and keyboard focus.

    WCAG 2.2 AA: 1.4.4 (resize text), 4.1.2 (name, role, value), 2.4.7 (focus visible).
    """
    # Folded parts count too: open them all, and fold them again at the end.
    page.evaluate("""() => document.querySelectorAll('details:not([open])')
      .forEach(d => { d.open = true; d.dataset.folded = ''; })""")
    nameless = page.evaluate(
        """sel => [...document.querySelectorAll(sel)]
          .filter(el => el.offsetParent !== null && el.type !== 'hidden')
          .filter(el => !(el.getAttribute('aria-label') || el.innerText?.trim()
            || [...(el.labels || [])].some(l => l.innerText.trim())
            || el.querySelector('img[alt]:not([alt=""]), svg[aria-label]')))
          .map(el => el.outerHTML.slice(0, 80))""",
        CONTROLS,
    )
    if nameless:
        raise RuntimeError(f"{where}: no name for a screen reader: {nameless}")
    page.keyboard.press("Tab")  # the browser now shows focus as for a keyboard
    unseen = page.evaluate(
        """sel => [...document.querySelectorAll(sel)]
          .filter(el => el.offsetParent !== null && !el.disabled)
          .filter(el => { el.focus(); const s = getComputedStyle(el);
            return s.outlineStyle === 'none' || parseFloat(s.outlineWidth) < 2; })
          .map(el => el.outerHTML.slice(0, 80))""",
        CONTROLS,
    )
    if unseen:
        raise RuntimeError(f"{where}: keyboard focus does not show: {unseen}")
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    page.evaluate("document.documentElement.style.fontSize = ''")
    page.evaluate("""() => document.querySelectorAll('details[data-folded]')
      .forEach(d => { d.open = false; delete d.dataset.folded; })""")
    if wide > 0:
        raise RuntimeError(f"{where}: text at 200% scrolls sideways by {wide} px")


def check_whole(page: Page, where: str) -> None:
    """Check the layout and the access of one page."""
    check_layout(page, where)
    check_access(page, where)


#: Where a point of the map is: found from the picture shown there, not from the
#: page's own sums.
UNDER = """([x, y]) => {
  const all = [...document.querySelectorAll('#map img')], i = all.find(i => {
  const r = i.getBoundingClientRect(); return i.style.zIndex === '1' &&
    x >= r.left && x < r.right && y >= r.top && y < r.bottom; });
  const r = i.getBoundingClientRect(), [z, tx, ty] = i.getAttribute('src')
    .split('/').slice(-3).map(Number);
  return [z, tx + (x - r.left) / r.width, ty + (y - r.top) / r.height, r.width]; }"""


def pinned(page: Page) -> tuple[float, float]:
    """Return what the pin put in the position field."""
    lat, lon = page.locator("[name=position]").input_value().split(",")
    return float(lat), float(lon)


def tile_at(page: Page, x: float, y: float) -> tuple[float, float, float, float]:
    """Return zoom, tile column, tile row and tile width under a screen point."""
    page.wait_for_timeout(60)  # the page draws once a frame
    z, tx, ty, width = page.evaluate(UNDER, [x, y])
    return z, tx, ty, width


def fingers(page: Page, *steps: list[tuple[float, float]]) -> None:
    """Put fingers down, move them through each step, and lift them."""
    cdp = page.context.new_cdp_session(page)
    for n, step in enumerate(steps):
        points = [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(step)]
        kind = "touchMove" if n else "touchStart"
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def check_map_taps(page: Page, where: str) -> None:
    """Tap, drag, pinch and zoom the map as a hand does."""
    page.locator("#map").scroll_into_view_if_needed()
    box = page.locator("#map").bounding_box()
    if not box:
        raise RuntimeError(f"{where}: no map")
    left, top, wide, high = box["x"], box["y"], box["width"], box["height"]
    x, y = round(left + wide / 2), round(top + high / 2)
    for dx, dy in ((0, 0), (-60, -50), (55, 40)):
        z, tx, ty, width = tile_at(page, x + dx, y + dy)
        page.touchscreen.tap(x + dx, y + dy)
        lat, lon = pinned(page)
        px = ((lon + 180) / 360 * 2**z - tx) * width
        flat = math.asinh(math.tan(math.radians(lat))) / math.pi
        py = ((1 - flat) / 2 * 2**z - ty) * width
        if abs(px) > 1.5 or abs(py) > 1.5:
            raise RuntimeError(f"{where}: the pin is {px:.1f}, {py:.1f} px off")
    before, pin = tile_at(page, x, y), pinned(page)
    fingers(page, [(x, y)], [(x + 20, y)], [(x + 60, y + 30)])
    after = tile_at(page, x + 60, y + 30)
    if max(abs(after[1] - before[1]), abs(after[2] - before[2])) * before[3] > 9:
        raise RuntimeError(f"{where}: the map does not follow the finger")
    fingers(
        page,
        [(x - 30, y), (x + 30, y)],
        [(x - 60, y), (x + 60, y)],
        [(x - 90, y), (x + 90, y)],
    )
    if tile_at(page, x, y)[0] <= before[0]:
        raise RuntimeError(f"{where}: a pinch does not zoom in")
    if pinned(page) != pin:
        raise RuntimeError(f"{where}: moving the map moved the pin")
    page.get_by_role("button", name="Zoom out").tap()
    page.locator("#map").press("ArrowLeft")
    page.locator("#map").press("Enter")
    if pinned(page) == pin:
        raise RuntimeError(f"{where}: the keyboard cannot put the pin")
    check_layout(page, f"{where}, the map used")


def check_map_search(page: Page, where: str) -> None:
    """Search as an administrator does: several places, one, and none."""
    search = page.get_by_role("searchbox", name="Find a place")
    search.fill("springfield")
    search.press("Enter")
    page.get_by_role("button", name="Springfield, Two").tap()
    if pinned(page) != (39.0, -98.0):
        raise RuntimeError(f"{where}: the pin is not at the place picked")
    page.locator("#pin").wait_for(state="visible")
    check_whole(page, f"{where}, places found")
    search.fill("38.5, -98.25")
    page.get_by_role("button", name="Search").tap()
    position = page.locator("[name=position]")
    expect(position).to_have_value("38.50000, -98.25000")
    search.fill("nowhere")
    search.press("Enter")
    page.get_by_text("Nothing found.").wait_for()


def found_places(url: str) -> Any:  # noqa: ANN401
    """Answer as Nominatim does, for made-up places."""
    if "springfield" not in url:
        return []
    return [
        {
            "display_name": f"Springfield, {name}, United States",
            "lat": lat,
            "lon": "-98.0",
            "boundingbox": [
                str(float(lat) - 0.1),
                str(float(lat) + 0.1),
                "-98.1",
                "-97.9",
            ],
        }
        for name, lat in (("One", "38.0"), ("Two", "39.0"))
    ]


def pages_pass(driver: Any, browser: Any, forms: dict[str, bytes]) -> None:  # noqa: ANN401
    """Every page on every screen, plus the controls that change the layout."""
    for screen, options in screens(driver):
        context = browser.new_context(**options, offline=True)
        page = context.new_page()
        for name, body in forms.items():
            page.set_content(body.decode())
            check_whole(page, f"{name} on {screen}")
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                where = f"{name} on {screen}, {scheme}"
                participant_layout.check_look(page, where, scheme)
                participant_layout.check_readable(page, where)
            page.emulate_media(color_scheme=None)
        page.set_content(forms["places"].decode())
        for summary in ("iPhone", "Android", "Good to know", "What is here"):
            page.locator("summary", has_text=summary).click()
            check_layout(page, f"places, {summary} open on {screen}")
        if page.locator("a.get").count() != len(ftx_points.LAYERS):
            raise RuntimeError(f"a kind is missing from the places page on {screen}")
        page.set_content(forms["disconnect review"].decode())
        for decision in ("cancel", "confirm"):
            if not page.locator(f"button[value={decision}]").is_visible():
                raise RuntimeError(f"missing {decision} on {screen}")
        page.set_content(forms["host details"].decode())
        page.locator("summary", has_text="More options").click()
        check_layout(page, f"host options open on {screen}")
        page.set_content(forms["host"].decode())
        # Everything folded away opens without breaking the layout.
        for summary in (
            "Add a map area",
            "Add people",
            "heard on LoRa",
            "More:",
        ):
            page.locator("summary", has_text=summary).click()
            check_layout(page, f"{summary} open on {screen}")
        if not page.get_by_text("Callsign used by two devices").is_visible():
            raise RuntimeError(f"callsign warning hidden on {screen}")
        check_map_taps(page, screen)
        page.set_content(forms["people"].decode())
        page.locator("summary", has_text="accounts").click()
        check_layout(page, f"accounts open on {screen}")
        context.close()
        print(f"PASS  setup pages, tap sizes and map taps on {screen}")


def radios_live(page: Page, w: setup.Wizard, base: str, root: Path) -> None:
    """Plug radios in and out: the page follows, and a tick stays with its radio."""
    usb = root / "usb"
    usb.mkdir()
    w.radios = lambda: setup.radio_devices(usb)
    w.staging.mkdir(parents=True, exist_ok=True)
    wifi = json.dumps({"wifi": {"ssid": "EXAMPLE"}})
    (root / "served/deployment.yml").write_text(wifi)
    page.goto(base + "radios")
    page.get_by_text("Plug in a radio", exact=True).wait_for()
    last = usb / "usb-Make_Radio_9-if00"
    last.touch()
    page.get_by_text("Radio found", exact=True).wait_for()
    page.get_by_role("checkbox").check()
    # This one is listed above the one already ticked.
    (usb / "usb-Make_Radio_1-if00").touch()
    page.get_by_text("2 radios found").wait_for()
    ticked = page.locator("input:checked")
    if ticked.count() != 1 or ticked.get_attribute("value") != str(last):
        raise RuntimeError("the tick moved to another radio")
    if page.get_by_role("status").text_content() != "Radio found.":
        raise RuntimeError("a screen reader is not told that a radio was found")
    ftx_again.finish(w.staging, str(last), "", "radio !0000abcd\n")
    page.get_by_text("Ready. Unplug it.", exact=True).first.wait_for()
    check_layout(page, "served radios page")
    page.get_by_role("link", name="Back to setup").first.click()
    page.get_by_role("link", name="Set up another MULE").click()
    page.get_by_text("A MULE is asking to join", exact=True).wait_for()
    check_layout(page, "served another MULE page")
    print("PASS  radios come and go on the page; ticks and the way back hold")


def served_pass(driver: Any, browser: Any, root: Path) -> None:  # noqa: ANN401
    """Sign in through the real server; its headers apply, CSP included."""
    w = wizard(root / "served", setup.Gate(lambda pw: pw == PASSWORD))
    w.finder.online, w.finder.ask = lambda: True, found_places
    server = setup.http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), setup.make_handler(w)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Chromium keeps a Secure cookie from http://localhost, a potentially
    # trustworthy origin, so the real cookie attributes stay as they are.
    base = f"http://localhost:{server.server_address[1]}{setup.SETUP_PREFIX}"
    try:
        context = browser.new_context(**driver.devices[DEVICES[0]])
        page = context.new_page()
        blocked: list[str] = []
        page.on(
            "console",
            lambda m: (
                blocked.append(m.text) if "Content Security Policy" in m.text else None
            ),
        )
        answer = page.goto(base)
        policy = answer.headers.get("content-security-policy") if answer else None
        if policy != setup.PAGE_CSP:
            raise RuntimeError("the served page has no content security policy")
        check_layout(page, "sign-in page")
        page.locator("input[name=password]").fill(PASSWORD)
        page.get_by_role("button", name="Sign in").click()
        # The host page loads the accounts after itself.
        page.locator("#people summary", has_text="accounts").click()
        if not page.get_by_role("button", name="Phone file").first.is_visible():
            raise RuntimeError("the served host page did not load the accounts")
        page.locator("summary", has_text="Add a map area").click()
        page.wait_for_selector("#map img", state="attached")
        check_layout(page, "served host page")
        check_map_taps(page, "served host page")
        check_map_search(page, "served host page")
        radios_live(page, w, base, root)
        if blocked:
            raise RuntimeError(f"the policy blocked part of the page: {blocked}")
        context.close()
        print("PASS  signed in through the server; the policy allows the page")
    finally:
        server.shutdown()


def main() -> None:
    """Run both passes; any failure raises."""
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        root = Path(tmp)
        (root / "pages").mkdir()
        (root / "served").mkdir()
        forms = pages(root)
        browser = driver.chromium.launch()
        try:
            pages_pass(driver, browser, forms)
            card_pass(browser, forms["join card"])
            participant_layout.participant_pass(
                browser, screens(driver), root, check_whole
            )
            served_pass(driver, browser, root)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
