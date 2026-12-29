"""The readable after-action record (Program Owner, 2026-12-18), from fixtures.

SIMULATED: synthetic rows standing in for OpenTAKServer's database. The
queries themselves ran against the lab's OpenTAKServer 1.8.4 database.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_record", ROOT / "os/ftx-2027-iec/ftx_record.py"
)
assert spec and spec.loader
rec = importlib.util.module_from_spec(spec)
sys.modules["ftx_record"] = rec
spec.loader.exec_module(rec)

POSITIONS = (
    "time_utc,callsign,device_uid,latitude,longitude,height_m,speed_mps,"
    "course_deg,battery,fix_source\n"
    "2027-01-23T15:00:00Z,ALPHA,uid-a,38.00,-98.00,400,,,90,GPS\n"
    "2027-01-23T15:01:00Z,ALPHA,uid-a,38.01,-98.01,401,1.2,45,89,GPS\n"
    "2027-01-23T15:00:30Z,BRAVO,uid-b,38.10,-98.10,500,,,,GPS\n"
    "2027-01-23T15:02:00Z,BRAVO,uid-b,999,-98.10,500,,,,GPS\n"
)
CHAT = (
    "time_utc,sender,sender_uid,room,message,latitude,longitude\n"
    '2027-01-23T15:03:00Z,ALPHA,uid-a,All Chat Rooms,"Checkpoint 2, all clear",,\n'
)


PINS = (
    "time_utc,callsign,sender,remarks,latitude,longitude,uid\n"
    "2027-01-23T15:04:00Z,<b>Cache</b>,BRAVO,water & food,38.05,-98.05,pin-1\n"
)


def fake_query(sql: str) -> str:
    if "FROM markers" in sql:
        return PINS
    return POSITIONS if "FROM points" in sql else CHAT


def test_the_record_opens_on_a_laptop_and_stays_root_only(tmp_path: Path) -> None:
    out = tmp_path / "record"
    counts = rec.export(out, fake_query, lambda: 0.0)
    assert counts == {
        "positions": 4,
        "chat messages": 1,
        "pins": 1,
        "callsigns with a track": 2,
    }
    assert out.stat().st_mode & 0o077 == 0
    for f in out.iterdir():
        assert f.stat().st_mode & 0o077 == 0, f
    assert sorted(p.name for p in out.iterdir()) == [
        "README.txt",
        "chat.csv",
        "pins.csv",
        "positions.csv",
        "positions.geojson",
        "report.html",
        "tracks.kml",
    ]
    assert "Checkpoint 2, all clear" in (out / "chat.csv").read_text()
    with pytest.raises(FileExistsError):
        rec.export(out, fake_query)  # never writes into an existing record


def test_coordinates_are_longitude_first_and_impossible_ones_dropped(
    tmp_path: Path,
) -> None:
    out = tmp_path / "record"
    rec.export(out, fake_query)
    geo = json.loads((out / "positions.geojson").read_text())
    assert len(geo["features"]) == 3  # the latitude 999 row is dropped
    assert geo["features"][0]["geometry"]["coordinates"] == [-98.0, 38.0]
    kml = ET.parse(out / "tracks.kml").getroot()  # noqa: S314 - written by this test
    ns = {"k": rec.KML_NS}
    marks = {
        m.find("k:name", ns).text: m.find("k:LineString/k:coordinates", ns).text
        for m in kml.iter(f"{{{rec.KML_NS}}}Placemark")
    }
    assert marks == {"ALPHA": "-98.0,38.0 -98.01,38.01", "BRAVO": "-98.1,38.1"}


def test_only_a_devices_own_positions_count_and_the_query_is_read_only() -> None:
    assert "p.uid = p.device_uid" in rec.POSITIONS_SQL  # not markers it dropped
    for sql in (rec.POSITIONS_SQL, rec.CHAT_SQL):
        assert sql.lstrip().upper().startswith("SELECT")


def test_times_are_utc_wherever_the_node_is() -> None:
    # PostgreSQL stores OpenTAKServer's UTC times in the node's own time zone, so
    # a record made in Denver was 7 hours early and still said UTC (BB-106).
    for sql, column in ((rec.POSITIONS_SQL, "p"), (rec.CHAT_SQL, "g")):
        assert (
            f"to_char({column}.timestamp AT TIME ZONE current_setting('TimeZone')"
            " AT TIME ZONE 'UTC'," in " ".join(sql.split())
        )


def test_the_label_is_in_the_record_only_when_set(tmp_path: Path) -> None:
    rec.export(tmp_path / "a", fake_query, lambda: 0.0, label="EXERCISE")
    rec.export(tmp_path / "b", fake_query, lambda: 0.0)
    assert (tmp_path / "a/README.txt").read_text().startswith("EXERCISE\n")
    assert b"EXERCISE FTX" in (tmp_path / "a/tracks.kml").read_bytes()
    for name in ("README.txt", "tracks.kml"):
        assert b"EXERCISE" not in (tmp_path / "b" / name).read_bytes().split(b"(")[0]


def test_a_report_that_fails_does_not_cost_the_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*_a: object) -> bytes:
        raise RuntimeError("no map")

    rec.export(tmp_path / "r", fake_query, lambda: 0.0, broken)
    assert (tmp_path / "r/chat.csv").exists() and (tmp_path / "r/README.txt").exists()
    assert not (tmp_path / "r/report.html").exists()
    assert "report.html not written" in capsys.readouterr().err
