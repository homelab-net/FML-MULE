"""Exercise the compiled participant UI in a disposable WAN-denied lab.

Playwright and Chromium are test-host tools, not MULE runtime dependencies.
Credentials and raw browser traces are deliberately not included in evidence.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page, Route

from offline_smoke import check_isolation

VIEWPORTS = ((390, 844), (844, 390), (1440, 900))
# Reuse the existing map layout observation window for the QR canvas.
LAYOUT_TIMEOUT_S = 5.0
WRITE_PATHS = {
    "/api/ftx/browser/position",
    "/api/ftx/browser/group-chat",
    "/api/ftx/browser/direct-chat",
}


def origin(url: str) -> str:
    """Accept only a verified HTTPS origin, without credentials or a path."""
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("expected an HTTPS origin")
    return f"https://{parsed.netloc}"


# Exercise permission denial without ever consulting the test host's location.
DENIED_LOCATION = """
window.ftxGeoCalls = 0;
Object.defineProperty(navigator, 'geolocation', {value: {
    getCurrentPosition(_ok, denied) {
        window.ftxGeoCalls++;
        queueMicrotask(() => denied({code: 1}));
    },
    watchPosition() {window.ftxGeoCalls++; throw new Error('unexpected watch');}
}});
"""


def ots_mark() -> tuple[str, str]:
    """Return the administrator's mark as ftx_setup.OTS_MARK sets it.

    Read from the source, not imported: the setup server's imports are the node's,
    not this test host's browser environment.
    """
    source = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec/ftx_setup.py"
    for node in ast.parse(source.read_text("utf-8")).body:
        if (
            isinstance(node, ast.Assign)
            and [getattr(t, "id", None) for t in node.targets] == ["OTS_MARK"]
            and isinstance(node.value, ast.Constant)
        ):
            name, _, value = str(node.value.value).split(";")[0].partition("=")
            return name, value
    raise RuntimeError("ftx_setup.OTS_MARK not found")


def check_itak_anonymous(page: Page, base: str) -> None:
    """Without a sign-in, OpenTAKServer refuses the iTAK settings.

    Asked outside the page: a participant's page here is the join page, whose
    policy lets it fetch nothing.
    """
    reply = page.request.get(
        base + "/api/itak_qr_string",
        headers={"Accept": "application/json"},
        max_redirects=0,
    )
    if reply.status not in (401, 403):
        raise RuntimeError("Expected anonymous QR denial")


def check_itak(page: Page, base: str, port: int, *, signed_in: bool) -> None:
    """Verify OTS 1.8.4 api.get_settings without recording a QR or user data."""
    status, payload = page.evaluate(
        """async base => {
            if (location.origin !== base) throw new Error("Unexpected origin");
            const r = await fetch("/api/itak_qr_string", {
                mode: "same-origin", redirect: "error", cache: "no-store",
                headers: {Accept: "application/json"}
            });
            return [r.status, r.ok ? await r.text() : ""];
        }""",
        base,
    )
    if not signed_in:
        if status not in (401, 403):
            raise RuntimeError("Expected anonymous QR denial")
        return
    # OTS api.py: "OpenTAKServer_SERVER-ADDRESS,SERVER-ADDRESS,8089,SSL"
    host = urlsplit(base).hostname
    if status != 200 or payload != f"OpenTAKServer_{host},{host},{port},SSL":
        raise RuntimeError("Unexpected iTAK server settings")


def check_itak_dialog(page: Page, base: str, port: int) -> None:
    """Decode the visible viewport in memory. Retain no image or QR data."""
    import io

    import zxingcpp
    from PIL import Image
    from playwright.sync_api import expect

    link = page.get_by_text("iTAK QR Code", exact=True)
    expect(link).to_be_visible()
    box = link.bounding_box()
    if box and box["x"] < 0:
        page.locator("button.mantine-Burger-root:visible").click()
    link.click()
    dialog = page.get_by_role("dialog")
    canvas = dialog.locator("canvas")
    expect(canvas).to_be_in_viewport(ratio=1)
    host = urlsplit(base).hostname
    expected = f"OpenTAKServer_{host},{host},{port},SSL"
    # The upstream logo is loaded asynchronously. Wait for a readable
    # frame rather than assuming the first paint contains a symbol.
    deadline = time.monotonic() + LAYOUT_TIMEOUT_S
    while True:
        with Image.open(io.BytesIO(page.screenshot(animations="disabled"))) as frame:
            codes = zxingcpp.read_barcodes(frame, formats=zxingcpp.BarcodeFormat.QRCode)
        if codes or time.monotonic() >= deadline:
            break
    if len(codes) != 1 or codes[0].text != expected:
        raise RuntimeError("iTAK dialog did not display the expected settings")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def check_consent(page: Page) -> None:
    """Require the server's permission, then a press, before a location is read."""
    from playwright.sync_api import expect

    share = page.get_by_role("button", name="Share where I am now")
    status = page.locator(".ftx-location [role=status]")
    expect(share).to_be_enabled()
    # Pressing it is the consent, so who will see it has to be on the screen.
    expect(status).to_contain_text("Everyone will see where you are now")
    assert page.evaluate("window.ftxGeoCalls") == 0

    # The one access read below is answered here, as a server that says no.
    def refused(route: Route) -> None:
        assert route.request.method == "GET"
        route.fulfill(json={"actions": []})

    page.route("**/api/ftx/browser/access", refused, times=1)
    share.click()
    expect(status).to_contain_text("Nothing was shared")
    assert page.evaluate("window.ftxGeoCalls") == 0
    share.click()
    expect(status).to_contain_text("did not give its location")
    assert page.evaluate("window.ftxGeoCalls") == 1
    expect(share).to_be_enabled()


