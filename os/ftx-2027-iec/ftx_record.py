#!/usr/bin/env python3
"""Export the exercise record as files a laptop opens: positions and chat.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Program Owner,
2026-12-18: a readable after-action record ("Y"), kept on the TAK host for 30
days after the exercise. Runs as root on the TAK host and reads OpenTAKServer's
own database read-only, as the postgres user, with psql's copy command.

Usage:
  sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_record.py [--out DIR]

It writes, in a new directory under /root that only root can read:
  positions.csv     every position each device reported: time (UTC),
                    callsign, latitude, longitude, height, speed, course,
                    battery and where the fix came from
  chat.csv          every chat message: time (UTC), sender, room or
                    recipient, text, and the position sent with it if any
  pins.csv          every pin still on the map: when it last changed (UTC), name,
                    who made it, notes and place
  report.html       one page with a map, for a phone or a printer (ftx_report.py)
  tracks.kml        one track per callsign, for Google Earth or ATAK
  positions.geojson the same positions, for QGIS or a web map
  README.txt        what each file holds and how many rows

It holds participants' names, positions and words: treat it as the exercise
record the recording notice describes (EXERCISE-CARDS.md section 2).
Pins that were deleted, files and data packages are not included.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftx_look  # noqa: E402
import ftx_report  # noqa: E402

CONF = Path("/etc/fml-ftx")
MAPS = Path("/var/lib/fml-ftx/maps")

#: OpenTAKServer 1.8.4's tables (models/Point.py "points", models/EUD.py
#: "euds", models/GeoChat.py "geochat", models/Chatrooms.py "chatrooms"). A
#: device's own position is a point whose uid is the device's uid; a marker it
#: dropped has another uid.
#: The columns are "timestamp without time zone". PostgreSQL turned the UTC times
#: OpenTAKServer gave it into its own TimeZone, the node's, when it stored them.
POSITIONS_SQL = """
SELECT to_char(p.timestamp AT TIME ZONE current_setting('TimeZone')
                 AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS time_utc,
       e.callsign, p.device_uid, p.latitude, p.longitude, p.hae AS height_m,
       p.speed AS speed_mps, p.course AS course_deg, p.battery,
       p.location_source AS fix_source
  FROM points p LEFT JOIN euds e ON e.uid = p.device_uid
 WHERE p.uid = p.device_uid AND p.latitude IS NOT NULL
 ORDER BY p.timestamp, p.id
"""
CHAT_SQL = """
SELECT to_char(g.timestamp AT TIME ZONE current_setting('TimeZone')
                 AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS time_utc,
       e.callsign AS sender, g.sender_uid,
       COALESCE(c.name, g.chatroom_id) AS room, g.remarks AS message,
       p.latitude, p.longitude
  FROM geochat g
  LEFT JOIN euds e ON e.uid = g.sender_uid
  LEFT JOIN chatrooms c ON c.id = g.chatroom_id
  LEFT JOIN points p ON p.id = g.point_id
 ORDER BY g.timestamp, g.uid
"""
#: models/Marker.py "markers"; its point row holds the time and place.
PINS_SQL = """
SELECT to_char(p.timestamp AT TIME ZONE current_setting('TimeZone')
                 AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS time_utc,
       m.callsign, COALESCE(e.callsign, m.parent_callsign) AS sender,
       m.remarks, p.latitude, p.longitude, m.uid
  FROM markers m
  JOIN points p ON p.id = m.point_id
  LEFT JOIN euds e ON e.uid = m.parent_uid
 ORDER BY p.timestamp, m.id
"""
KML_NS = "http://www.opengis.net/kml/2.2"


def query_csv(sql: str) -> str:
    """Run one read-only query against the ots database; return CSV text."""
    one_line = " ".join(sql.split())
    return subprocess.run(  # noqa: S603 - fixed query, no user input
        [
            "/usr/sbin/runuser",
            "-u",
            "postgres",
            "--",
            "psql",
            "-d",
            "ots",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "SET default_transaction_read_only = on",
            "-c",
            f"\\copy ({one_line}) TO STDOUT WITH CSV HEADER",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split("\n", 1)[1]  # psql prints "SET" first


def rows(text: str) -> list[dict[str, str]]:
    """Parse CSV text with a header row."""
    return list(csv.DictReader(io.StringIO(text)))


def _coords(row: dict[str, str]) -> tuple[float, float] | None:
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def to_geojson(positions: Iterable[dict[str, str]]) -> dict[str, object]:
    """Return the positions as a GeoJSON FeatureCollection (RFC 7946)."""
    features = []
    for row in positions:
        where = _coords(row)
        if where is None:
            continue
        lat, lon = where
        props = {k: v for k, v in row.items() if k not in ("latitude", "longitude")}
        features.append(
            {
                "type": "Feature",
                # RFC 7946 section 3.1.1: "longitude, latitude", in that order.
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def to_kml(positions: Iterable[dict[str, str]], label: str = "") -> bytes:
    """Return one KML track per callsign: a line in time order and its points."""
    by_name: dict[str, list[tuple[str, float, float]]] = {}
    for row in positions:
        where = _coords(row)
        if where is None:
            continue
        name = row.get("callsign") or row.get("device_uid") or "unknown"
        by_name.setdefault(name, []).append((row.get("time_utc", ""), *where))
    ET.register_namespace("", KML_NS)
    kml = ET.Element(f"{{{KML_NS}}}kml")
    doc = ET.SubElement(kml, f"{{{KML_NS}}}Document")
    ET.SubElement(doc, f"{{{KML_NS}}}name").text = " ".join(
        filter(None, (label, "FTX exercise tracks"))
    )
    for name in sorted(by_name):
        points = sorted(by_name[name])
        mark = ET.SubElement(doc, f"{{{KML_NS}}}Placemark")
        ET.SubElement(mark, f"{{{KML_NS}}}name").text = name
        span = ET.SubElement(mark, f"{{{KML_NS}}}TimeSpan")
        ET.SubElement(span, f"{{{KML_NS}}}begin").text = points[0][0]
        ET.SubElement(span, f"{{{KML_NS}}}end").text = points[-1][0]
        geom = ET.SubElement(mark, f"{{{KML_NS}}}LineString")
        # KML 2.2: coordinates are "longitude,latitude[,altitude]".
        ET.SubElement(geom, f"{{{KML_NS}}}coordinates").text = " ".join(
            f"{lon},{lat}" for _t, lat, lon in points
        )
    return ET.tostring(kml, xml_declaration=True, encoding="UTF-8")


def report(
    positions: list[dict[str, str]],
    chat: list[dict[str, str]],
    pins: list[dict[str, str]],
    conf: Path = CONF,
    maps: Path = MAPS,
) -> bytes:
    """Return the one-page report, with this node's own map and exercise name."""
    import ftx_setup
    import yaml

    label = ftx_look.marking(conf / "deployment.yml")
    try:
        name = str(yaml.safe_load((conf / "deployment.yml").read_text())["name"])
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        name = "FTX exercise"
    tile = ftx_setup.local_tile(maps)
    return ftx_report.page(name, positions, chat, pins, tile, label)


def export(
    out: Path,
    query: Callable[[str], str] = query_csv,
    now: Callable[[], float] = time.time,
    report: Callable[..., bytes] = report,
    label: str = "",
) -> dict[str, int]:
    """Write the record into out, root-only; return the row counts."""
    positions_text, chat_text = query(POSITIONS_SQL), query(CHAT_SQL)
    pins_text = query(PINS_SQL)
    positions, chat, pins = rows(positions_text), rows(chat_text), rows(pins_text)
    out.mkdir(mode=0o700, parents=True)
    os.chmod(out, 0o700)
    files = {
        "positions.csv": positions_text.encode(),
        "chat.csv": chat_text.encode(),
        "pins.csv": pins_text.encode(),
        "tracks.kml": to_kml(positions, label),
        "positions.geojson": (json.dumps(to_geojson(positions)) + "\n").encode(),
    }
    counts = {
        "positions": len(positions),
        "chat messages": len(chat),
        "pins": len(pins),
        "callsigns with a track": len({r.get("callsign") for r in positions}),
    }
    try:
        files["report.html"] = report(positions, chat, pins)
    except Exception as e:  # a picture must not cost the record
        print(f"report.html not written: {type(e).__name__}: {e}", file=sys.stderr)
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now()))
    files["README.txt"] = (
        (f"{label}\n" if label else "")
        + f"FTX exercise record, exported {stamp} from the TAK host.\n"
        "It holds participants' names, positions and words; keep it as the\n"
        "recording notice says (EXERCISE-CARDS.md section 2).\n\n"
        + "".join(f"{k}: {v}\n" for k, v in counts.items())
        + "\npositions.csv      each position a device reported, UTC\n"
        "chat.csv           each chat message, UTC, with its position if sent\n"
        "pins.csv           each pin still on the map, UTC\n"
        "report.html        one page with a map; open it on a phone or print it\n"
        "tracks.kml         one track per callsign (Google Earth, ATAK)\n"
        "positions.geojson  the positions for QGIS or a web map\n"
    ).encode()
    for name, data in files.items():
        path = out / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    return counts


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--out",
        type=Path,
        default=Path("/root")
        / time.strftime("ftx-record-%Y%m%d-%H%M%S", time.gmtime()),
    )
    a = p.parse_args(argv)
    if os.geteuid() != 0:
        raise SystemExit("run as root on the TAK host")
    counts = export(a.out, label=ftx_look.marking())
    print(f"wrote {a.out}: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
