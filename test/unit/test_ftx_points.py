"""The places download: what is asked for, what is kept, what a failure loses.

Every source here is a fake that answers as the real one did on 2026-12-22
(docs/evidence/TBR-DATA-01/2026-12-22-places-download.md). The area is the
synthetic Kansas point; every name is invented.
"""

from __future__ import annotations

import http.client
import io
import json
import sys
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"))
import ftx_points as fp

BOX = (-98.94, 37.31, -97.10, 38.75)
INSIDE, OUTSIDE = (38.0, -98.0), (38.9, -98.0)
NS = {"k": "http://www.opengis.net/kml/2.2"}
FAA_HEAD = (
    "EFF_DATE,SITE_NO,SITE_TYPE_CODE,STATE_CODE,ARPT_ID,CITY,ARPT_NAME,"
    "FACILITY_USE_CODE,LAT_DECIMAL,LONG_DECIMAL,ARPT_STATUS,MEDICAL_USE_FLAG"
)


def row(service: fp.Service, n: int, at: tuple = INSIDE, **has: object) -> dict:
    """Return one ArcGIS record, as the service lays it out."""
    known = {service.ident: f"R{n}", service.name: f"Place {n}"}
    if service.confirms:
        known[service.confirms] = "01"
    return {"attributes": known | has, "geometry": {"y": at[0], "x": at[1]}}


def faa_zip(*rows: str) -> bytes:
    """Return FAA's file, with the contacts file nothing may open."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("APT_BASE.csv", "\ufeff" + "\n".join([FAA_HEAD, *rows]))
        z.writestr("APT_CON.csv", "NAME,PHONE\nEXAMPLE PERSON,555-0100\n")
    return out.getvalue()


class Sources:
    """Every source at once; answers holds what a URL's start gives."""

    def __init__(self, **answers: object) -> None:
        """Start with each ArcGIS list holding one place inside the area."""
        self.asked: list[tuple[str, str]] = []
        self.osm: object = {"elements": []}
        self.faa: object = faa_zip()
        self.lists: dict[str, object] = {
            s.url: [row(s, 1)] for x in fp.LAYERS for s in x.services
        }
        vars(self).update(answers)

    def __call__(self, url: str, body: bytes | None) -> bytes:
        """Answer one request, raising what is an exception."""
        self.asked.append((url, (body or b"").decode()))
        base = url.split("/query?")[0]
        answer = self.osm if url in fp.OVERPASS else self.lists.get(base, self.faa)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, bytes):
            return answer
        if isinstance(answer, list):
            q = urllib.parse.parse_qs(url.split("?")[1])
            at, most = int(q["resultOffset"][0]), int(q["resultRecordCount"][0])
            answer = {"features": answer[at : at + most]}
        return json.dumps(answer).encode()


def url(kind: str) -> str:
    """Return a kind's first service address."""
    return fp.BY_ID[kind].services[0].url


def test_the_kinds_are_the_thirteen_approved_in_two_tiers() -> None:
    tiers = {1: set(), 2: set()}
    for x in fp.LAYERS:
        tiers[x.tier].add(x.ident)
    assert tiers == {
        1: {
            "hospitals", "clinics", "pharmacies", "fire-ems", "airfields",
            "food", "fuel", "water-points", "dams",
        },
        2: {"police", "water-plants", "wastewater", "schools"},
    }  # fmt: skip


def test_only_ticked_kinds_are_asked_for() -> None:
    src = Sources()
    found, failed = fp.gather(["police"], BOX, src)
    assert set(found) == {"police"} and not failed
    assert [u.split("/query?")[0] for u, _ in src.asked] == [url("police")]


def test_sources_are_told_whole_degrees_and_the_node_cuts_the_square() -> None:
    src = Sources(osm={"elements": [node(1, *INSIDE), node(2, *OUTSIDE)]})
    s = fp.BY_ID["police"].services[0]
    src.lists[s.url] = [row(s, 1), row(s, 2, OUTSIDE)]
    found, _ = fp.gather(["police", "fuel"], BOX, src)
    assert [p.ident for p in found["police"]] == ["usgs-nsd:R1"]
    assert [p.ident for p in found["fuel"]] == ["osm:node/1"]
    sent = " ".join(urllib.parse.unquote_plus(u + b) for u, b in src.asked)
    assert "-99.000000,37.000000,-97.000000,39.000000" in sent
    assert "[bbox:37.000000,-99.000000,39.000000,-97.000000]" in sent
    for edge in BOX:
        assert f"{edge:.2f}" not in sent