def check_map_size(
    view: Locator, width: int, height: int, timeout: float = LAYOUT_TIMEOUT_S
) -> None:
    """Check consecutive rendered frames, not the first socket response."""
    deadline = time.monotonic() + timeout
    previous = False
    while time.monotonic() < deadline:
        box = view.bounding_box(timeout=max(1, (deadline - time.monotonic()) * 1000))
        fits = bool(
            box
            and abs(box["x"]) <= 1
            and abs(box["y"]) <= 1
            and box["width"] >= width - 4
            and box["height"] >= height - 4
        )
        if previous and fits:
            return
        previous = fits
        view.page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(resolve))"
        )
    raise AssertionError("participant map did not fill the viewport")


def main() -> int:
    """Test layout, tool interactions, fullscreen and no unsolicited writes."""
    import sys
    from pathlib import Path

    from playwright.sync_api import Response, expect, sync_playwright

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"))
    from ftx_status import OTS_SSL_PORT

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origin", required=True)
    parser.add_argument("--maps-origin")
    parser.add_argument(
        "--network-role", choices=("authority", "eud"), default="authority"
    )
    parser.add_argument("--disposable-lab", action="store_true", required=True)
    args = parser.parse_args()
    base = origin(args.origin)
    allowed = {base}
    if args.maps_origin:
        allowed.add(origin(args.maps_origin))
    username = os.environ["FTX_BROWSER_TEST_USERNAME"]
    password = os.environ["FTX_BROWSER_TEST_PASSWORD"]
    # The browser process inherits this isolated namespace. Request routing
    # alone is not proof of WAN denial.
    interfaces = {"lo", "eud"} if args.network_role == "eud" else {"lo", "br0"}
    check_isolation(interfaces)
    rows = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width, height in VIEWPORTS:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    service_workers="block",
                    locale="en-US",
                )
                violations = []
                responses: dict[str, int] = {}
                stage = "login"

                def guard(route: Route, rejected: list[str] = violations) -> None:
                    request = route.request
                    url = urlsplit(request.url)
                    if (
                        url.scheme in ("http", "https")
                        and f"{url.scheme}://{url.netloc}" not in allowed
                    ):
                        rejected.append("external-request")
                        route.abort()
                    elif request.method != "GET" and url.path in WRITE_PATHS:
                        rejected.append("unsolicited-publication")
                        route.abort()
                    else:
                        route.continue_()

                context.route("**/*", guard)
                context.add_init_script(DENIED_LOCATION)
                page = context.new_page()

                def record_response(
                    response: Response, codes: dict[str, int] = responses
                ) -> None:
                    path = urlsplit(response.url).path
                    if path in (
                        "/api/map_state",
                        "/socket.io/",
                        "/ftx-map-config.json",
                    ):
                        codes[path] = response.status

                page.on("response", record_response)
                # The setup page's Open OpenTAKServer sets it (ftx_setup.py,
                # tested in test_ftx_setup.py); here the test sets it as that
                # page would, for the stages that are the administrator's.
                mark_name, mark_value = ots_mark()
                mark = {
                    "name": mark_name,
                    "value": mark_value,
                    "url": base + "/",
                    "secure": True,
                    "sameSite": "Strict",
                }
                try:
                    # Participants never see OpenTAKServer's own pages (Program
                    # Owner, 2026-12-30): without the mark, its sign-in is ours.
                    stage = "participant-sent-to-join"
                    page.goto(base + "/login")
                    expect(page).to_have_url(base + "/join/")
                    stage = "itak-anonymous"
                    check_itak_anonymous(page, base)
                    stage = "login"
                    context.add_cookies([mark])
                    page.goto(base + "/login")
                    page.get_by_placeholder("Username", exact=True).fill(username)
                    page.get_by_placeholder("Your password", exact=True).fill(password)
                    page.get_by_role("button", name="Login", exact=True).click()
                    # A participant's account signed in here goes to its map
                    # (patch-ots-map.mjs, patchLogin); the administrator's goes
                    # to the dashboard.
                    page.wait_for_url("**/map?participant=1", timeout=30000)
                    stage = "itak-settings"
                    check_itak(page, base, OTS_SSL_PORT, signed_in=True)
                    stage = "itak-dialog"
                    page.goto(base + "/dashboard")
                    check_itak_dialog(page, base, OTS_SSL_PORT)
                    # From here as a participant's browser.
                    context.clear_cookies(name=mark_name)
                    stage = "participant-map"
                    page.goto(base + "/map?participant=1")
                    map_view = page.locator(".ftx-map-paper .leaflet-container")
                    expect(map_view).to_be_visible(timeout=30000)
                    stage = "connection-control"
                    expect(page.locator(".ftx-connection")).to_be_visible()
                    stage = "socket"
                    expect(page.locator(".ftx-connection")).to_have_attribute(
                        "data-connected", "true", timeout=30000
                    )
                    stage = "snapshot"
                    # A real socket and successful API snapshot, not a fake login.
                    expect(page.locator(".ftx-connection")).to_contain_text(
                        re.compile("^Connected$"), timeout=30000
                    )
                    stage = "map-drawn"
                    # Gray squares are the failure a person would see in the field.
                    expect(page.locator("img.leaflet-tile-loaded").first).to_be_visible(
                        timeout=30000
                    )
                    stage = "map-size"
                    check_map_size(map_view, width, height)

                    stage = "tools"
                    # install.sh turns chat and sharing a location on for people who
                    # joined. Live video is off until an administrator turns it on.
                    location = page.locator(".ftx-location summary")
                    chat = page.locator(".ftx-chat summary")
                    for tool in (location, chat):
                        expect(tool).to_be_visible(timeout=30000)
                    for tool in (".ftx-access", ".ftx-live"):
                        expect(page.locator(tool)).to_be_hidden()
                    assert page.evaluate("window.ftxGeoCalls") == 0
                    location.click()
                    stage = "location-consent"
                    check_consent(page)
                    stage = "chat-control"
                    chat.click()
                    expect(page.locator(".ftx-location[open]")).to_have_count(0)
                    expect(page.get_by_role("textbox", name="Message")).to_be_visible()
                    expect(page.get_by_label("Send to")).to_have_value("")
                    # In reach without scrolling, on a phone on its side too.
                    expect(
                        page.get_by_role("button", name="Send", exact=True)
                    ).to_be_in_viewport(ratio=1)
                    chat.focus()
                    chat.press("Escape")
                    expect(page.locator(".ftx-chat[open]")).to_have_count(0)
                    expect(chat).to_be_focused()
                    controls = (
                        location,
                        chat,
                        page.locator(".ftx-map-tools button").first,
                    )
                    for control in controls:
                        rect = control.bounding_box()
                        assert rect is not None
                        assert rect["height"] >= 44
                        assert rect["width"] >= 44
                        assert rect["x"] >= -1 and rect["y"] >= -1
                        assert rect["x"] + rect["width"] <= width + 1
                        assert rect["y"] + rect["height"] <= height + 1

                    stage = "fullscreen"
                    # In the corner menu, with the map layers.
                    page.locator(".leaflet-control-layers").first.hover()
                    fullscreen = page.locator(".ftx-kiosk-toggle")
                    if fullscreen.is_visible():
                        fullscreen.click()
                        expect(fullscreen).to_have_attribute("aria-pressed", "true")
                        fullscreen.click()
                        expect(fullscreen).to_have_attribute("aria-pressed", "false")
                    stage = "own-map"
                    # A participant's browser on the administrator's map is sent
                    # to its own (nginx-ots.conf, $ftx_own_map).
                    page.goto(base + "/map")
                    expect(page).to_have_url(base + "/map?participant=1")
                    expect(page.locator("body.ftx-participant-map")).to_have_count(1)
                    stage = "standard-view"
                    context.add_cookies([mark])
                    page.goto(base + "/map")
                    expect(page.locator("body.ftx-participant-map")).to_have_count(0)
                    expect(page.locator(".ftx-kiosk-toggle")).to_have_count(0)
                    stage = "request-audit"
                    assert not violations
                    rows.append({"width": width, "height": height, "passed": True})
                except Exception as error:
                    # Raw exception messages can contain input values or URLs.
                    rows.append(
                        {
                            "width": width,
                            "height": height,
                            "passed": False,
                            "stage": stage,
                            "error_type": type(error).__name__,
                            "responses": responses,
                            "violations": sorted(set(violations)),
                        }
                    )
                finally:
                    context.close()
        finally:
            browser.close()
    check_isolation(interfaces)
    passed = all(row["passed"] for row in rows) and len(rows) == len(VIEWPORTS)
    print(json.dumps({"simulated": True, "passed": passed, "viewports": rows}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
