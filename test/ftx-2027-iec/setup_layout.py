"""Exercise the setup wizard layout with synthetic data and offline Chromium.

Usage: python test/ftx-2027-iec/setup_layout.py in the browser test environment.
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path
from types import ModuleType

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"))
import ftx_setup as setup


def pages(root: Path) -> tuple[bytes, bytes]:
    """Render the actual forms without node files, network or credentials."""

    def offline() -> None:
        raise OSError("offline")

    (root / "node.yml").write_text("role: authority\n")
    wizard = setup.Wizard(
        setup.Gate(lambda _: False),
        ModuleType("unused"),
        root / "staging",
        root,
        admin_password=lambda: "",
        api=offline,
        online=lambda: False,
        conf=root,
        radios=lambda: ["example-device-" * 5],
        heard=lambda: [],
        replica_dir=root / "replica",
    )
    return wizard.setup_home(), wizard.home("example")


def main() -> None:
    """Project each selected position back onto the tile that received the tap."""
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as driver:
        forms = pages(Path(tmp))
        browser = driver.chromium.launch()
        try:
            page = browser.new_page(has_touch=True, offline=True)
            for width in (320, 390, 768):
                page.set_viewport_size({"width": width, "height": 760})
                review = setup.disconnect_page("example", "example-review")
                page.set_content(review.decode())
                for decision in ("cancel", "confirm"):
                    button = page.locator(f"button[value={decision}]")
                    if not button.is_visible():
                        raise RuntimeError(f"missing {decision} at {width}px")
                for form in (review, *forms):
                    page.set_content(form.decode())
                    if page.evaluate(
                        "document.documentElement.scrollWidth > innerWidth"
                    ):
                        raise RuntimeError(f"setup overflows at {width}px")
                page.get_by_text("Change radio settings").click()
                button = page.get_by_role("button", name="Set up this radio")
                if button.evaluate("el => el.form.checkValidity()"):
                    raise RuntimeError("radio setup accepted without confirmation")
                page.locator("input[name=replace]").check()
                if not button.evaluate("el => el.form.checkValidity()"):
                    raise RuntimeError("radio confirmation did not enable setup")
                if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                    raise RuntimeError(f"radio setup overflows at {width}px")
                for index in (4, 0, 8):
                    tile = page.locator("#map img").nth(index)
                    src = tile.get_attribute("src") or ""
                    z, x, y = map(int, src.split("/")[-3:])
                    # Touch events land on whole pixels, while the box can
                    # start part-way through one. Use the observed event.
                    tile.evaluate("""el => el.addEventListener('click', e => {
                      const r = el.getBoundingClientRect();
                      el.tapPoint = [e.clientX-r.left,e.clientY-r.top,r.width,r.height];
                    }, {once:true})""")
                    tile.tap()
                    px, py, w, h = tile.evaluate("el => el.tapPoint")
                    position = page.locator("[name=position]").input_value()
                    lat, lon = map(float, position.split(","))
                    tx = (lon + 180) / 360 * 2**z
                    ty = (
                        (1 - math.asinh(math.tan(math.radians(lat))) / math.pi)
                        / 2
                        * 2**z
                    )
                    # Subtract before rounding to avoid opposite rounding
                    # near a half-pixel boundary.
                    if round((tx - x) * w - px) or round((ty - y) * h - py):
                        raise RuntimeError(
                            f"tap differs from displayed tile at {width}px"
                        )
                print(f"PASS  setup forms and map taps at {width}px")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
