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
    known = dict.fromkeys(service.ident.split(","), f"R{n}")
    known[service.name] = f"Place {n}"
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


def fcc_zip(*towers: tuple[str, str, int, str], signed: str = "Example") -> bytes:
    """Return FCC's file: number, status, degrees north, and type, for each."""
    spots, built = [], []
    for number, status, north, kind in towers:
        at = f"T|{north}|0|0.0|N||98|0|0.0|W||"
        spots.append(f"CO|REG|A1|{number}|id{number}|{at}")
        # The centre of a group of towers, which is not a tower.
        spots.append(
            f"CO|REG|A1|{number}|id{number}|A{at[1:].replace('98|0', '97|30')}"
        )
        has = ["RA", "REG", "A1", number, f"id{number}", *[""] * 44]
        has[8], has[15], has[17] = status, signed, signed
        has[23:26], has[30], has[32] = ["1 Example Rd", "Example", "KS"], "60.5", kind
        built.append("|".join(has))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("CO.dat", "\n".join([*spots, "CO|REG|A1|9|id9|T|||||||||||"]))
        z.writestr("RA.dat", "\n".join(built))
        z.writestr("EN.dat", f"EN|{signed}")
    return out.getvalue()


class Sources:
    """Every source at once; answers holds what a URL's start gives."""

    def __init__(self, **answers: object) -> None:
        """Start with each ArcGIS list holding one place inside the area."""
        self.asked: list[tuple[str, str]] = []
        self.osm: object = {"elements": []}
        self.faa: object = faa_zip()
        self.fcc: object = fcc_zip(("1", "C", 38, "TOWER"))
        self.lists: dict[str, object] = {
            s.url: [row(s, 1)]
            for x in fp.LAYERS
            for s in (*x.services, *([x.backup] if x.backup else []))
        }
        vars(self).update(answers)

    def __call__(self, url: str, body: bytes | None) -> bytes:
        """Answer one request, raising what is an exception."""
        self.asked.append((url, (body or b"").decode()))
        base = url.split("/query?")[0]
        answer = self.lists.get(base, self.faa)
        if url in fp.OVERPASS or url == fp.FCC_FILE:
            answer = self.osm if url in fp.OVERPASS else self.fcc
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


