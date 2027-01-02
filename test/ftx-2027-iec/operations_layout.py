"""Draw the Operations page in Chromium with synthetic people, and use it.

Usage: python test/ftx-2027-iec/operations_layout.py [--out DIR] [--maps DIR]
[--center LAT,LON], in the browser test environment. SIMULATED: nobody and no MULE
here is real. ``--out`` keeps the pictures; ``--maps`` is a folder with a topographic
store to draw them on, and ``--center`` the middle of it.

It checks each scene on phones and a PC, light and dark, then uses the page through
the real server: zooming, dragging, setting a place, and losing the MULE.
"""

from __future__ import annotations

import argparse
import json
import math
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import setup_layout as base
from playwright.sync_api import Page, expect, sync_playwright
from setup_layout import setup

import ftx_operations_page as ops  # isort: skip

NAMES = (
    "ALPHA BRAVO CHARLIE DELTA ECHO FOXTROT GOLF HOTEL INDIA JULIETT KILO LIMA MIKE "
    "NOVEMBER OSCAR PAPA QUEBEC ROMEO SIERRA TANGO"
).split()
SCREENS = {
    "phone": {"viewport": {"width": 390, "height": 844}, "has_touch": True},
    "small": {"viewport": {"width": 320, "height": 760}, "has_touch": True},
    "pc": {"viewport": {"width": 1280, "height": 860}},
}
KM = 1 / 111.2


def spot(center: tuple[float, float], east: float, north: float) -> list[float]:
    """Return the place this many kilometres east and north of the center."""
    lat, lon = center
    return [lat + north * KM, lon + east * KM / math.cos(math.radians(lat))]


