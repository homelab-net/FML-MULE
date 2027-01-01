"""The places download: what is asked for, what is kept, what a failure loses.

Every source here is a fake that answers as the real one did on 2026-12-22
(docs/evidence/TBR-DATA-01/2026-12-22-places-download.md). The area is the
synthetic Kansas point; every name is invented.
"""

from __future__ import annotations

import dataclasses
import http.client
import io
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"))
import ftx_points as fp
from test_ftx_tiles import world

CHAINS_FILE = "https://tiles.example/chains.pmtiles"
OVERTURE_FILE = fp.OVERTURE_TILES.format("2026-12-16.0")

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
        self.chains: object = world()
        self.overture: object = world()
        self.fcc: object = fcc_zip(("1", "C", 38, "TOWER"))
        self.lists: dict[str, object] = {
            s.url: [row(s, 1)]
            for x in fp.LAYERS
            for s in (*x.services, *([x.backup] if x.backup else []))
        }
        vars(self).update(answers)

    def __call__(
        self, url: str, body: bytes | None, part: tuple[int, int] | None = None
    ) -> bytes:
        """Answer one request, raising what is an exception."""
        self.asked.append((url, (body or b"").decode()))
        base = url.split("/query?")[0]
        answer = self.lists.get(base, self.faa)
        if url in fp.OVERPASS or url == fp.FCC_FILE:
            answer = self.osm if url in fp.OVERPASS else self.fcc
        answer = {
            fp.CHAINS_LATEST: {"pmtiles_url": CHAINS_FILE},
            fp.OVERTURE_CATALOG: {"latest": "2026-12-16.0"},
            CHAINS_FILE: self.chains,
            OVERTURE_FILE: self.overture,
        }.get(url, answer)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, bytes):
            return answer[part[0] : sum(part)] if part else answer
        if isinstance(answer, list):
            q = urllib.parse.parse_qs(url.split("?")[1])
            at, most = int(q["resultOffset"][0]), int(q["resultRecordCount"][0])
            answer = {"features": answer[at : at + most]}
        return json.dumps(answer).encode()


def listing(
    kind: str, name: str = "Example", at: tuple = INSIDE, **has: object
) -> tuple[float, float, dict]:
    """Return one Overture place, as its tiles hold it."""
    known = {
        "id": f"id-{name}",
        "@name": name,
        "confidence": 0.9,
        "taxonomy": json.dumps({"primary": kind}),
        "addresses": json.dumps([{"freeform": "1 Example Rd", "locality": "X"}]),
        "phones": '["555-0100"]',
    }
    return (*at, known | has)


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
    asked = {u.split("/query?")[0] for u, _ in src.asked}
    every = {url("police"), fp.OVERPASS[0], fp.OVERTURE_CATALOG, OVERTURE_FILE}
    assert asked == every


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
    for s in fp.BY_ID["clinics"].services[1:]:
        src.lists[s.url] = TimeoutError("timed out")
    found, failed = fp.gather(["clinics"], BOX, src)
    assert [p.ident for p in found["clinics"]] == ["cms:R1"]
    assert failed == {"clinics": "timed out; then timed out"}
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


@pytest.mark.parametrize(
    ("name", "north", "same"),
    [
        ("Other Name", 0.0003, True),  # 33 m: one dot on a map, whatever its name
        ("Other Name", 0.0006, False),  # 67 m: across the road
        ("Pharmacy", 0.0006, True),  # no name of its own
        ("Pharmacy", 0.0012, False),
        ("EXAMPLE'S PHARMACY #12", 0.0030, True),  # 330 m: the names agree
        ("Example's", 0.0042, False),  # 470 m: another branch
        ("Example's First", 0.0030, True),
        ("First Baptist", 0.0030, False),
    ],
)
def test_one_place_on_two_lists_shows_once(name: str, north: float, same: bool) -> None:
    # Either side of the lines the comparison is cut up along.
    for start in (38.0001, 38.0039, fp.CELL * 3167 - 0.0001):
        src = Sources()
        snap = fp.BY_ID["pharmacies"].services[0]
        src.lists[snap.url] = [
            row(snap, 1, (start, -98.0), Store_Name="Example\u2019s")
        ]
        spot = node(1, start + north, -98.0, amenity="pharmacy", name=name)
        src.osm = {"elements": [spot]}
        found, failed = fp.gather(["pharmacies"], BOX, src)
        want = {"usda-snap:R1"} | (set() if same else {"osm:node/1"})
        assert {p.ident for p in found["pharmacies"]} == want and not failed


