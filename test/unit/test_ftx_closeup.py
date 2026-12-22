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