def test_the_kinds_are_the_ones_approved_in_three_tiers() -> None:
    tiers: dict[int, set[str]] = {1: set(), 2: set(), 3: set()}
    for x in fp.LAYERS:
        tiers[x.tier].add(x.ident)
    assert tiers == {
        1: {
            "hospitals", "clinics", "pharmacies", "fire-ems", "airfields",
            "food", "fuel", "water-points", "dams", "chemicals", "shelters",
        },
        2: {
            "police", "water-plants", "wastewater", "schools", "nursing-homes",
            "prisons", "aid-hubs", "hardware", "boat-launches",
        },
        3: {"campgrounds", "trailheads", "bridges", "power-plants", "towers"},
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
    assert set(failed) == {"police"} and failed["police"]
    assert len(found["hospitals"]) == 1


def test_one_of_two_lists_down_keeps_the_other_and_says_incomplete() -> None:
    src = Sources()
    src.lists[fp.BY_ID["clinics"].services[1].url] = TimeoutError("timed out")
    found, failed = fp.gather(["clinics"], BOX, src)
    assert [p.ident for p in found["clinics"]] == ["cms:R1"]
    assert failed == {"clinics": "timed out"}
    text = fp.kml(fp.BY_ID["clinics"], found["clinics"], "2026-12-22", "x", True)
    assert "may be incomplete" in text


def test_a_lost_fire_list_adds_its_backup_to_the_ambulance_stations() -> None:
    src = Sources()
    fire, ambulance = fp.BY_ID["fire-ems"].services
    # In one building: a fire house and its ambulances are two places.
    src.lists[ambulance.url] = [row(ambulance, 7)]
    src.lists[fire.url] = TimeoutError("timed out")
    found, _ = fp.gather(["fire-ems"], BOX, src)
    assert {p.ident for p in found["fire-ems"]} == {"usgs-nsd:R1", "usgs-nsd:R7"}
    # And with the ambulance server down, the fire stations stay.
    src = Sources()
    src.lists[ambulance.url] = src.lists[fp.BY_ID["fire-ems"].backup.url] = (  # type: ignore[union-attr]
        TimeoutError("timed out")
    )
    found, _ = fp.gather(["fire-ems"], BOX, src)
    assert [p.ident for p in found["fire-ems"]] == ["usgs-nsd:R1"]


def test_a_federal_list_adds_only_what_volunteers_have_not_mapped() -> None:
    src = Sources(osm={"elements": [node(1, *INSIDE, amenity="pharmacy")]})
    snap = fp.BY_ID["pharmacies"].services[0]
    # The first is 50 m from the mapped one; the second is 2 km away.
    src.lists[snap.url] = [row(snap, 1, (38.0005, -98.0)), row(snap, 2, (38.02, -98.0))]
    found, failed = fp.gather(["pharmacies"], BOX, src)
    assert {p.ident for p in found["pharmacies"]} == {"osm:node/1", "usda-snap:R2"}
    assert not failed
    # Near is near on both sides of a rounding line.
    src.osm = {"elements": [node(1, 38.00049, -98.0, amenity="pharmacy")]}
    src.lists[snap.url] = [row(snap, 1, (38.00051, -98.0)), row(snap, 2, (38.02, -98))]
    found, _ = fp.gather(["pharmacies"], BOX, src)
    assert {p.ident for p in found["pharmacies"]} == {"osm:node/1", "usda-snap:R2"}
    # Either one down leaves the other, and says so.
    src.osm = ConnectionResetError("reset")
    found, failed = fp.gather(["pharmacies"], BOX, src)
    assert len(found["pharmacies"]) == 2 and set(failed) == {"pharmacies"}


def test_fuel_falls_back_to_tanks_that_may_not_sell_it() -> None:
    src = Sources(osm=ConnectionResetError("reset"))
    found, failed = fp.gather(["fuel"], BOX, src)
    assert [p.ident for p in found["fuel"]] == ["epa-ust:R1"]
    assert "It may not sell fuel." in found["fuel"][0].details[0]
    assert set(failed) == {"fuel"}


def test_a_shelter_never_reads_as_open() -> None:
    src = Sources()
    shelters = fp.BY_ID["shelters"]
    for lost in (False, True):
        if lost:
            src.lists[url("shelters")] = TimeoutError("timed out")
        found, _ = fp.gather(["shelters"], BOX, src)
        assert "Not known to be open" in " ".join(found["shelters"][0].details)
    assert "None is known to be open" in shelters.note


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
    found, failed = fp.gather(["hardware", "water-plants", "police"], BOX, src)
    assert set(failed) == {"hardware", "water-plants"} and set(found) == {"police"}


def test_every_kind_has_a_second_place_to_ask() -> None:
    # OpenStreetMap's own kinds have its two servers.
    alone = {x.ident for x in fp.LAYERS if not (x.backup or x.osm_backup or x.osm)}
    assert not alone and len(fp.OVERPASS) > 1


def test_a_failed_list_falls_back_to_openstreetmap_in_the_one_query() -> None:
    src = Sources(
        osm={"elements": [node(1, *INSIDE, amenity="school"), node(2, *INSIDE)]}
    )
    src.lists[url("schools")] = TimeoutError("timed out")
    found, failed = fp.gather(["schools", "fuel"], BOX, src)
    assert [p.ident for p in found["schools"]] == ["osm:node/1"]
    assert [p.ident for p in found["fuel"]] == ["osm:node/2"]
    assert failed == {"schools": "timed out"}  # in both: it is second best
    assert sum(u in fp.OVERPASS for u, _ in src.asked) == 1
    text = fp.kml(fp.BY_ID["schools"], found["schools"], "2026-12-22", "x", True)
    assert "usual list did not answer" in text and "mapped by volunteers" in text


def test_a_federal_backup_that_answers_leaves_openstreetmap_alone() -> None:
    src = Sources()
    src.lists[url("police")] = TimeoutError("timed out")
    found, failed = fp.gather(["police"], BOX, src)
    assert [p.ident for p in found["police"]] == ["usgs-nsd:R1"] and failed
    assert not any(u in fp.OVERPASS for u, _ in src.asked)


def test_no_backup_is_asked_when_the_usual_list_answers() -> None:
    src = Sources()
    _, failed = fp.gather(["hospitals", "police", "dams"], BOX, src)
    assert not failed and len(src.asked) == 3


def test_a_backup_that_fails_or_is_empty_leaves_the_kind_failed() -> None:
    src = Sources()  # OpenStreetMap answers with nothing
    src.lists[url("food")] = TimeoutError("timed out")
    hospitals = fp.BY_ID["hospitals"]
    src.lists[hospitals.services[0].url] = TimeoutError("timed out")
    assert hospitals.backup is not None
    src.lists[hospitals.backup.url] = ConnectionResetError("reset")
    found, failed = fp.gather(["food", "hospitals"], BOX, src)
    assert not found
    assert failed == {"food": "timed out", "hospitals": "timed out; then reset"}


def test_a_dam_and_an_airport_keep_their_ids_on_the_backup_list() -> None:
    src = Sources(faa=TimeoutError("timed out"))
    src.lists[url("dams")] = TimeoutError("timed out")
    known = {"SITE_NO": "1.0", "SITE_TYPE_CODE": "A", "ARPT_NAME": "EXAMPLE MUNI"}
    known |= {"FACILITY_USE_CODE": "PU", "ARPT_STATUS": "O", "MEDICAL_USE_FLAG": None}
    known |= {"LAT_DECIMAL": 38.0, "LONG_DECIMAL": -98.0, "CITY": "X"}
    known |= {"STATE_CODE": "KS", "ARPT_ID": "X1", "EFF_DATE": "2026/11/26"}
    private = known | {"SITE_NO": "2.0", "FACILITY_USE_CODE": "PR"}
    backup = fp.BY_ID["airfields"].backup
    assert backup is not None
    src.lists[backup.url] = [{"attributes": known}, {"attributes": private}]
    found, _ = fp.gather(["airfields", "dams"], BOX, src)
    assert [p.ident for p in found["airfields"]] == ["faa:1.0A"]
    assert [p.ident for p in found["dams"]] == ["usace-nid:R1"]


def test_bridges_say_the_limit_in_words_and_two_states_do_not_collide() -> None:
    s = fp.BY_ID["bridges"].services[0]
    state, number = s.ident.split(",")
    src = Sources()
    src.lists[s.url] = [
        row(s, 1, **{state: "20", number: "7", "OPEN_CLOSED_POSTED_041": "K"}),
        row(s, 2, **{state: "31", number: "7", "OPEN_CLOSED_POSTED_041": "P"}),
    ]
    found, _ = fp.gather(["bridges"], BOX, src)
    assert {p.ident: p.details[0] for p in found["bridges"]} == {
        "fhwa-nbi:20-7": "Status: Closed to all traffic",
        "fhwa-nbi:31-7": "Status: Weight limit posted",
    }


def test_towers_are_the_built_ones_in_the_square_and_name_no_person() -> None:
    signed = "EXAMPLE PERSON"
    towers = [("1", "C", 38, "MAST"), ("2", "T", 38, "TOWER"), ("3", "C", 45, "TOWER")]
    src = Sources(fcc=fcc_zip(*towers, signed=signed))
    found, failed = fp.gather(["towers"], BOX, src)
    assert not failed and [p.name for p in found["towers"]] == ["Mast 1"]
    tower = found["towers"][0]
    assert (tower.ident, tower.lat, tower.lon) == ("fcc:1", 38.0, -98.0)
    assert "Height: 60.5 m above ground" in tower.details
    assert signed not in str(found)
    assert src.asked == [(fp.FCC_FILE, "")]  # FCC is not told the area


def test_a_tower_file_with_a_new_layout_is_a_failure_not_an_empty_map() -> None:
    _, failed = fp.gather(["towers"], BOX, Sources(fcc=fcc_zip()))
    assert "layout has changed" in failed["towers"]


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
