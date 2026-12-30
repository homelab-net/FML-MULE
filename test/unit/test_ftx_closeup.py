"""Tests for os/ftx-2027-iec/ftx_closeup.py: maps past their stored zoom (BB-87)."""

from __future__ import annotations

import importlib.util
import io
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image")

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_closeup", ROOT / "os" / "ftx-2027-iec" / "ftx_closeup.py"
)
assert _spec is not None and _spec.loader is not None
c = importlib.util.module_from_spec(_spec)
sys.modules["ftx_closeup"] = c
_spec.loader.exec_module(c)

RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
#: The one stored tile: zoom 3, column 5, row 2.
AT = ("map", 3, 5, 2)


def quarters(kind: str = "PNG", mode: str = "RGB") -> bytes:
    """Return a tile with a colour in each quarter: red, green, blue, white."""
    tile = Image.new("RGB", (256, 256), WHITE)
    for colour, corner in ((RED, (0, 0)), (GREEN, (128, 0)), (BLUE, (0, 128))):
        tile.paste(colour, (*corner, corner[0] + 128, corner[1] + 128))
    out = io.BytesIO()
    tile.convert(mode).save(out, kind)
    return out.getvalue()


def store(tile: bytes, media: str = "image/png"):  # noqa: ANN201
    """Return a store that has only the tile AT."""
    return lambda *at: (tile, media) if at == AT else None


def middle(tile: bytes) -> tuple[int, ...]:
    """Return the colour in the middle of a picture."""
    with Image.open(io.BytesIO(tile)) as p:
        assert p.size == (256, 256)
        return p.convert("RGB").getpixel((128, 128))


@pytest.mark.parametrize(
    ("x", "y", "colour"),
    [(10, 4, RED), (11, 4, GREEN), (10, 5, BLUE), (11, 5, WHITE)],
)
def test_each_closer_tile_is_its_own_quarter(
    x: int, y: int, colour: tuple[int, ...]
) -> None:
    got = c.closer(f"/tiles/map/4/{x}/{y}", 5, 21, store(quarters()))
    assert got is not None and got[1] == "image/png"
    assert middle(got[0]) == colour


def test_a_stored_tile_is_passed_on_unchanged() -> None:
    """A map may have more detail in one place than in the next."""
    tile = quarters("JPEG")
    got = c.closer("/tiles/map/3/5/2", 5, 21, store(tile, "image/jpeg"))
    assert got == (tile, "image/jpeg")


def test_several_zooms_closer_still_find_the_right_part() -> None:
    # Column 5, row 2 at zoom 3 starts at column 160, row 64 at zoom 8.
    for x, y, colour in ((160, 64, RED), (191, 64, GREEN), (160, 95, BLUE)):
        got = c.closer(f"/tiles/map/8/{x}/{y}", 5, 21, store(quarters()))
        assert got is not None and middle(got[0]) == colour


def test_a_photograph_stays_a_jpeg_and_a_palette_map_a_png() -> None:
    photo = c.closer("/tiles/map/4/10/4", 5, 21, store(quarters("JPEG"), "image/jpeg"))
    assert photo is not None and photo[1] == "image/jpeg"
    assert photo[0].startswith(b"\xff\xd8\xff")
    drawn = c.closer("/tiles/map/4/10/4", 5, 21, store(quarters("PNG", "P")))
    assert drawn is not None and middle(drawn[0]) == RED


@pytest.mark.parametrize(
    "path",
    [
        "/tiles/map/9/320/128",  # six zooms past the stored one
        "/tiles/map/4/0/0",  # outside the map
        "/tiles/map/4/16/4",  # no such column at zoom 4
        "/tiles/map/22/0/0",  # closer than any map is drawn
        "/tiles/other/4/10/4",
        "/tiles/../4/10/4",
        "/tiles/map/4/10/4/x",
    ],
)
def test_nothing_is_made_up_where_there_is_no_map(path: str) -> None:
    assert c.closer(path, 5, 21, store(quarters())) is None


@pytest.fixture
def served() -> Iterator[str]:
    """Serve a store whose map "away" fails, and "bad" is not a picture."""

    def stored(name: str, z: int, x: int, y: int) -> tuple[bytes, str] | None:
        if name == "away":
            raise urllib.error.URLError("connection refused")
        if name == "bad" and z < 4:
            return b"not a picture", "image/png"
        return store(quarters())(name, z, x, y)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), c.handler(5, 21, stored))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/tiles/"
    httpd.shutdown()


