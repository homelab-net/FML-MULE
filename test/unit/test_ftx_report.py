"""The one-page exercise report (ftx_report.py), from synthetic rows."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_report as rp  # noqa: E402

PNG = b"\x89PNG-tile"


def row(minute: int, name: str, lat: object, lon: object, **more: str) -> dict:
    at = f"2027-01-23T{15 + minute // 60}:{minute % 60:02}:00Z"
    place = {"latitude": str(lat), "longitude": str(lon)}
    return {"time_utc": at, "callsign": name, **place, **more}


def page(positions: list, chat: list = (), pins: list = (), **k: object) -> str:  # type: ignore[assignment]
    return rp.page("Ex", positions, chat, pins, local=time.gmtime, **k).decode()


def test_it_says_who_was_where_and_when() -> None:
    walk = [row(m, "ALPHA", 38 + m / 1e4, -98) for m in range(120)]
    body = page([*walk, row(30, "BRAVO", 38.001, -98.002)])
    alpha = body.split("ALPHA</h3>")[1].split("</div>")[0]
    assert "15:00 to 16:59" in alpha
    listed = re.findall(r"<td>(\d\d:\d\d)</td><td>([\d., -]+)</td>", alpha)
    assert len(listed) == rp.TIMES_EACH
    assert listed[0] == ("15:00", "38.00000, -98.00000")
    assert listed[-1] == ("16:59", "38.01190, -98.00000")
    assert "Saturday 23 January 2027, 15:00 to 16:59 (" in body
    assert "2 people with a position" in body


def test_someone_who_stays_put_gets_one_line() -> None:
    body = page([row(m, "BASE", 38 + m / 1e7, -98) for m in range(60)])
    assert len(re.findall(r"<td>\d\d:\d\d</td>", body)) == 1
    assert "15:00 to 15:59" in body


def test_what_people_typed_cannot_become_part_of_the_page() -> None:
    bad = "<script>x</script>"
    who = row(0, bad, 38, -98)
    said = {**who, "sender": bad, "room": bad, "message": bad}
    body = page([who], [said], [{**who, "sender": bad, "remarks": bad}], label=bad)
    assert "<script" not in body and body.count("&lt;script&gt;") >= 9


def test_it_needs_nothing_from_a_network() -> None:
    body = page([row(0, "A", 38, -98)], tile=lambda _z, _x, _y: PNG)
    assert "data:image/png;base64," in body
    assert not re.search(r"(src|href)=\"(?!data:)", body)
    assert "http" not in body.replace("http-equiv", "")


def test_every_place_is_inside_the_picture_and_tiles_are_few() -> None:
    for span in (0.0, 0.01, 0.4):
        asked: list[tuple[int, int, int]] = []

        def tile(z: int, x: int, y: int, seen: list = asked) -> bytes | None:
            seen.append((z, x, y))
            return None

        ends = [row(0, "A", -span / 3, -span), row(1, "B", span / 3 + 0.1, span + 0.1)]
        page(ends, tile=tile)
        fixes = [f for r in ends if (f := rp.fix(r))]
        v = rp.view(fixes)
        for f in fixes:
            x, y = v.at(f)
            assert 0 <= x <= v.width and 0 <= y <= v.height
        assert len(asked) <= rp.TILES_ACROSS**2


def test_one_wrong_position_does_not_shrink_the_map() -> None:
    walk = [row(m, "ALPHA", 38 + m / 1e4, -98) for m in range(20)]
    lost = [row(5, "BRAVO", 0.02, 0.02)]
    body = page([*walk, *lost], pins=[row(6, "Cache", 38.001, -98)])
    assert "1 place over 100 km from the rest not on the map" in body
    drawing = body.split("<svg")[1].split("</svg>")[0]
    assert ">1</text>" in drawing and ">2</text>" not in drawing
    assert " km</text>" not in drawing  # the scale bar is in metres
    assert "BRAVO</h3>" in body and "0.02000, 0.02000" in body
    assert "over 100 km" not in page(walk)


def test_a_silence_breaks_the_line() -> None:
    fixes = [f for m in (0, 1, 30, 31) if (f := rp.fix(row(m, "A", 38 + m, -98)))]
    assert re.sub(r"[-\d. ]", "", rp.line(rp.view(fixes), fixes)) == "MLML"


def test_unusable_rows_and_an_empty_record() -> None:
    bad = [row(0, "A", 0, 0), row(0, "A", "", 1), row(0, "A", 99, 1)]
    bad += [{**row(0, "A", 1, 1), "time_utc": "yesterday"}, row(0, "A", "nan", 1)]
    assert rp.tracks(bad) == {}
    assert "No positions were recorded" in page(bad)
    assert "No messages or positions" in page([])


def test_long_lists_say_what_is_left_out() -> None:
    said = [{**row(0, "A", 1, 1), "message": f"m{i}!"} for i in range(rp.CHAT_ROWS + 5)]
    body = page([], said)
    assert "m4!" not in body and "m5!" in body
    assert f"The newest {rp.CHAT_ROWS} of {rp.CHAT_ROWS + 5} messages" in body


def test_the_label_is_at_the_top_and_bottom_or_nowhere() -> None:
    assert page([], label="EXERCISE").count(">EXERCISE<") == 2
    assert 'class="label"' not in page([])


def test_names_for_many_pins() -> None:
    assert [rp.letter(i) for i in (0, 25, 26, 52)] == ["A", "Z", "AA", "BA"]