def node(n: int, lat: float, lon: float, **tags: str) -> dict:
    """Return one OpenStreetMap node."""
    tags = tags or {"amenity": "fuel"}
    return {"type": "node", "id": n, "lat": lat, "lon": lon, "tags": tags}


def test_a_list_longer_than_a_page_is_read_to_its_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fp, "PAGE_ROWS", 2)
    s = fp.BY_ID["police"].services[0]
    src = Sources()
    src.lists[s.url] = [row(s, n) for n in range(5)]
    found, _ = fp.gather(["police"], BOX, src)
    assert len(found["police"]) == 5


@pytest.mark.parametrize(
    "bad",
    [
        {"error": {"code": 400}},
        {"features": [None]},
        {"features": "none"},
        b"<html>Down for maintenance</html>",
        b'{"features": [',
        http.client.IncompleteRead(b"half"),
        TimeoutError("timed out"),
    ],
)
def test_a_bad_answer_loses_only_its_own_kind(bad: object) -> None:
    src = Sources()
    src.lists[url("police")] = bad
    found, failed = fp.gather(["hospitals", "police"], BOX, src)
    # Police and fire share a server, so the fake answers both; hospitals do not.
    assert set(failed) == {"police"} and failed["police"]
    assert len(found["hospitals"]) == 1


def test_a_kind_from_two_lists_needs_both() -> None:
    src = Sources()
    src.lists[fp.BY_ID["clinics"].services[1].url] = TimeoutError("timed out")
    found, failed = fp.gather(["clinics"], BOX, src)
    assert not found and set(failed) == {"clinics"}


def test_a_clinic_on_both_lists_shows_once() -> None:
    a, b = fp.BY_ID["clinics"].services
    src = Sources()
    src.lists[a.url] = [row(a, 1, **{a.name: "EXAMPLE CLINIC"})]
    src.lists[b.url] = [row(b, 2, (38.0001, -98.0), **{b.name: "Example Clinic"})]
    found, _ = fp.gather(["clinics"], BOX, src)
    assert [p.ident for p in found["clinics"]] == ["cms:R1"]


def test_an_incomplete_openstreetmap_answer_tries_the_next_server() -> None:
    asked = []

    def fetch(server: str, _body: bytes | None) -> bytes:
        asked.append(server)
        answer = {"elements": [node(len(asked), *INSIDE)]}
        if len(asked) == 1:
            answer["remark"] = "runtime error: Query timed out"
        return json.dumps(answer).encode()

    found, failed = fp.gather(["fuel"], BOX, fetch)
    assert asked == list(fp.OVERPASS) and not failed
    assert [p.ident for p in found["fuel"]] == ["osm:node/2"]


def test_openstreetmap_down_loses_its_kinds_and_no_other() -> None:
    src = Sources(osm=ConnectionResetError("reset"))
    found, failed = fp.gather(["fuel", "water-plants", "police"], BOX, src)
    assert set(failed) == {"fuel", "water-plants"} and set(found) == {"police"}


def test_each_openstreetmap_place_goes_to_its_own_kind() -> None:
    way = {"type": "way", "id": 7, "center": {"lat": 38.0, "lon": -98.0}}
    src = Sources(
        osm={
            "elements": [
                way | {"tags": {"man_made": "water_works", "name": "Example Plant"}},
                node(8, *INSIDE, natural="spring", drinking_water="no"),
            ]
        }
    )
    found, _ = fp.gather(["water-plants", "water-points"], BOX, src)
    assert [(p.ident, p.name) for p in found["water-plants"]] == [
        ("osm:way/7", "Example Plant")
    ]
    assert "Marked not for drinking" in found["water-points"][0].details