def test_it_answers_as_a_map_server_does(served: str) -> None:
    with urllib.request.urlopen(served + "map/4/10/4?v=1") as r:  # noqa: S310
        assert r.headers.get_content_type() == "image/png"
        assert middle(r.read()) == RED
        tag = r.headers["ETag"]
    again = urllib.request.Request(  # noqa: S310
        served + "map/4/10/4", headers={"If-None-Match": tag}
    )
    with pytest.raises(urllib.error.HTTPError) as kept:
        urllib.request.urlopen(again)  # noqa: S310
    assert kept.value.code == 304
    for path, code in (("map/4/0/0", 404), ("away/4/1/1", 502), ("bad/4/1/1", 502)):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(served + path)  # noqa: S310
        assert e.value.code == code


def test_a_tile_martin_does_not_have_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer(code: int):  # noqa: ANN202
        def ask(url: str, timeout: float) -> None:
            raise urllib.error.HTTPError(url, code, "", None, None)  # type: ignore[arg-type]

        return ask

    monkeypatch.setattr(c.urllib.request, "urlopen", answer(404))
    assert c.from_martin("map", 4, 1, 1) is None
    monkeypatch.setattr(c.urllib.request, "urlopen", answer(500))
    with pytest.raises(urllib.error.HTTPError):
        c.from_martin("map", 4, 1, 1)


class Counting:
    """A map stored to zoom 3, or deeper in one place, that counts what is asked."""

    def __init__(self, *more: tuple[str, int, int, int]) -> None:
        """Store the tile AT, and these."""
        self.has = {AT, *more}
        self.asked: list[tuple[str, int, int, int]] = []
        self.tile = quarters("JPEG")

    def __call__(self, *at: str | int) -> tuple[bytes, str] | None:
        """Answer as Martin does."""
        self.asked.append(at)  # type: ignore[arg-type]
        return (self.tile, "image/jpeg") if at in self.has else None


def serve(stored: Counting, clock: list[float], ends: int | None) -> Iterator[str]:
    """Serve it, with a clock the test moves."""
    made = c.handler(5, 21, stored, lambda _n: ends, lambda: clock[0])
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), made)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/tiles/map/"
    httpd.shutdown()


def fetch(url: str, tag: str = "") -> tuple[int, bytes, str]:
    """Ask for one tile, as a phone that may have it already."""
    ask = urllib.request.Request(url, headers={"If-None-Match": tag})  # noqa: S310
    try:
        with urllib.request.urlopen(ask) as r:  # noqa: S310
            assert "max-age" in r.headers["Cache-Control"]
            return r.status, r.read(), r.headers["ETag"]
    except urllib.error.HTTPError as e:
        return e.code, b"", ""


def test_a_screen_of_close_tiles_opens_the_stored_picture_once() -> None:
    stored, clock = Counting(), [0.0]
    for url in serve(stored, clock, 3):
        for x in range(160, 192):  # zoom 8, all inside the one stored tile
            assert fetch(f"{url}8/{x}/64")[0] == 200
        assert stored.asked == [AT]


def test_a_phone_keeps_an_enlarged_tile_only_a_minute() -> None:
    def keeps(url: str) -> str:
        with urllib.request.urlopen(url) as r:  # noqa: S310
            return str(r.headers["Cache-Control"])

    for url in serve(Counting(), [0.0], 3):
        assert keeps(f"{url}3/5/2") == "public, max-age=3600"
        assert keeps(f"{url}8/160/64") == "public, max-age=60"


def test_a_replaced_map_shows_within_a_minute() -> None:
    stored, clock = Counting(), [0.0]
    for url in serve(stored, clock, 3):
        _, old, tag = fetch(f"{url}4/10/4")
        assert fetch(f"{url}4/10/4", tag)[0] == 304
        stored.tile = quarters("PNG")
        clock[0] = c.KEEP_S + 1
        status, new, _ = fetch(f"{url}4/10/4", tag)
        assert status == 200 and new != old