def test_two_churches_that_share_a_word_are_two() -> None:
    src = Sources(
        osm={
            "elements": [
                node(1, *INSIDE, amenity="place_of_worship", name="First Baptist")
            ]
        },
        overture=world(listing("place_of_worship", "First Methodist", (38.003, -98.0))),
    )
    found, _ = fp.gather(["aid-hubs"], BOX, src)
    assert [p.name for p in found["aid-hubs"]] == ["First Baptist", "First Methodist"]


def test_a_list_keeps_all_its_own_places() -> None:
    taps = [node(n, 38.0 + n / 1e5, -98.0, amenity="drinking_water") for n in (1, 2)]
    src = Sources(osm={"elements": taps})
    src.lists[url("water-points")] = []
    found, _ = fp.gather(["water-points"], BOX, src)
    assert len(found["water-points"]) == len(taps)


def test_overture_is_sifted_and_marked_unchecked() -> None:
    far = [(38.0 + n / 50, -98.0) for n in range(8)]
    src = Sources(
        overture=world(
            listing("pharmacy", "Good", far[0]),
            listing("pharmacy", "Unsure", far[1], confidence=0.49),
            listing("pharmacy", "Gone", far[2], operating_status="permanently_closed"),
            listing("jail_or_prison", "Example Jail", far[3]),
            listing("jail_or_prison", "Example Cafe", far[4]),
            listing("baptist_place_of_worship", "Example Church", far[5]),
            listing("hospital", "Example Gems", far[6]),
        )
    )
    src.lists[url("pharmacies")] = src.lists[url("prisons")] = []
    src.lists[url("hospitals")] = [row(fp.BY_ID["hospitals"].services[0], 1)]
    kinds = ["pharmacies", "prisons", "aid-hubs", "hospitals"]
    found, failed = fp.gather(kinds, BOX, src)
    assert not failed
    assert [p.name for p in found["pharmacies"]] == ["Good"]
    assert [p.name for p in found["prisons"]] == ["Example Jail"]
    assert [p.name for p in found["aid-hubs"]] == ["Example Church"]
    assert "Example Gems" not in {p.name for p in found["hospitals"]}
    good = found["pharmacies"][0]
    assert good.ident == "overture:id-Good"
    assert good.details == ("1 Example Rd, X", "From business listings, not checked")
    text = fp.kml(fp.BY_ID["pharmacies"], [good], "2026-12-22", "x")
    assert "CDLA-Permissive-2.0" in text and "555-0100" not in text


def test_overture_places_listed_twice_show_once() -> None:
    twice = [listing("pharmacy", "Example Drug", (38.0 + n, -98.0), id=f"i{n}")
             for n in (0.0, 0.002)]  # fmt: skip
    src = Sources(overture=world(*twice))
    src.lists[url("pharmacies")] = []
    found, _ = fp.gather(["pharmacies"], BOX, src)
    assert len(found["pharmacies"]) == 1


def test_a_chains_own_stores_are_read() -> None:
    shop = {"@spider": "example_us", "ref": "7", "brand": "Example", "amenity": "fuel"}
    shop |= {"addr:street_address": "1 Example Rd", "phone": "555-0100"}
    bank = shop | {"amenity": "bank", "ref": "8"}
    src = Sources(chains=world((*INSIDE, shop), (38.1, -98.0, bank)))
    found, failed = fp.gather(["fuel"], BOX, src)
    assert [(p.ident, p.name) for p in found["fuel"]] == [
        ("atp:example_us/7", "Example")
    ]
    assert not failed and "555-0100" not in " ".join(found["fuel"][0].details)