def test_airports_keep_public_and_hospital_ones_and_no_contacts() -> None:
    at = f"{INSIDE[0]},{INSIDE[1]}"
    rows = (
        f"2026/11/26,1.0,A,KS,AAA,TOWN,EXAMPLE FIELD,PU,{at},O,",
        f"2026/11/26,1.0,H,KS,BBB,TOWN,EXAMPLE HOSPITAL,PR,{at},O,",
        f"2026/11/26,2.0,H,KS,CCC,TOWN,EXAMPLE PAD,PR,{at},O,Y",
        f"2026/11/26,3.0,A,KS,DDD,TOWN,PERSONS STRIP,PR,{at},O,",
        f"2026/11/26,4.0,A,KS,EEE,TOWN,SHUT FIELD,PU,{at},CP,",
        f"2026/11/26,5.0,A,KS,FFF,TOWN,FAR FIELD,PU,{OUTSIDE[0]},{OUTSIDE[1]},O,",
    )
    found, _ = fp.gather(["airfields"], BOX, Sources(faa=faa_zip(*rows)))
    assert {p.ident for p in found["airfields"]} == {"faa:1.0A", "faa:1.0H", "faa:2.0H"}
    text = fp.kml(fp.BY_ID["airfields"], found["airfields"], "2026-12-22", "x")
    assert "555-0100" not in text and "EXAMPLE PERSON" not in text


def test_airport_editions_roll_over_and_fall_back_one() -> None:
    first, second = fp.FAA_EDITION, fp.FAA_EDITION + fp.FAA_EVERY
    eve = second - timedelta(days=1)
    assert "26_Nov_2026" in fp.faa_editions(first)[0]
    assert "26_Nov_2026" in fp.faa_editions(eve)[0]
    assert ["24_Dec_2026" in u for u in fp.faa_editions(second)] == [True, False]
    asked = []

    def fetch(address: str, _body: bytes | None) -> bytes:
        asked.append(address)
        if len(asked) == 1:
            raise urllib.error.HTTPError(address, 404, "no", None, None)  # type: ignore[arg-type]
        return faa_zip()

    found, failed = fp.gather(["airfields"], BOX, fetch, today=lambda: second)
    assert not failed and found == {"airfields": []}
    assert asked == fp.faa_editions(date(2026, 12, 24))


def test_a_hospital_with_no_type_is_marked_not_confirmed() -> None:
    s = fp.BY_ID["hospitals"].services[0]
    src = Sources()
    src.lists[s.url] = [row(s, 1), row(s, 2, **{s.confirms: None})]
    found, _ = fp.gather(["hospitals"], BOX, src)
    assert [p.name for p in found["hospitals"]] == [
        "Place 1",
        "Place 2 (not confirmed open)",
    ]


def test_the_layer_names_its_area_date_source_and_ids_and_no_phone() -> None:
    s = fp.BY_ID["hospitals"].services[0]
    src = Sources()
    name = "A & B <Example>\x0b"
    src.lists[s.url] = [row(s, 1, **{s.name: name, "PHONE_NUM": "555-0100"})]
    found, _ = fp.gather(["hospitals"], BOX, src)
    text = fp.kml(
        fp.BY_ID["hospitals"], found["hospitals"], "2026-12-22", fp.area_label(BOX)
    )
    doc = ET.fromstring(text)  # noqa: S314 (made here)
    assert (
        doc.findtext("k:Document/k:name", "", NS)
        == "1 Hospitals, 38.03 N 98.02 W, 2026-12-22"
    )
    mark = doc.find("k:Document/k:Placemark", NS)
    assert mark is not None
    assert mark.findtext("k:name", "", NS) == "A & B <Example>"
    about = mark.findtext("k:description", "", NS)
    assert "ID cms:R1" in about and "Downloaded 2026-12-22" in about
    assert s.credit in about and "555-0100" not in text
    assert mark.findtext("k:Point/k:coordinates", "", NS) == "-98.000000,38.000000"


def test_a_busy_server_is_tried_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    tries, slept = [], []

    def urlopen(_request: object, timeout: float) -> io.BytesIO:
        tries.append(timeout)
        if len(tries) == 1:
            raise urllib.error.HTTPError("u", 429, "busy", None, None)  # type: ignore[arg-type]
        return io.BytesIO(b"answer")

    monkeypatch.setattr(fp.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(fp.time, "sleep", slept.append)
    assert fp.fetch_http("https://example.invalid/") == b"answer"
    assert slept == [fp.RETRY_S]