def person(name: str, age: float | None, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return one person of a summary."""
    usual: dict[str, Any] = {"user": name.lower(), "blocked": False, "web": False}
    usual |= {"never": False, "lora_age": None, "wifi": "mule-1", "point": None}
    row = {"uid": name, "callsign": name, "age": age, "point_age": age, **usual}
    return {**row, "was_on": (row | more)["wifi"], **more}


def link(kind: str, state: str = "ok", **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return one link of a summary."""
    usual: dict[str, Any] = {"a": "mule-1", "b": "mule-2", "for": 400.0, "dbm": -61}
    usual |= {"missing": [], "deaf": None, "both": kind != "lora", "ever": True}
    return {"kind": kind, "state": state, "age": 2.0, **usual, **more}


def summary(center: tuple[float, float], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return a calm summary: two nodes, twenty people, every link up."""
    people = []
    for i, name in enumerate(NAMES):
        turn, out = i * 2.4, 0.15 + 0.07 * i
        place = spot(center, out * math.cos(turn) + 0.4, out * math.sin(turn))
        side = "mule-1" if i % 3 else "mule-2"
        people.append(person(name, 4.0 + 9 * i, point=place, wifi=side))
    mules = [
        {"id": "a00001", "name": "mule-1", "here": True, "age": 0.0, "how": "phone"},
        {"id": "a00002", "name": "mule-2", "here": True, "age": 4.0, "how": "hand"},
    ]
    for m, east in zip(mules, (0.0, 1.1), strict=True):
        m |= {"point": spot(center, east, 0.1), "placed_age": 30.0}
    s: dict[str, Any] = {"mono": time.monotonic(), "at": time.time(), "node": "mule-1"}
    s |= {"id": "a00001", "version": "0123abc", "clock": "ok", "listed": True}
    s |= {"database": True, "database_age": 0.0, "recording": True, "faults": []}
    s |= {"takeover_age": None, "unknown": [], "known": True, "emergencies": []}
    s |= {"people": people, "mules": mules}
    return {**s, "links": [link("wifi"), link("halow"), link("lora")], **more}


def busy(center: tuple[float, float]) -> dict[str, Any]:
    """Return a hard moment: two emergencies, one placeless, one quiet and far away."""
    s = summary(center)
    people = [dict(p) for p in s["people"]]
    people[1] |= {"age": 70.0, "point_age": 70.0}
    people[3] |= {"age": 200.0, "point": None, "wifi": "mule-2"}
    people[7] |= {"age": 2280.0, "point_age": 2280.0, "wifi": None}
    people[7]["point"] = spot(center, -7.5, 5.0)
    people[10] |= {"age": 760.0, "point_age": 900.0, "wifi": None, "lora_age": 760.0}
    sos = [
        {
            "uid": f"e{i}",
            "sender": p["uid"],
            "callsign": p["callsign"],
            "kind": "911 Alert",
            "point": p["point"],
            "raised_age": age,
            "latest_age": 10.0,
        }
        for i, (p, age) in enumerate(((people[1], 240.0), (people[3], 65.0)))
    ]
    links = [link("wifi", "lost", **{"for": 420.0}), link("halow"), link("lora")]
    return {**s, "people": people, "emergencies": sos, "links": links}


def scenes(center: tuple[float, float]) -> dict[str, dict[str, Any]]:
    """Return every scene drawn."""
    away = summary(center)
    away["mules"][1] |= {"here": False, "age": 400.0, "point": None, "how": None}
    for p in away["people"]:
        if p["wifi"] == "mule-2":  # last heard just before it went
            p |= {"age": p["age"] + 390, "point_age": p["age"] + 390, "wifi": None}
    lost = [link(k, "lost", **{"for": 380.0}) for k in ("wifi", "halow")]
    old = busy(center)
    old["mono"] -= 180
    old["at"] -= 180
    return {
        "calm": summary(center),
        "busy": busy(center),
        "mule-2 away": {**away, "links": [*lost, link("lora", "unknown")]},
        "old": old,
        "nobody yet": {**summary(center), "people": [], "mules": [], "links": []},
    }


def write(w: setup.Wizard, s: dict[str, Any]) -> None:
    """Put a summary where the page reads it, as new as it was made."""
    w.summary.write_text(json.dumps(s), "utf-8")


def sign_in(page: Page, home: str) -> None:
    """Sign in as the administrator."""
    page.goto(home)
    page.locator("input[name=password]").fill(base.PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("link", name="Operations").click()
    expect(page.locator("#ops")).to_be_visible()


def draw_all(
    page: Page, w: setup.Wizard, name: str, center: tuple[float, float], out: Path
) -> None:
    """Draw and check every scene on one screen."""
    for scene, made in scenes(center).items():
        write(w, made)
        page.reload()
        # The browser asks again with its own size once the page has loaded.
        with page.expect_response(lambda r: "operations?part" in r.url):
            page.evaluate("dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=out / f"{scene.replace(' ', '-')}-{name}.png")
        full = out / f"{scene.replace(' ', '-')}-{name}-full.png"
        page.screenshot(path=full, full_page=True)
        base.check_whole(page, f"Operations, {scene}, {name}")
        wanted = {"busy": 2, "old": 2}.get(scene, 0)
        expect(page.locator(".sos")).to_have_count(wanted)
        stale = page.evaluate("document.body.classList.contains('stale')")
        if stale != (scene == "old"):
            raise RuntimeError(f"{scene}, {name}: shown as {stale=}")


def zoom_of(page: Page) -> int:
    """Return the zoom of the map shown."""
    return int(page.locator("#opsmap").get_attribute("data-z") or 0)


def use_it(page: Page, w: setup.Wizard, center: tuple[float, float]) -> None:
    """Zoom, drag, refresh and set a place, as an administrator does."""
    write(w, busy(center))
    page.reload()
    fitted = zoom_of(page)
    page.get_by_role("button", name="Zoom in").click()
    expect(page.locator("#opsmap")).to_have_attribute("data-z", str(fitted + 1))
    lon = page.locator("#opsmap").get_attribute("data-lon")
    box = page.locator("#map").bounding_box()
    if not box:
        raise RuntimeError("no map")
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 80, y + 10, steps=4)
    page.mouse.up()
    expect(page.locator("#opsmap")).not_to_have_attribute("data-lon", str(lon))
    page.locator("#everyone summary").click()
    moved = summary(center)
    write(w, moved)
    with page.expect_response(lambda r: "operations?part" in r.url):
        page.evaluate("dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator(".sos")).to_have_count(0)
    if zoom_of(page) != fitted + 1:
        raise RuntimeError("a refresh moved a map that someone had zoomed")
    if not page.locator("#everyone").get_attribute("open") == "":
        raise RuntimeError("a refresh closed the list someone had opened")
    page.locator("#aim summary").click()
    page.get_by_role("button", name="Put it here").click()
    expect(page.get_by_role("status")).to_contain_text("Saved")
    placed = json.loads(w.by_hand.read_text())
    if list(placed) != ["a00001"]:
        raise RuntimeError(f"the place was not kept: {placed}")
    page.get_by_role("button", name="Zoom out").click()
    page.get_by_role("button", name="Fit everyone").click()
    print("PASS  zoom, drag, refresh and a place set by hand")


def lose_it(page: Page, w: setup.Wizard, center: tuple[float, float]) -> None:
    """Lose the MULE with an emergency on the page: it stays red, the rest is old."""
    write(w, busy(center))
    page.reload()
    page.clock.install()
    page.reload()
    page.route("**/operations?part*", lambda r: r.abort())
    page.clock.run_for((ops.LOST_S + 5) * 1000)
    expect(page.locator("body")).to_have_class("stale")
    expect(page.locator(".old")).to_be_visible()
    expect(page.locator(".sos").first).to_contain_text("when last seen at")
    red = page.locator(".sos").first.evaluate("e => getComputedStyle(e).filter")
    if red != "none":
        raise RuntimeError("the emergency was grayed out")
    page.unroute("**/operations?part*")
    page.clock.run_for((ops.REFRESH_S + 3) * 1000)
    expect(page.locator("body")).not_to_have_class("stale")
    print("PASS  a lost MULE turns the page old by itself, emergencies stay red")


def run(out: Path, maps: Path | None, center: tuple[float, float]) -> None:
    """Serve the real pages and do all of it."""
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        root = Path(tmp)
        gate = setup.Gate(lambda pw: pw == base.PASSWORD)
        w = base.wizard(root, gate)
        w.summary, w.by_hand = root / "operations.json", root / "places.json"
        if maps:
            w.maps_dir = maps
        server = setup.http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), setup.make_handler(w)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        home = f"http://localhost:{server.server_address[1]}{setup.SETUP_PREFIX}"
        browser = driver.chromium.launch()
        try:
            out_page = browser.new_page()
            answer = out_page.goto(home + "operations?part")
            if not answer or answer.status != 403 or answer.body():
                raise RuntimeError("a signed-out visitor got part of the page")
            blocked: list[str] = []
            for name, screen in SCREENS.items():
                for scheme in ("light", "dark"):
                    context = browser.new_context(**screen, color_scheme=scheme)
                    page = context.new_page()
                    page.on("console", lambda m: blocked.append(m.text))
                    page.on("pageerror", lambda e: blocked.append(str(e)))
                    write(w, summary(center))
                    sign_in(page, home)
                    draw_all(page, w, f"{name}-{scheme}", center, out)
                    context.close()
            print("PASS  every scene on three screens, light and dark")
            page = browser.new_context(**SCREENS["pc"]).new_page()
            page.on("pageerror", lambda e: blocked.append(str(e)))
            sign_in(page, home)
            use_it(page, w, center)
            lose_it(page, w, center)
            wrong = [t for t in blocked if "404" not in t and "502" not in t]
            if wrong:
                raise RuntimeError(f"the browser complained: {wrong[:3]}")
        finally:
            browser.close()
            server.shutdown()


def main() -> None:
    """Read the arguments and run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--maps", type=Path)
    parser.add_argument("--center", default="38.0,-98.0")  # a made-up area
    asked = parser.parse_args()
    lat, lon = (float(x) for x in asked.center.split(","))
    with tempfile.TemporaryDirectory() as tmp:
        out = asked.out or Path(tmp)
        out.mkdir(parents=True, exist_ok=True)
        run(out, asked.maps, (lat, lon))


if __name__ == "__main__":
    main()