def test_a_store_named_by_a_code_or_a_town_leads_with_its_brand() -> None:
    fuel = {"@spider": "example_us", "brand": "Example", "amenity": "fuel"}
    names = {"1": "SEI 1", "2": "EXAMPLE 2", "3": ""}
    shops = [(38.0 + int(r) / 50, -98.0, fuel | {"ref": r, "name": n})
             for r, n in names.items()]  # fmt: skip
    found, _ = fp.gather(["fuel"], BOX, Sources(chains=world(*shops)))
    assert {p.name for p in found["fuel"]} == {
        "Example (SEI 1)",
        "EXAMPLE 2",
        "Example",
    }


def test_what_is_not_a_station_is_dropped_or_says_so() -> None:
    names = {
        "Speed Trap....Caution": None,
        "Example Police Equipment": None,
        "Example Explosives Unit": "Example Explosives Unit (may not be a station)",
        "Example Air Force Academy Police Department": "",
        "Example Task Force Police Station": "",
        "Example Highway Patrol Unit 1": "",
    }
    spots = [
        node(n, 38.0 + n / 50, -98.0, amenity="police", name=name)
        for n, name in enumerate(names)
    ]
    src = Sources(osm={"elements": spots})
    # An official list is taken at its word.
    official = fp.BY_ID["police"].services[0]
    src.lists[official.url] = [
        row(official, 1, (37.9, -98.0), name="Example Police Benevolent Association")
    ]
    found, failed = fp.gather(["police"], BOX, src)
    want = {shown or name for name, shown in names.items() if shown is not None}
    want.add("Example Police Benevolent Association")
    assert {p.name for p in found["police"]} == want and not failed


def test_one_persons_practice_is_left_out_of_unofficial_lists() -> None:
    clinics = fp.BY_ID["clinics"]
    dropped = ("Dr. Ann Example", "Ann B. Example, M.D", "Ann Example DDS")
    kept = (
        "City MD",
        "Igreja Exemplo do Norte",
        "Dr Ann Example Health Center",
        "Example Clinic",
    )
    for name in dropped + kept:
        p = fp.Place("osm:node/1", name, 38.0, -98.0, "", ())
        assert fp._unfit(clinics, p) == (name in dropped), name
        # An official list is taken at its word.
        assert not fp._unfit(clinics, dataclasses.replace(p, ident="hrsa:1"))


def test_progress_counts_its_steps_to_the_end() -> None:
    said: list[str] = []
    fp.gather(["police", "dams"], BOX, Sources(), said.append)
    steps = ["Police stations", "High-hazard dams", "OpenStreetMap", "Overture Maps"]
    assert sorted(s.split(" (")[0] for s in said) == sorted(steps)
    counted = [f"(step {n} of {len(steps)})" for n in range(1, len(steps) + 1)]
    assert all(s.endswith(c) for s, c in zip(said, counted, strict=True))


def test_a_shared_list_down_marks_its_kinds_and_keeps_the_rest() -> None:
    src = Sources(overture=ConnectionResetError("reset"))
    found, failed = fp.gather(["police", "dams"], BOX, src)
    assert failed == {"police": "Overture Maps: reset"}
    assert len(found["police"]) == len(found["dams"]) == 1


def test_fuel_falls_back_to_tanks_that_may_not_sell_it() -> None:
    down = ConnectionResetError("reset")
    src = Sources(osm=down, chains=down)
    # One of its lists still answers, so the tanks are not needed.
    src.overture = world(listing("gas_station", "Example Stop"))
    found, failed = fp.gather(["fuel"], BOX, src)
    assert [p.name for p in found["fuel"]] == ["Example Stop"] and set(failed) == {
        "fuel"
    }
    tanks = fp.BY_ID["fuel"].backup
    assert tanks is not None and not any(tanks.url in u for u, _ in src.asked)
    src.overture = down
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
    a, b, va = fp.BY_ID["clinics"].services
    src = Sources()
    src.lists[a.url] = [row(a, 1, **{a.name: "EXAMPLE CLINIC"})]
    src.lists[b.url] = [row(b, 2, (38.0001, -98.0), **{b.name: "Example Clinic"})]
    src.lists[va.url] = []
    found, _ = fp.gather(["clinics"], BOX, src)
    assert [p.ident for p in found["clinics"]] == ["cms:R1"]