def test_the_same_tile_is_not_made_again(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[int] = []
    real = c.enlarge
    monkeypatch.setattr(c, "enlarge", lambda *a: made.append(1) or real(*a))
    for url in serve(Counting(), [0.0], 3):
        tag = fetch(f"{url}4/10/4")[2]
        assert fetch(f"{url}4/10/4", tag)[0] == 304 and len(made) == 1
        # Another part of the same picture is another tile.
        assert fetch(f"{url}4/11/4", tag)[0] == 200


@pytest.mark.parametrize("ends", [4, None])
def test_the_requested_zoom_is_used_wherever_it_is_stored(ends: int | None) -> None:
    """A map is deeper in one place: there its own tile, elsewhere enlarged."""
    stored = Counting(("map", 4, 10, 4))
    for url in serve(stored, [0.0], ends):
        assert fetch(f"{url}4/10/4")[1] == stored.tile
        status, made, _ = fetch(f"{url}4/11/4")
        assert status == 200 and middle(made)[1] > 200  # the green quarter


def test_what_is_kept_in_memory_has_a_limit() -> None:
    asked: list[int] = []
    keep = c.keep(lambda n: asked.append(n) or n, 3, 60, lambda: 0.0)
    for n in (1, 2, 3, 1, 4, 1, 2):  # 4 pushes 2 out, the least recent
        assert keep(n) == n
    assert asked == [1, 2, 3, 4, 2]


def test_the_deepest_zoom_comes_from_martin(monkeypatch: pytest.MonkeyPatch) -> None:
    for body, want in (
        (b'{"maxzoom": 16}', 16),
        (b"{}", None),
        (b"[]", None),
        (b"not json", None),
    ):
        monkeypatch.setattr(
            c.urllib.request, "urlopen", lambda *_a, b=body, **_k: io.BytesIO(b)
        )
        assert c.martin_deepest("map") == want


# --- add-ons with sharper pictures (ftx_sharper.py, B-65) --------------------------

SHARPENED = "aor-270123-1200-imagery"


def one_colour(colour: tuple[int, ...]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (256, 256), colour).save(out, "PNG")
    return out.getvalue()


def test_a_close_view_comes_from_the_add_on_that_has_the_square() -> None:
    """One map on the phone: sharp where an add-on has it, enlarged elsewhere."""
    held = {
        (SHARPENED, 16, 100, 100): one_colour(RED),
        (SHARPENED, 16, 101, 100): one_colour(RED),
        ("aor-270123-1200-close2", 17, 200, 200): one_colour(GREEN),
        ("aor-270123-1200-close2", 18, 400, 400): one_colour(BLUE),
        ("aor-270123-1200-close4", 17, 202, 200): one_colour(WHITE),
    }
    ends = {
        SHARPENED: 16,
        "aor-270123-1200-close1": 18,
        "aor-270123-1200-close2": 18,
        # Not looked for past a missing one: they are installed in order.
        "aor-270123-1200-close4": 18,
    }

    def stored(*at: object) -> tuple[bytes, str] | None:
        tile = held.get(at)  # type: ignore[call-overload]
        return (tile, "image/png") if tile else None

    tile, deepest = c.with_addons(stored, ends.get, lambda: 0.0)

    def look(z: int, x: int, y: int) -> tuple[tuple[int, ...], int]:
        path = f"/tiles/{SHARPENED}/{z}/{x}/{y}"
        found = c.nearest(path, 5, 21, tile, deepest)
        assert found is not None
        return middle(found[0]), found[2]

    assert look(16, 100, 100) == (RED, 0)
    assert look(17, 200, 200) == (GREEN, 0)
    assert look(18, 400, 400) == (BLUE, 0)
    assert look(20, 1600, 1600) == (BLUE, 2)
    assert look(18, 404, 400) == (RED, 2)
    assert deepest(SHARPENED) == 18 and deepest("other") is None

    # The closest zoom of some squares; the first add-on had no photo that sharp.
    held["aor-270123-1200-fine2", 19, 800, 800] = one_colour(WHITE)
    ends["aor-270123-1200-fine2"] = 19
    tile, deepest = c.with_addons(stored, ends.get, lambda: 0.0)
    assert deepest(SHARPENED) == 19
    assert look(19, 800, 800) == (WHITE, 0) and look(20, 1601, 1600) == (WHITE, 1)
    # Beside it, and further out, what was there before.
    assert look(19, 801, 800) == (BLUE, 1) and look(18, 400, 400) == (BLUE, 0)