def test_an_incomplete_openstreetmap_answer_tries_the_next_server() -> None:
    asked = []

    def fetch(
        server: str, body: bytes | None, part: tuple[int, int] | None = None
    ) -> bytes:
        if server not in fp.OVERPASS:
            return Sources()(server, body, part)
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
    found, failed = fp.gather(["boat-launches", "dams"], BOX, src)
    assert set(failed) == {"boat-launches"} and set(found) == {"dams"}


def test_every_kind_has_a_second_place_to_ask() -> None:
    alone = set()
    for x in fp.LAYERS:
        ways = [*x.services, x.national, x.backup, x.osm, x.chains, x.overture]
        if sum(map(bool, ways)) == 1:
            alone.add(x.ident)
    # Its one list has two servers.
    assert alone == {"boat-launches"} and len(fp.OVERPASS) > 1


def test_shared_lists_are_asked_once_for_every_kind() -> None:
    src = Sources(
        osm={"elements": [node(1, *INSIDE, amenity="school"), node(2, *INSIDE)]}
    )
    for s in fp.BY_ID["schools"].services:
        src.lists[s.url] = TimeoutError("timed out")
    found, failed = fp.gather(["schools", "fuel", "hardware"], BOX, src)
    assert [p.ident for p in found["schools"]] == ["osm:node/1"]
    assert [p.ident for p in found["fuel"]] == ["osm:node/2"]
    assert set(failed) == {"schools"}  # in both: it is second best
    asked = [u for u, _ in src.asked]
    for once in (fp.OVERPASS[0], fp.CHAINS_LATEST, fp.OVERTURE_CATALOG):
        assert asked.count(once) == 1
    text = fp.kml(fp.BY_ID["schools"], found["schools"], "2026-12-22", "x", True)
    assert "usual list did not answer" in text


def test_no_backup_is_asked_when_the_usual_list_answers() -> None:
    src = Sources()
    _, failed = fp.gather(["police", "dams"], BOX, src)
    asked = {u.split("/query?")[0] for u, _ in src.asked}
    backups = {fp.BY_ID[k].backup.url for k in ("police", "dams")}  # type: ignore[union-attr]
    assert not failed and not asked & backups


def test_a_backup_that_fails_or_is_empty_leaves_the_kind_failed() -> None:
    src = Sources()  # OpenStreetMap answers with nothing
    for k in ("food", "dams"):
        src.lists[url(k)] = TimeoutError("timed out")
    backup = fp.BY_ID["dams"].backup
    assert backup is not None
    src.lists[backup.url] = ConnectionResetError("reset")
    found, failed = fp.gather(["food", "dams"], BOX, src)
    assert not found
    assert failed == {"food": "timed out", "dams": "timed out; then reset"}


@pytest.mark.parametrize("status", [200, 206])
def test_a_part_of_a_file_is_asked_for_and_a_whole_one_refused(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    asked = []

    class Answer(io.BytesIO):
        pass

    def urlopen(request: urllib.request.Request, timeout: float) -> Answer:
        asked.append(request.get_header("Range"))
        answer = Answer(b"12345")
        answer.status = status  # type: ignore[attr-defined]
        return answer

    monkeypatch.setattr(fp.urllib.request, "urlopen", urlopen)
    if status == http.HTTPStatus.PARTIAL_CONTENT:
        assert fp.fetch_http("https://example.org/x", None, (10, 5)) == b"12345"
    else:
        with pytest.raises(fp.SourceError, match="whole file"):
            fp.fetch_http("https://example.org/x", None, (10, 5))
    assert asked == ["bytes=10-14"]


def test_an_address_from_a_source_must_be_secure() -> None:
    with pytest.raises(fp.SourceError, match="secure"):
        fp.fetch_http("file:///etc/hostname")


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
    assert src.asked[0] == (fp.FCC_FILE, "")  # FCC is not told the area


def test_a_tower_file_with_a_new_layout_is_a_failure_not_an_empty_map() -> None:
    _, failed = fp.gather(["towers"], BOX, Sources(fcc=fcc_zip()))
    assert "layout has changed" in failed["towers"]


def test_each_openstreetmap_place_goes_to_its_own_kind() -> None:
    way = {"type": "way", "id": 7, "center": {"lat": 38.0, "lon": -98.0}}
    src = Sources(
        # The spring is on both lists, and only this one has the warning.
        osm={
            "elements": [
                way | {"tags": {"man_made": "water_works", "name": "Example Plant"}},
                node(8, *INSIDE, natural="spring", drinking_water="no"),
            ]
        }
    )
    src.lists[url("water-plants")] = []
    found, _ = fp.gather(["water-plants", "water-points"], BOX, src)
    assert [(p.ident, p.name) for p in found["water-plants"]] == [
        ("osm:way/7", "Example Plant")
    ]
    assert [p.ident for p in found["water-points"]] == ["usgs-gnis:R1"]
    assert fp.NOT_FOR_DRINKING in found["water-points"][0].details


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


@pytest.mark.parametrize(
    ("first", "second", "north", "kept"),
    [
        # B-72: one campus, two lists, two names: one pin, the fuller name.
        (
            "EXAMPLE REGIONAL MEDICAL CENTER",
            "Example Regional Hospital",
            0.0025,
            ["EXAMPLE REGIONAL MEDICAL CENTER"],
        ),
        (
            "Example Hospital",
            "Saint Example Regional Health Campus",
            0.0025,
            ["Saint Example Regional Health Campus"],
        ),
        ("St. Example Hospital", "Saint Example Medical Center", 0.0025, None),
        # Not one hospital: no word of its own in common, too far, or nothing left.
        ("Example Regional Hospital", "Other Valley Hospital", 0.0025, ["*", "*"]),
        ("Example Regional Hospital", "Example Medical Center", 0.0042, ["*", "*"]),
        ("Example Regional Hospital", "Medical Center", 0.0025, ["*", "*"]),
    ],
)
def test_one_hospital_on_two_lists_is_one_pin_with_the_fuller_name(
    first: str, second: str, north: float, kept: list[str] | None
) -> None:
    src = Sources()
    cms = fp.BY_ID["hospitals"].services[0]
    src.lists[cms.url] = [row(cms, 1, INSIDE, **{cms.name: first})]
    spot = node(1, INSIDE[0] + north, INSIDE[1], amenity="hospital", name=second)
    src.osm = {"elements": [spot]}
    found, failed = fp.gather(["hospitals"], BOX, src)
    names = [p.name for p in found["hospitals"]]
    if kept is None:  # one, whichever name: neither says more
        assert len(names) == 1
    elif kept == ["*", "*"]:
        assert sorted(names) == sorted([first, second])
    else:
        assert names == kept
        # The official list's entry stays, so its ID and its facts do.
        assert [p.ident for p in found["hospitals"]] == ["cms:R1"]
    assert not failed


def test_other_kinds_keep_the_first_lists_name_and_their_near_names_apart() -> None:
    """Only hospitals are compared without their kind's words, and renamed."""
    a = fp.Place("osm:1", "Example Medical", 38.0, -98.0, "x")
    b = fp.Place("nces:2", "Example Hospital", 38.0025, -98.0, "x")
    assert not fp._same(a, b, "clinics") and fp._same(a, b, "hospitals")
    shop = fp.Place("usda-snap:R1", "Example\u2019s", 38.0, -98.0, "x")
    near = fp.Place("osm:3", "EXAMPLE'S PHARMACY #12", 38.003, -98.0, "x")
    assert [p.name for p in fp._joined([shop], [near], "pharmacies")] == [
        "Example\u2019s"
    ]
