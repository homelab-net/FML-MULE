"""Tests for the FTX 2027 setup wizard (os/ftx-2027-iec/ftx_setup.py).

Every result is SIMULATED: fake map servers, a fake OpenTAKServer API and
synthetic map stores. Nothing here has met a Pi, a phone or the USGS servers.
"""

from __future__ import annotations

import functools
import http.client
import importlib.util
import io
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import types
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"


def _node_file(path: Path) -> dict:
    """Read a node file without the identity write_conf adds (BB-37)."""
    held = yaml.safe_load(path.read_text())
    assert isinstance(held.pop("identity"), str)
    return held


def _load(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


su = _load("ftx_setup", FTX / "ftx_setup.py")
ftx_again = su.ftx_again
ftx_radio = su.ftx_radio
render = _load("ftx_render", FTX / "ftx_render.py")
mb = su.tools_module(ROOT / "tools")

#: A small box (about 2 km) so stores stay tiny; not an exercise location.
BOX = (-98.01, 38.0, -97.99, 38.02)


# --- position -----------------------------------------------------------------

#: South-west corners from the independent `mgrs` package 1.5.0 (GeoTrans), read
#: on 2026-12-14 with MGRS().toLatLon(), the zone 14 rows again on 2026-12-21;
#: this module's own code produced none.
MGRS_REFERENCE = [
    ("18SUJ2348306479", 38.88946279084268, -77.03524202349628),
    ("14SNH1234567890", 38.55936312626955, -98.85830910946933),
    ("4QFJ1234567890", 21.40979667221744, -157.9160811742076),
    ("33UXP0500044000", 48.24051735665232, 16.414193393176863),
    ("11SMS8000012000", 32.64542573251731, -117.21324738715595),
    ("19TCJ5000050000", 43.787856792629924, -70.8642838130829),
    ("16TFK4532198765", 40.62694672666277, -85.28176779817257),
    ("34HCH8000060000", -33.793363469944744, 19.703737980990425),
    ("55HFA1234567890", -35.52624373909404, 148.23910965581365),
    ("14SMH1234", 38.24971337263162, -100.00571612007663),
    ("32VNM0000000000", 59.53834912845794, 9.0),
]


@pytest.mark.parametrize(("ref", "lat", "lon"), MGRS_REFERENCE)
def test_mgrs_matches_an_independent_implementation(
    ref: str, lat: float, lon: float
) -> None:
    got = su.mgrs_to_latlon(ref)
    # 1e-5 degrees is about a metre: well inside a 50 mile square.
    assert got == pytest.approx((lat, lon), abs=1e-5)


def test_mgrs_accepts_spaces_and_lower_case() -> None:
    assert su.parse_position("14s nh 12345 67890") == pytest.approx(
        su.mgrs_to_latlon("14SNH1234567890")
    )


@pytest.mark.parametrize(
    "bad", ["14SNH123", "61SNH1234567890", "14INH12345", "14SNW1234567890", "nowhere"]
)
def test_bad_positions_are_refused(bad: str) -> None:
    with pytest.raises(su.SetupError):
        su.parse_position(bad)


def test_decimal_degrees_and_their_limits() -> None:
    assert su.parse_position(" 38.03, -98.02 ") == (38.03, -98.02)
    assert su.parse_position("38.03 -98.02") == (38.03, -98.02)
    with pytest.raises(su.SetupError):
        su.parse_position("91, 0")


#: A zone's eight 100 km column letters, by zone number mod 3 (NGA.SIG.0012,
#: section 2.6): set 1 A to H, set 2 J to R, set 3 S to Z, I and O left out.
MGRS_COLUMNS = {1: "ABCDEFGH", 2: "JKLMNPQR", 0: "STUVWXYZ"}


@pytest.mark.parametrize("zone", [14, 15, 16])
def test_an_mgrs_column_letter_from_another_zone_is_refused(zone: int) -> None:
    ours = MGRS_COLUMNS[zone % 3]
    for col in "ABCDEFGHJKLMNPQRSTUVWXYZ":
        ref = f"{zone}S{col}D"
        if col in ours:
            su.mgrs_to_latlon(ref)
        else:
            with pytest.raises(su.SetupError):
                su.mgrs_to_latlon(ref)


def _metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * su.EARTH_RADIUS_M * math.asin(math.sqrt(h))


def test_the_aor_is_a_square_of_the_chosen_side() -> None:
    lat, lon = 37.7, -98.0
    w, s, e, n = su.aor_bbox(lat, lon)
    side = su.AOR_SIDE_MILES * su.METRES_PER_MILE
    assert _metres(s, lon, n, lon) == pytest.approx(side, rel=1e-6)
    assert _metres(lat, w, lat, e) == pytest.approx(side, rel=1e-3)


# --- planning -------------------------------------------------------------------


def test_a_plan_names_a_new_set_and_counts_every_tile() -> None:
    maps = su.plan_maps(mb, BOX, su.IMAGERY_MAX_ZOOM, 16, stamp=0)
    assert [m["id"] for m in maps] == [
        "aor-700101-0000-imagery",
        "aor-700101-0000-topo",
    ]
    for m in maps:
        assert render.MAP_ID_PATTERN.fullmatch(m["id"])
        assert m["tiles"] == sum(
            mb.count(tuple(p["bbox"]), tuple(p["zooms"])) for p in m["parts"]
        )
    assert maps[0]["zooms"] == [su.MIN_ZOOM, su.IMAGERY_MAX_ZOOM]


def test_the_region_is_a_wider_square_round_the_same_centre() -> None:
    lat, lon = 38.01, -98.0
    region = su.region_bbox(su.aor_bbox(lat, lon))
    assert region == pytest.approx(su.aor_bbox(lat, lon, su.REGION_SIDE_MILES))
    assert su.REGION_SIDE_MILES > su.AOR_SIDE_MILES


def test_the_topographic_map_covers_the_region_coarsely_and_the_aor_in_detail() -> None:
    # The Program Owner's choice (2026-12-21): a wider region, to a coarser zoom.
    bbox = su.aor_bbox(38.01, -98.0)
    region = list(su.region_bbox(bbox))
    low, top, deep = su.MIN_ZOOM, su.REGION_MAX_ZOOM, su.TOPO_MAX_ZOOM
    aor, wide = su.AOR_SIDE_MILES, su.REGION_SIDE_MILES
    imagery, topo = su.plan_maps(mb, bbox, su.IMAGERY_MAX_ZOOM, deep, stamp=0)
    assert imagery["parts"] == [
        {"bbox": list(bbox), "zooms": [low, su.IMAGERY_MAX_ZOOM], "miles": aor}
    ]
    assert topo["parts"] == [
        {"bbox": region, "zooms": [low, top], "miles": wide},
        {"bbox": list(bbox), "zooms": [top + 1, deep], "miles": aor},
    ]
    assert topo["tiles"] == mb.count(tuple(region), (low, top)) + mb.count(
        bbox, (top + 1, deep)
    )
    assert topo["tiles"] > mb.count(bbox, (low, deep))
    assert su.zoom_cell(topo) == (
        f"{low} to {top} over {wide:g} miles, {top + 1} to {deep} over {aor:g} miles"
    )
    # A topographic map no deeper than the region's zoom is the region alone.
    _, shallow = su.plan_maps(mb, bbox, su.IMAGERY_MAX_ZOOM, top - 1, stamp=0)
    assert shallow["parts"] == [
        {"bbox": region, "zooms": [low, top - 1], "miles": wide}
    ]


@pytest.mark.parametrize(("img", "topo"), [(17, 16), (16, 17), (16, 9), (9, 16)])
def test_zooms_out_of_range_are_refused(img: int, topo: int) -> None:
    with pytest.raises(su.SetupError):
        su.plan_maps(mb, BOX, img, topo)


# --- users and the gate -------------------------------------------------------


def test_user_names_follow_opentakserver_rules() -> None:
    assert su.parse_usernames("alpha\n\n bravo_2 \ncharlie.3") == [
        "alpha",
        "bravo_2",
        "charlie.3",
    ]
    with pytest.raises(su.SetupError, match="letters"):
        su.parse_usernames("good\nbad-name")
    with pytest.raises(su.SetupError, match="twice"):
        su.parse_usernames("Alpha\nalpha")
    # BB-53: a phone's keyboard capitalizes; the server then finds no such user.
    assert su.parse_usernames("Rescue2") == ["rescue2"]


class FakeApi:
    """OpenTAKServer's login and user-add, in memory."""

    def __init__(self, admin: str = "right", users: tuple[str, ...] = ()) -> None:
        """Hold the administrator password and existing users."""
        self.admin, self.users, self.logged_in = admin, dict.fromkeys(users, ""), False
        self.opener, self.base = self, ""  # urllib's opener too

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
        """Answer as OpenTAKServer 1.8.4 does, for the two calls used."""
        if path == "/api/login":
            self.logged_in = body["password"] == self.admin
            return (200 if self.logged_in else 401), {}
        assert self.logged_in, "user add without an administrator session"
        if body["username"] in self.users:
            return 400, {"error": "User already exists"}
        assert body["password"] == body["confirm_password"]
        self.users[body["username"]] = body["password"]
        return 200, {}

    def open(self, url: str, timeout: float = 10) -> io.BytesIO:
        """Serve /api/users/all."""
        assert url == "/api/users/all" and self.logged_in
        names = ["administrator", *self.users]
        return io.BytesIO(
            json.dumps([{"username": n, "active": True} for n in names]).encode()
        )


def test_users_get_random_passwords_and_existing_ones_are_reported() -> None:
    api = FakeApi(users=("bravo",))
    rows = su.add_users(["alpha", "bravo"], "right", api)
    assert rows[0][0] == "alpha" and rows[0][2] == "created"
    assert api.users["alpha"] == rows[0][1] and len(rows[0][1]) >= 12
    assert rows[1] == ("bravo", "", "already exists")
    with pytest.raises(su.SetupError):
        su.add_users(["x"], "wrong", FakeApi())


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        """Start at an arbitrary time."""
        self.t = 1000.0

    def __call__(self) -> float:
        """Return the current time."""
        return self.t


def test_the_gate_uses_the_admin_password_and_locks_out_guessing() -> None:
    clock = Clock()
    gate = su.Gate(lambda pw: pw == "right", clock)
    for _ in range(su.MAX_FAILED_LOGINS):
        assert gate.login("wrong") is None
    assert gate.locked()
    assert gate.login("right") is None  # even the right one, while locked
    clock.t += su.LOCKOUT_S + 1
    sid = gate.login("right")
    assert sid and gate.csrf(sid)
    assert gate.csrf("forged") is None
    clock.t += su.SESSION_S + 1
    assert gate.csrf(sid) is None


def test_a_stranger_s_wrong_passwords_do_not_lock_the_administrator_out(
    server: tuple[int, FakeApi],
) -> None:
    # Finding setup-8: the attempt limit was one count for everyone.
    port, _api = server
    stranger, admin = "10.78.0.50", "10.78.0.20"  # made-up setup Wi-Fi addresses
    for _ in range(su.MAX_FAILED_LOGINS):
        status, _h, _b = _req(
            port, "POST", "/setup/login", {"password": "no"}, "", stranger
        )
        assert status == http.client.UNAUTHORIZED
    status, _h, body = _req(
        port, "POST", "/setup/login", {"password": "right"}, "", stranger
    )
    assert status == http.client.UNAUTHORIZED and "Too many attempts" in body
    status, headers, _b = _req(
        port, "POST", "/setup/login", {"password": "right"}, "", admin
    )
    assert status == http.client.SEE_OTHER and "ftxsetup=" in headers["Set-Cookie"]


def test_guessing_from_many_addresses_still_meets_a_ceiling() -> None:
    clock = Clock()
    gate = su.Gate(lambda pw: pw == "right", clock)
    per = su.MAX_FAILED_LOGINS - 1  # each address stays under its own limit
    addresses = [f"10.78.1.{n}" for n in range(su.MAX_FAILED_LOGINS_ALL // per + 1)]
    tried = 0
    for addr in addresses:
        for _ in range(per):
            if tried < su.MAX_FAILED_LOGINS_ALL:
                assert gate.login("wrong", addr) is None
                tried += 1
    assert gate.locked("10.78.2.1")
    assert gate.login("right", "10.78.2.1") is None
    clock.t += su.LOCKOUT_S + 1
    assert gate.login("right", "10.78.2.1")


def test_a_locked_out_administrator_gets_in_by_the_network_cable() -> None:
    """B-39: guesses from many Wi-Fi addresses lock everyone out but the cable."""
    clock = Clock()
    gate = su.Gate(lambda pw: pw == "right", clock)
    per = su.MAX_FAILED_LOGINS - 1
    for n in range(su.MAX_FAILED_LOGINS_ALL // per + 1):
        for _ in range(per):
            gate.login("wrong", f"10.78.1.{n}")
    assert gate.locked("10.78.2.1") and gate.login("right", "10.78.2.1") is None
    # A laptop on the network port, with the address it takes for itself.
    cable = "169.254.31.7"
    assert su.on_admin_cable(cable) and not gate.locked(cable)
    sid = gate.login("right", cable)
    assert sid and gate.csrf(sid)
    # The cable keeps its own limit: guessing there locks that laptop alone.
    other = "169.254.9.9"
    for _ in range(su.MAX_FAILED_LOGINS):
        assert gate.login("wrong", other) is None
    assert gate.login("right", other) is None
    assert gate.login("right", "169.254.40.40")
    # Only that range: a near or a malformed address is the Wi-Fi's.
    assert not su.on_admin_cable("169.255.0.1") and not su.on_admin_cable("x")


def test_the_lockout_says_how_to_get_in_by_cable(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    port = _serve(wiz)
    for _ in range(su.MAX_FAILED_LOGINS):
        _req(port, "POST", "/setup/login", {"password": "no"}, "", "10.77.9.9")
    body = _req(port, "POST", "/setup/login", {"password": "no"}, "", "10.77.9.9")[2]
    index = yaml.safe_load((conf / "node.yml").read_text())["index"]
    assert "sign in by cable" in body
    assert f"https://169.254.77.{index}/setup/" in body
    status, headers, _ = _req(
        port, "POST", "/setup/login", {"password": "right"}, "", "169.254.31.7"
    )
    assert status == http.client.SEE_OTHER and "ftxsetup=" in headers["Set-Cookie"]


class MeetingFailures(dict[str, list[float]]):
    """A failure table that runs `meanwhile` once, just before one kind of use."""

    def __init__(self, use: str, meanwhile: Callable[[], None]) -> None:
        """Remember which use to interrupt: "read" or "write"."""
        super().__init__()
        self.use, self.meanwhile = use, meanwhile
        self.armed = False

    def _meet(self, use: str) -> None:
        if self.armed and use == self.use:
            self.armed = False
            self.meanwhile()

    def __getitem__(self, client: str) -> list[float]:
        """Read one address's failures."""
        self._meet("read")
        return super().__getitem__(client)

    def __setitem__(self, client: str, times: list[float]) -> None:
        """Write one address's failures."""
        self._meet("write")
        super().__setitem__(client, times)


@pytest.mark.parametrize(
    ("use", "other_client", "age"),
    [
        # The other sign-in clears this address's old entry before it is read.
        ("read", "10.78.0.51", su.LOCKOUT_S + 1),
        # The other sign-in adds a failure before the tidied list is written.
        ("write", "10.78.0.50", 0),
    ],
)
def test_drawing_the_sign_in_page_does_not_cross_a_sign_in(
    use: str, other_client: str, age: float
) -> None:
    # Codex review of the per-address lockout: locked() tidied the table without
    # the lock, so it raised KeyError in the first case and lost the other
    # sign-in's failure in the second.
    clock, client = Clock(), "10.78.0.50"
    gate = su.Gate(lambda pw: pw == "right", clock)
    other = threading.Thread(target=gate.login, args=("wrong", other_client))

    def sign_in_meanwhile() -> None:
        other.start()
        other.join(0.5)  # done by then without the lock; waits for it with it

    table = MeetingFailures(use, sign_in_meanwhile)
    gate.failures = table
    assert gate.login("wrong", client) is None
    clock.t += age
    kept = 0 if age else 1
    table.armed = True
    assert not gate.locked(client)
    other.join(5)
    assert not other.is_alive() and not table.armed
    assert sum(len(times) for times in gate.failures.values()) == kept + 1


def test_the_admin_verifier_asks_opentakserver() -> None:
    verify = su.admin_verifier(lambda: FakeApi(admin="s3cret"))
    assert verify("s3cret") and not verify("nope")


def test_the_join_throttle_counts_per_address() -> None:
    clock = Clock()
    t = su.Throttle(2, 60, clock)
    assert t.allow("a") and t.allow("a") and not t.allow("a")
    assert t.allow("b")
    clock.t += 61
    assert t.allow("a")


# --- pulling --------------------------------------------------------------------


def _pull(
    tmp: Path, maps_dir: Path, free: int, request: Callable[[dict], None]
) -> su.Pull:
    tile = mb.png_solid((10, 20, 30))
    maps = su.plan_maps(mb, BOX, 13, 12, stamp=0)
    return su.Pull(
        mb,
        tmp / "staging",
        maps_dir,
        maps,
        BOX,
        request,
        workers=2,
        fetch=lambda _u: tile,
        free_bytes=lambda: free,
    )


def test_a_pull_builds_every_map_then_asks_for_them_to_be_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    asked: list[dict] = []
    pull = _pull(tmp_path, tmp_path / "maps", 10**12, asked.append)
    pull.run()
    assert pull.state["finished"] and not pull.state["error"]
    assert asked == [
        {"add": [{"id": m["id"], "title": m["title"]} for m in pull.maps], "remove": []}
    ]
    for m in pull.maps:
        assert mb.validate(tmp_path / "staging" / f"{m['id']}.mbtiles") == []
    assert pull.state["done"] == pull.state["total"]


def test_a_pull_clears_what_an_abandoned_plan_left(tmp_path: Path) -> None:
    """Stopped and planned elsewhere, its stores only filled the card (B-42)."""
    staging = tmp_path / "staging"
    staging.mkdir()
    pull = _pull(tmp_path, tmp_path / "maps", 10**12, lambda _r: None)
    ours = staging / f"{pull.maps[0]['id']}.mbtiles"
    left = [staging / "aor-old.mbtiles", staging / "aor-old.mbtiles-journal"]
    for f in (ours, *left, staging / "failed-x.txt"):
        f.write_bytes(b"")
    pull.clear_abandoned()
    assert not any(f.exists() for f in left)
    # Its own part is resumed, and what is not a map is not a pull's to delete.
    assert ours.exists() and (staging / "failed-x.txt").exists()


def test_a_pull_leaves_maps_that_wait_to_be_installed(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / "aor-old.mbtiles").write_bytes(b"")
    (staging / su.REQUEST).write_text("{}")
    _pull(tmp_path, tmp_path / "maps", 10**12, lambda _r: None).run()
    assert (staging / "aor-old.mbtiles").exists()


def test_a_pull_starts_by_clearing(tmp_path: Path) -> None:
    (tmp_path / "staging").mkdir()
    left = tmp_path / "staging/aor-old.mbtiles"
    left.write_bytes(b"")
    pull = _pull(tmp_path, tmp_path / "maps", 10**12, lambda _r: None)
    pull.run()
    assert pull.state["finished"] and not left.exists()


def _tiles(store: Path) -> set[tuple[int, int, int]]:
    with sqlite3.connect(store) as db:
        rows = db.execute("SELECT zoom_level, tile_column, tile_row FROM tiles")
        return {(z, x, mb.tms_row(z, r)) for z, x, r in rows}


def test_a_pulled_topographic_map_reaches_past_the_aor_only_when_zoomed_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 50)
    tile = mb.png_solid((10, 20, 30))
    low, top = su.MIN_ZOOM, su.REGION_MAX_ZOOM
    deep = top + 1  # one zoom of the AOR in detail
    maps = su.plan_maps(mb, BOX, low + 1, deep, stamp=0)
    asked: list[dict] = []
    pull = su.Pull(
        mb,
        tmp_path / "staging",
        tmp_path / "maps",
        maps,
        BOX,
        asked.append,
        workers=4,
        fetch=lambda _u: tile,
        free_bytes=lambda: 10**12,
    )
    pull.run()
    assert pull.state["finished"] and not pull.state["error"]
    assert pull.state["done"] == pull.state["total"]
    store = tmp_path / "staging" / f"{maps[1]['id']}.mbtiles"
    assert mb.validate(store) == []
    region = su.region_bbox(BOX)
    assert _tiles(store) == set(mb.tiles_in(region, (low, top))) | set(
        mb.tiles_in(BOX, (deep, deep))
    )
    # The store says what a phone reads: the whole box, every zoom.
    meta = su.mb_metadata(store)
    assert (meta["minzoom"], meta["maxzoom"]) == (str(low), str(deep))
    assert [float(v) for v in meta["bounds"].split(",")] == pytest.approx(region)
    # A node can build the same store again from the recipe.
    recipe = su.pull_recipe(maps[1]["id"], store)
    assert recipe is not None
    assert recipe["parts"] == [
        {"bbox": pytest.approx(region), "zooms": [low, top]},
        {"bbox": pytest.approx(BOX), "zooms": [deep, deep]},
    ]
    # A node from before parts reads bounds and zooms only: the AOR at every
    # zoom, as it made before, never the region at every zoom.
    assert recipe["bounds"] == pytest.approx(BOX) and recipe["zooms"] == [low, deep]
    # Imagery stays the AOR alone, with no parts recorded.
    imagery = tmp_path / "staging" / f"{maps[0]['id']}.mbtiles"
    assert _tiles(imagery) == set(mb.tiles_in(BOX, (low, low + 1)))
    assert "parts" not in (su.pull_recipe(maps[0]["id"], imagery) or {})


def test_a_store_with_photo_tiles_is_copied_and_never_rebuilt(tmp_path: Path) -> None:
    """Bug hunt: a zoom 19 photo store offered a recipe the map server cannot meet."""
    assert su.COPY_ONLY_KEY == mb.COPY_ONLY_KEY  # the tools and the node agree
    store = tmp_path / "aor-imagery.mbtiles"
    mb.synthetic(store, BOX, (su.MIN_ZOOM, su.MIN_ZOOM + 1))
    assert su.pull_recipe("aor-imagery", store) is not None
    db = sqlite3.connect(store)
    mb.set_metadata(db, {**su.mb_metadata(store), mb.COPY_ONLY_KEY: "photos"})
    db.close()
    assert su.pull_recipe("aor-imagery", store) is None
    su.publish_manifest(tmp_path, [{"id": "aor-imagery", "title": "Satellite"}])
    listed = json.loads((tmp_path / "manifest.json").read_text())["maps"]
    assert [("pull" in f, f["file"]) for f in listed] == [(False, store.name)]


def test_a_node_lists_only_the_maps_it_has(tmp_path: Path) -> None:
    """BB-112: a node joining a host that has maps stopped half way."""
    conf, maps = tmp_path / "conf", tmp_path / "maps"
    conf.mkdir()
    maps.mkdir()
    mb.synthetic(maps / "a-topo.mbtiles", BOX, (su.MIN_ZOOM, su.MIN_ZOOM + 1))
    entries = [{"id": "a-topo", "title": "T"}, {"id": "a-imagery", "title": "S"}]
    path = conf / "deployment.yml"
    path.write_text(yaml.safe_dump({"name": "X", "maps": entries}))
    path.chmod(0o640)
    where = ["--conf", str(conf), "--maps", str(maps), "--tools", str(ROOT / "tools")]
    assert su.main(["maps-here", *where]) == 0
    assert yaml.safe_load(path.read_text()) == {"name": "X", "maps": entries[:1]}
    assert path.stat().st_mode & 0o777 == 0o640
    assert su.main(["manifest", *where]) == 0
    listed = json.loads((maps / "manifest.json").read_text())["maps"]
    assert [m["id"] for m in listed] == ["a-topo"]
    before = path.stat().st_ino
    assert su.keep_maps_here(conf, maps) == [] and path.stat().st_ino == before
    # install.sh does it before anything is made from the list.
    script = (ROOT / "os/ftx-2027-iec/install.sh").read_text()
    assert script.index("maps-here") < script.index('ftx_render.py" render')


def test_a_map_is_read_whole_only_when_it_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-90: a takeover hashed every map again, 37 s for 1.5 GB on a Pi 4."""
    store = tmp_path / "aor-imagery.mbtiles"
    mb.synthetic(store, BOX, (su.MIN_ZOOM, su.MIN_ZOOM + 1))
    entries = [{"id": "aor-imagery", "title": "Satellite"}]
    read: list[str] = []
    whole = su.file_sha256

    def counted(path: Path) -> str:
        read.append(path.name)
        return whole(path)

    monkeypatch.setattr(su, "file_sha256", counted)

    def listed() -> dict[str, Any]:
        su.publish_manifest(tmp_path, entries)
        (m,) = json.loads((tmp_path / "manifest.json").read_text())["maps"]
        assert m["sha256"] == whole(store)
        return m

    listed()
    assert listed()["title"] == "Satellite" and read == [store.name]
    # Changed, even with the size kept: the sum is made again.
    data = bytearray(store.read_bytes())
    data[-1] ^= 1
    store.write_bytes(data)
    os.utime(store, ns=(1, 1))
    listed()
    assert len(read) == 2
    # A list from before the times were kept, or a damaged one, is not trusted.
    manifest = tmp_path / "manifest.json"
    old = json.loads(manifest.read_text())
    del old["maps"][0]["mtime_ns"]
    for text in (json.dumps(old), "{", "[]", '{"maps": [1]}'):
        manifest.write_text(text)
        read.clear()
        listed()
        assert read == [store.name]


def test_a_node_with_internet_builds_the_region_from_the_recipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 50)
    tile = mb.png_solid((10, 20, 30))
    region = list(su.region_bbox(BOX))
    low, top = su.MIN_ZOOM, su.REGION_MAX_ZOOM
    deep = top + 1
    m = {
        "id": "aor-h-topo",
        "file": "aor-h-topo.mbtiles",
        "title": "h",
        "pull": {
            "source": "usgs-topo",
            "bounds": list(BOX),
            "zooms": [low, deep],
            "parts": [
                {"bbox": region, "zooms": [low, top]},
                {"bbox": list(BOX), "zooms": [deep, deep]},
            ],
        },
    }
    assert su.pull_from_source(mb, m, tmp_path, lambda _u: tile)
    assert _tiles(tmp_path / m["file"]) == set(
        mb.tiles_in(tuple(region), (low, top))
    ) | set(mb.tiles_in(BOX, (deep, deep)))


def _store(path: Path, mtime: float) -> Path:
    mb.synthetic(path, BOX, (10, 11))
    import os

    os.utime(path, (mtime, mtime))
    return path


def test_old_maps_go_only_when_the_card_would_fill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(su, "PROJECTION_SAMPLE_TILES", 5)
    monkeypatch.setattr(su, "DISK_RESERVE_BYTES", 0)
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    maps_dir = tmp_path / "maps"
    maps_dir.mkdir()
    old = _store(maps_dir / "aor-old-topo.mbtiles", 100)
    _store(maps_dir / "aor-new-topo.mbtiles", 200)
    asked: list[dict] = []
    # Room for everything: nothing is removed.
    _pull(tmp_path, maps_dir, 10**12, asked.append).run()
    assert all(not r["remove"] for r in asked)
    # Room short by less than the oldest store: only the oldest is removed.
    asked.clear()
    pull = _pull(tmp_path / "b", maps_dir, 0, asked.append)
    total = pull.state["total"]
    tile = len(mb.png_solid((10, 20, 30)))
    pull.free_bytes = lambda: total * tile - old.stat().st_size + 1
    pull.run()
    removed = [r for r in asked if r["remove"]]
    assert removed[0]["remove"] == ["aor-old-topo"]
    assert pull.state["finished"]


def test_a_pull_that_cannot_fit_stops_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(su, "PROJECTION_SAMPLE_TILES", 5)
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    asked: list[dict] = []
    pull = _pull(tmp_path, tmp_path / "maps", 0, asked.append)
    (tmp_path / "maps").mkdir()
    pull.run()
    assert "not enough space" in pull.state["error"]
    assert not pull.state["finished"] and asked == []


def test_failed_tiles_hold_the_maps_back(tmp_path: Path) -> None:
    asked: list[dict] = []
    pull = _pull(tmp_path, tmp_path / "maps", 10**12, asked.append)

    def fail(_u: str) -> bytes:
        raise OSError("unreachable")

    pull.fetch = fail
    pull.run()
    assert "failed to download" in pull.state["error"] and asked == []


def _no_wait(_s: float) -> None:
    """Sleep for no time: the build's politeness delay, in a test."""


def test_a_resumed_pull_projects_its_size_from_the_tiles_it_fetches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Finding setup-4: tiles a resumed pull already had counted as done with
    # no bytes, so the size still to come was projected far too small and a
    # pull that could not fit was let run.
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    monkeypatch.setattr(su, "PROJECTION_SAMPLE_TILES", 10)
    monkeypatch.setattr(mb, "build", functools.partial(mb.build, sleep=_no_wait))
    tile = mb.png_solid((10, 20, 30))
    bbox = su.aor_bbox(38.03, -98.02)
    maps = su.plan_maps(mb, bbox, 12, 11, stamp=0)
    (tmp_path / "maps").mkdir()

    def pull(free: int) -> su.Pull:
        p = su.Pull(
            mb,
            tmp_path / "staging",
            tmp_path / "maps",
            maps,
            bbox,
            [].append,
            workers=1,
            fetch=lambda _u: tile,
            free_bytes=lambda: free,
        )
        p.run()
        return p

    def interrupt(share: float) -> int:
        """Keep the first share of each store; return the bytes still to fetch."""
        kept = 0
        for m in maps:
            db = sqlite3.connect(tmp_path / "staging" / f"{m['id']}.mbtiles")
            n = db.execute("SELECT count(*) FROM tiles").fetchone()[0]
            db.execute("DELETE FROM tiles WHERE rowid > ?", (int(n * share),))
            db.commit()
            kept += db.execute("SELECT count(*) FROM tiles").fetchone()[0]
            db.close()
        return (sum(m["tiles"] for m in maps) - kept) * len(tile)

    assert pull(10**12).state["finished"]
    need = interrupt(0.8)
    short = pull(su.DISK_RESERVE_BYTES + need // 2)
    assert "not enough space" in short.state["error"]
    assert not short.state["finished"]
    need = interrupt(0.8)
    room = pull(su.DISK_RESERVE_BYTES + 2 * need)
    assert room.state["finished"] and not room.state["error"]


def test_a_resumed_pull_waits_for_its_own_sample_before_projecting(
    tmp_path: Path,
) -> None:
    pull = _pull(tmp_path, tmp_path / "maps", su.DISK_RESERVE_BYTES, [].append)
    # Nearly all done from an earlier run; too few fetched now to judge size.
    pull.state.update(
        done=pull.state["total"] - 1,
        fetched=su.PROJECTION_SAMPLE_TILES - 1,
        bytes=10**9,
    )
    pull._make_room()
    assert not pull.state["error"]
    pull.state["fetched"] = su.PROJECTION_SAMPLE_TILES
    pull._make_room()
    assert "not enough space" in pull.state["error"]


def test_two_taps_on_start_run_one_pull(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Finding setup-3: the running check and the new Pull were not one step,
    # and the internet check between them takes up to seconds, so two taps
    # both passed the check and two pulls built the same stores at once.
    started: list[su.Pull] = []

    def start(self: su.Pull) -> None:
        self.state["running"] = True
        started.append(self)

    monkeypatch.setattr(su.Pull, "start", start)
    first_in, go, second_in = threading.Event(), threading.Event(), threading.Event()
    calls: list[None] = []

    def online() -> bool:
        calls.append(None)
        if len(calls) == 1:
            first_in.set()
            go.wait(5)
        else:
            second_in.set()
        return True

    wiz = su.Wizard(
        su.Gate(lambda pw: pw == "right"),
        mb,
        tmp_path / "st",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=FakeUserApi,
        online=online,
        request=[].append,
    )
    wiz.plan = {"bbox": BOX, "maps": su.plan_maps(mb, BOX, 12, 12, stamp=0)}
    answers: list[str] = []
    first = threading.Thread(target=lambda: answers.append(wiz.start()))
    second = threading.Thread(target=lambda: answers.append(wiz.start()))
    first.start()
    assert first_in.wait(5)
    second.start()
    second_in.wait(1)  # the second tap reaches here only while unguarded
    go.set()
    first.join(5)
    second.join(5)
    assert len(started) == 1 and wiz.pull is started[0]
    assert sorted(answers) == ["A pull is already running.", "Map pull started."]


def test_the_sharper_pictures_follow_the_maps_the_same_tap_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(su.Pull, "start", lambda self: None)
    asked: list[tuple[Any, ...]] = []
    internet: list[bool] = []  # none yet, or the page samples real tiles
    wiz = su.Wizard(
        su.Gate(lambda pw: pw == "right"),
        mb,
        tmp_path / "st",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=FakeUserApi,
        online=lambda: bool(internet),
        request=[].append,
    )
    monkeypatch.setattr(wiz.sharper, "after", lambda *a: asked.append(a))
    page = wiz.make_plan({"position": "39.2, -98.4"}, "c").decode()
    assert "Get sharper satellite pictures after the maps" in page
    internet.append(True)
    form = {"sharper": "1", "matter": "39.2, -98.4", "sharper_gb": "5"}
    with pytest.raises(ValueError, match="Line 1"):
        wiz.start_maps(form | {"matter": "nowhere"})
    assert wiz.pull is None
    wiz.start_maps(form | {"only": "places"})
    assert not asked
    wiz.start_maps(form)
    assert asked[0][0].endswith("-imagery") and asked[0][2:4] == ("39.2, -98.4", "5")
    wiz.start_maps({})
    assert len(asked) == 1


def test_the_browser_map_lists_no_add_on_and_other_nodes_copy_them(
    tmp_path: Path,
) -> None:
    entries = []
    names = [f"aor-270123-1200-{kind}" for kind in ("imagery", "close1", "fine1")]
    for name in names:
        with sqlite3.connect(tmp_path / f"{name}.mbtiles") as db:
            db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        entries.append({"id": name, "title": name})
    su.publish_manifest(tmp_path, entries)
    listed = json.loads((tmp_path / "manifest.json").read_text())
    assert [m["id"] for m in listed["maps"]] == [e["id"] for e in entries]
    assert [m["id"] for m in listed["sources"]] == ["aor-270123-1200-imagery"]
    su.publish_manifest(tmp_path, entries[:1])
    assert "sources" not in json.loads((tmp_path / "manifest.json").read_text())


# --- applying -------------------------------------------------------------------


@pytest.fixture
def node_conf(tmp_path: Path) -> Path:
    conf = tmp_path / "conf"
    conf.mkdir()
    ex = FTX / "examples"
    dep = yaml.safe_load((ex / "deployment.yml").read_text())
    dep["maps"] = []
    (conf / "deployment.yml").write_text(yaml.safe_dump(dep))
    (conf / "node.yml").write_text((ex / "nodes" / "mule-a.yml").read_text())
    (conf / "secrets.env").write_text("WIFI_PSK=example-only-passphrase\n")
    (conf / "secrets.env").chmod(0o600)
    return conf


def _stage(staging: Path, mid: str) -> None:
    staging.mkdir(parents=True, exist_ok=True)
    mb.synthetic(staging / f"{mid}.mbtiles", BOX, (10, 11))


def test_apply_adds_beside_what_is_there_and_renders_the_portal(
    tmp_path: Path, node_conf: Path
) -> None:
    staging, maps_dir, root = tmp_path / "st", tmp_path / "maps", tmp_path / "root"
    restarted: list[int] = []
    for i, mid in enumerate(["aor-a-topo", "aor-b-topo"]):
        _stage(staging, mid)
        su.request_apply(staging)(
            {"add": [{"id": mid, "title": f"T{i}"}], "remove": []}
        )
        got = su.apply(
            staging, maps_dir, node_conf, mb, render, root, lambda: restarted.append(1)
        )
    assert got == ["aor-a-topo", "aor-b-topo"]
    assert sorted(p.stem for p in maps_dir.glob("*.mbtiles")) == got
    assert len(restarted) == 2 and not (staging / "request.json").exists()
    martin = (root / "etc/fml-ftx/martin.yaml").read_text()
    assert "aor-a-topo" in martin and "aor-b-topo" in martin
    portal = (root / "var/lib/fml-ftx/www/index.html").read_text()
    assert 'href="/sources/aor-b-topo.xml"' in portal
    manifest = json.loads((maps_dir / "manifest.json").read_text())
    assert [m["id"] for m in manifest["maps"]] == got
    assert manifest["maps"][0]["sha256"] == su.file_sha256(
        maps_dir / "aor-a-topo.mbtiles"
    )


def test_apply_removes_and_replaces_on_request(tmp_path: Path, node_conf: Path) -> None:
    staging, maps_dir, root = tmp_path / "st", tmp_path / "maps", tmp_path / "root"
    ask = su.request_apply(staging)
    for mid in ["aor-a-topo", "aor-b-topo"]:
        _stage(staging, mid)
        ask({"add": [{"id": mid, "title": mid}], "remove": []})
        su.apply(staging, maps_dir, node_conf, mb, render, root)
    ask({"add": [], "remove": ["aor-a-topo"]})
    assert su.apply(staging, maps_dir, node_conf, mb, render, root) == ["aor-b-topo"]
    assert not (root / "var/lib/fml-ftx/www/sources/aor-a-topo.xml").exists()
    _stage(staging, "aor-c-topo")
    ask({"add": [{"id": "aor-c-topo", "title": "c"}], "remove": [], "replace": True})
    assert su.apply(staging, maps_dir, node_conf, mb, render, root) == ["aor-c-topo"]
    assert [p.stem for p in maps_dir.glob("*.mbtiles")] == ["aor-c-topo"]


def test_apply_refuses_a_bad_store_or_id_and_moves_nothing(
    tmp_path: Path, node_conf: Path
) -> None:
    staging, maps_dir = tmp_path / "st", tmp_path / "maps"
    staging.mkdir()
    (staging / "aor-x-topo.mbtiles").write_bytes(b"not sqlite")
    ask = su.request_apply(staging)
    ask({"add": [{"id": "aor-x-topo", "title": "x"}], "remove": []})
    with pytest.raises(Exception):  # noqa: B017 - validate or sqlite, either refuses
        su.apply(staging, maps_dir, node_conf, mb, render, tmp_path / "r")
    assert not maps_dir.exists() or not list(maps_dir.glob("*.mbtiles"))
    (staging / su.REQUEST).unlink()  # main() moves a refused request aside
    ask({"add": [{"id": "../etc", "title": "x"}], "remove": []})
    with pytest.raises(su.SetupError, match="refused"):
        su.apply(staging, maps_dir, node_conf, mb, render, tmp_path / "r")


@pytest.mark.parametrize("missing", ["format", "minzoom", "maxzoom", "attribution"])
def test_apply_refuses_a_store_without_what_the_map_list_needs(
    tmp_path: Path, node_conf: Path, missing: str
) -> None:
    staging, maps_dir = tmp_path / "st", tmp_path / "maps"
    _stage(staging, "aor-q-topo")
    with sqlite3.connect(staging / "aor-q-topo.mbtiles") as db:
        db.execute("DELETE FROM metadata WHERE name=?", (missing,))
    before = (node_conf / "deployment.yml").read_text()
    su.request_apply(staging)(
        {"add": [{"id": "aor-q-topo", "title": "q"}], "remove": []}
    )
    with pytest.raises(su.SetupError, match=missing):
        su.apply(staging, maps_dir, node_conf, mb, render, tmp_path / "r")
    # Nothing moved: the store waits in staging and the map list is as it was.
    assert (staging / "aor-q-topo.mbtiles").exists()
    assert not maps_dir.exists() or not list(maps_dir.glob("*.mbtiles"))
    assert (node_conf / "deployment.yml").read_text() == before


# --- the area picker's base map ---------------------------------------------------


def _never(*_a: object) -> bytes:
    raise AssertionError("a tile outside the world was looked for")


@pytest.mark.parametrize(
    ("z", "x", "y"),
    [
        (64, 0, 0),  # sqlite cannot hold 2**64 - 1: the request failed
        (su.PICKER_MAX_ZOOM + 1, 0, 0),
        (3, 8, 0),
        (3, 0, 8),
    ],
)
def test_the_area_picker_looks_for_no_tile_outside_the_world(
    z: int, x: int, y: int
) -> None:
    fake = types.SimpleNamespace(SOURCES=mb.SOURCES, fetch_http=_never)
    assert su.basemap_tile(z, x, y, lambda: True, fake, _never) is None


def test_the_area_picker_reads_a_tile_inside_the_world(tmp_path: Path) -> None:
    maps = tmp_path / "maps"
    maps.mkdir()
    mb.synthetic(maps / "aor-x-topo.mbtiles", BOX, (10, 10))
    with sqlite3.connect(maps / "aor-x-topo.mbtiles") as db:
        _z, x, row = db.execute(
            "SELECT zoom_level, tile_column, tile_row FROM tiles LIMIT 1"
        ).fetchone()
    y = (2**10 - 1) - row
    fake = types.SimpleNamespace(SOURCES=mb.SOURCES, fetch_http=_never)
    assert su.basemap_tile(10, x, y, lambda: True, fake, su.local_tile(maps))


# --- an access node copying the host's maps -------------------------------------


def wifi_route() -> str:
    """Answer as a route leaving by the Wi-Fi mesh radio does."""
    return "wifi"


class Served:
    """A fake host: files under a directory, with HTTP range support."""

    def __init__(self, root: Path) -> None:
        """Serve files under root; remember each request."""
        self.root, self.calls = root, []

    def __call__(self, url: str, start: int = 0) -> io.BytesIO:
        """Open url from start, as a ranged GET would."""
        rel = urllib.parse.urlparse(url).path.removeprefix("/maps/")
        self.calls.append((rel, start))
        data = (self.root / rel).read_bytes()[start:]
        resp = io.BytesIO(data)
        resp.status = 206 if start else 200  # type: ignore[attr-defined]
        return resp


def test_sync_copies_the_host_resumes_and_then_stays_quiet(
    tmp_path: Path, node_conf: Path
) -> None:
    host_maps, here = tmp_path / "host", tmp_path / "here"
    host_staging = tmp_path / "hst"
    _stage(host_staging, "aor-h-topo")
    su.request_apply(host_staging)({"add": [{"id": "aor-h-topo", "title": "h"}]})
    su.apply(host_staging, host_maps, node_conf, mb, render, tmp_path / "hr")
    staging = tmp_path / "st"
    staging.mkdir()
    whole = (host_maps / "aor-h-topo.mbtiles").read_bytes()
    (staging / "aor-h-topo.mbtiles").write_bytes(whole[:1000])  # interrupted earlier
    served = Served(host_maps)
    asked: list[dict] = []
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    assert ("aor-h-topo.mbtiles", 1000) in served.calls
    assert (staging / "aor-h-topo.mbtiles").read_bytes() == whole
    assert asked == [
        {"add": [{"id": "aor-h-topo", "title": "h"}], "remove": [], "replace": True}
    ]
    su.request_apply(staging)(asked[0])
    su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    assert not su.sync(
        "http://host", here, staging, asked.append, served, route=wifi_route
    )


def test_sync_copies_only_the_maps_this_node_lacks(
    tmp_path: Path, node_conf: Path
) -> None:
    # Finding setup-6: every map already here was copied into staging again
    # on each change, which can need as much free space as all of them.
    host_maps = _host_with(tmp_path, node_conf)
    here, staging, asked = tmp_path / "here", tmp_path / "st", []
    served = Served(host_maps)
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    su.request_apply(staging)(asked[-1])
    su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    kept = (here / "aor-h-topo.mbtiles").stat()
    _stage(tmp_path / "hst", "aor-i-topo")
    su.request_apply(tmp_path / "hst")({"add": [{"id": "aor-i-topo", "title": "i"}]})
    su.apply(tmp_path / "hst", host_maps, node_conf, mb, render, tmp_path / "hr")
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    assert sorted(p.name for p in staging.glob("*.mbtiles")) == ["aor-i-topo.mbtiles"]
    assert asked[-1] == {
        "add": [
            {"id": "aor-h-topo", "title": "h", "keep": True},
            {"id": "aor-i-topo", "title": "i"},
        ],
        "remove": [],
        "replace": True,
    }
    su.request_apply(staging)(asked[-1])
    assert su.apply(staging, here, node_conf, mb, render, tmp_path / "r") == [
        "aor-h-topo",
        "aor-i-topo",
    ]
    assert (here / "aor-h-topo.mbtiles").stat().st_ino == kept.st_ino
    assert not su.sync("http://host", here, staging, asked.append, served)


def test_an_abandoned_pull_does_not_replace_an_installed_map(
    tmp_path: Path, node_conf: Path
) -> None:
    # Codex review of finding setup-6's fix: the sync asked for a map this node
    # has by id only, and apply took a part-made store of that id from staging.
    host_maps = _host_with(tmp_path, node_conf)
    here, staging, asked = tmp_path / "here", tmp_path / "st", []
    served = Served(host_maps)
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    su.request_apply(staging)(asked[-1])
    su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    good = su.file_sha256(here / "aor-h-topo.mbtiles")
    abandoned = staging / "aor-h-topo.mbtiles"
    mb.synthetic(abandoned, BOX, (10, 10))  # valid, but one zoom short
    _stage(tmp_path / "hst", "aor-i-topo")
    su.request_apply(tmp_path / "hst")({"add": [{"id": "aor-i-topo", "title": "i"}]})
    su.apply(tmp_path / "hst", host_maps, node_conf, mb, render, tmp_path / "hr")
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    su.request_apply(staging)(asked[-1])
    got = su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    assert got == ["aor-h-topo", "aor-i-topo"]
    assert su.file_sha256(here / "aor-h-topo.mbtiles") == good


def test_a_node_with_internet_downloads_the_maps_itself(
    tmp_path: Path, node_conf: Path
) -> None:
    # The Program Owner's rule (2026-12-14): WAN when the node has it.
    host_maps, here = tmp_path / "host", tmp_path / "here"
    host_staging = tmp_path / "hst"
    _stage(host_staging, "aor-h-topo")
    su.request_apply(host_staging)({"add": [{"id": "aor-h-topo", "title": "h"}]})
    su.apply(host_staging, host_maps, node_conf, mb, render, tmp_path / "hr")
    manifest = json.loads((host_maps / "manifest.json").read_text())
    recipe = manifest["maps"][0]["pull"]
    assert recipe["source"] == "usgs-topo" and len(recipe["bounds"]) == 4
    served = Served(host_maps)
    pulled: list[str] = []

    def from_source(m: dict, staging: Path) -> bool:
        pulled.append(m["id"])
        mb.synthetic(staging / m["file"], BOX, (10, 11))
        return True

    asked: list[dict] = []
    staging = tmp_path / "st"
    assert su.sync(
        "http://host", here, staging, asked.append, served, lambda: True, from_source
    )
    assert pulled == ["aor-h-topo"]
    assert [c for c in served.calls if c[0] != "manifest.json"] == []  # no copy
    su.request_apply(staging)(asked[0])
    su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    # Its own store differs byte for byte from the host's; it is not copied again.
    assert not su.sync(
        "http://host", here, staging, asked.append, served, lambda: True, from_source
    )
    # Without internet the same map is copied from the host, over Wi-Fi.
    assert su.sync(
        "http://host",
        tmp_path / "other",
        tmp_path / "st2",
        asked.append,
        served,
        route=wifi_route,
    )
    assert ("aor-h-topo.mbtiles", 0) in served.calls


def test_the_estimate_samples_the_whole_plan(tmp_path: Path) -> None:
    import random

    bbox = su.aor_bbox(38.03, -98.02)
    maps = su.plan_maps(mb, bbox, 14, 13)
    every = set(mb.tiles_in(bbox, (10, 14)))
    picked = su.sample_tiles(mb, bbox, (10, 14), 500, random.Random(1))  # noqa: S311 - a test sample
    assert len(picked) == 500 and set(picked) <= every
    # Uniform over tiles, so the deepest zoom, most of the plan, gets most picks.
    deep = sum(1 for z, _x, _y in picked if z == 14) / len(picked)
    assert 0.6 < deep < 0.85
    ticks = iter(range(10**6))
    e = su.estimate_pull(
        mb,
        maps,
        bbox,
        fetch=lambda _url: b"x" * 1000,
        clock=lambda: next(ticks) * 0.05,
        rng=random.Random(2),  # noqa: S311 - a test sample
        n=10,
        workers=4,
    )
    tiles = sum(m["tiles"] for m in maps)
    assert e["bytes"] == pytest.approx(tiles * 1000)
    assert e["seconds"] == pytest.approx(tiles * (0.05 + su.BUILD_DELAY_S) / 4)


def test_sync_refuses_a_file_that_does_not_match_the_manifest(tmp_path: Path) -> None:
    host = tmp_path / "host"
    host.mkdir()
    (host / "aor-z-topo.mbtiles").write_bytes(b"tampered")
    (host / "manifest.json").write_text(
        json.dumps(
            {
                "maps": [
                    {
                        "id": "aor-z-topo",
                        "title": "z",
                        "file": "aor-z-topo.mbtiles",
                        "size": 8,
                        "sha256": "0" * 64,
                    }
                ]
            }
        )
    )
    with pytest.raises(su.SetupError, match="checksum"):
        su.sync(
            "http://host",
            tmp_path / "here",
            tmp_path / "st",
            [].append,
            Served(host),
            route=wifi_route,
        )
    assert not (tmp_path / "st" / "aor-z-topo.mbtiles").exists()


def _listed(host: Path, mid: str, file: str, data: bytes) -> dict:
    """Serve data as file from host and return its manifest entry."""
    (host / file).parent.mkdir(parents=True, exist_ok=True)
    (host / file).write_bytes(data)
    return {
        "id": mid,
        "title": mid,
        "file": file,
        "size": len(data),
        "sha256": su.hashlib.sha256(data).hexdigest(),
    }


def test_sync_copies_only_a_store_named_for_its_map_id(
    tmp_path: Path, node_conf: Path
) -> None:
    # A host, or anything answering as one, chose the file name staging wrote:
    # request.json there is an order to the root step (finding setup-1).
    host_maps = _host_with(tmp_path, node_conf)
    manifest = json.loads((host_maps / "manifest.json").read_text())
    order = json.dumps({"ap_password": "example-chosen-by-host"}).encode()
    bad = [
        _listed(host_maps, "x", su.REQUEST, order),
        _listed(host_maps, "aor-q-topo", "../escape.mbtiles", b"outside staging"),
        _listed(host_maps, "aor-r-topo", "aor-s-topo.mbtiles", b"another map's"),
        _listed(host_maps, "Not_A_Map", "Not_A_Map.mbtiles", b"no map id"),
    ]
    manifest["maps"] += bad
    (host_maps / "manifest.json").write_text(json.dumps(manifest))
    here, staging, asked = tmp_path / "here", tmp_path / "node" / "st", []
    served = Served(host_maps)
    assert su.sync("http://host", here, staging, asked.append, served, route=wifi_route)
    assert not (staging / su.REQUEST).exists()
    assert not (staging.parent / "escape.mbtiles").exists()
    assert sorted(p.name for p in staging.glob("*.mbtiles")) == ["aor-h-topo.mbtiles"]
    assert {c[0] for c in served.calls} == {"manifest.json", "aor-h-topo.mbtiles"}
    assert asked == [
        {"add": [{"id": "aor-h-topo", "title": "h"}], "remove": [], "replace": True}
    ]
    why = (staging / su.SYNC_REFUSED).read_text()
    for m in bad:
        assert repr(m["id"]) in why
    # The maps it may copy are then in step: no copy and no apply every run.
    su.request_apply(staging)(asked[0])
    su.apply(staging, here, node_conf, mb, render, tmp_path / "r")
    assert not su.sync("http://host", here, staging, asked.append, served)
    assert len(asked) == 1


# --- maps cross the mesh only over Wi-Fi or a cable (FML-ADR-092) ---------------


def _host_with(tmp_path: Path, node_conf: Path, size: int = 0) -> Path:
    """Return a host with one map applied, its store padded to size if given."""
    host_maps, host_staging = tmp_path / "host", tmp_path / "hst"
    _stage(host_staging, "aor-h-topo")
    if size:
        with (host_staging / "aor-h-topo.mbtiles").open("ab") as f:
            f.truncate(size)
    su.request_apply(host_staging)({"add": [{"id": "aor-h-topo", "title": "h"}]})
    su.apply(host_staging, host_maps, node_conf, mb, render, tmp_path / "hr")
    return host_maps


@pytest.mark.parametrize("bearer", sorted(su.MAP_COPY_BEARERS))
def test_maps_are_copied_over_wifi_or_a_cable(
    tmp_path: Path, node_conf: Path, bearer: str
) -> None:
    host_maps = _host_with(tmp_path, node_conf)
    staging, asked = tmp_path / "st", []
    assert su.sync(
        "http://host",
        tmp_path / "here",
        staging,
        asked.append,
        Served(host_maps),
        route=lambda: bearer,
    )
    assert (staging / "aor-h-topo.mbtiles").read_bytes() == (
        host_maps / "aor-h-topo.mbtiles"
    ).read_bytes()
    assert not (staging / su.SYNC_WAITING).exists()


@pytest.mark.parametrize("bearer", ["halow", None])
def test_maps_are_not_copied_over_halow_or_an_unknown_route(
    tmp_path: Path, node_conf: Path, bearer: str | None
) -> None:
    host_maps = _host_with(tmp_path, node_conf)
    staging, asked = tmp_path / "st", []
    served = Served(host_maps)
    with pytest.raises(su.PathRefused):
        su.sync(
            "http://host",
            tmp_path / "here",
            staging,
            asked.append,
            served,
            route=lambda: bearer,
        )
    assert [c for c in served.calls if c[0] != "manifest.json"] == []
    assert asked == []
    why = (staging / su.SYNC_WAITING).read_text()
    assert "Wi-Fi mesh or cable" in why and (bearer or "not known") in why
    # Once the route is Wi-Fi the next run copies, and the note goes.
    assert su.sync(
        "http://host",
        tmp_path / "here",
        staging,
        asked.append,
        served,
        route=wifi_route,
    )
    assert not (staging / su.SYNC_WAITING).exists()


def test_a_copy_stops_when_its_route_moves_to_halow_and_resumes_later(
    tmp_path: Path, node_conf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(su, "ROUTE_CHECK_BYTES", 1 << 20)
    host_maps = _host_with(tmp_path, node_conf, size=5 << 20)
    whole = (host_maps / "aor-h-topo.mbtiles").read_bytes()
    answers = iter(["wifi", "wifi", "halow"])  # before, after 1 MiB, after 2 MiB
    staging, asked = tmp_path / "st", []
    served = Served(host_maps)
    with pytest.raises(su.PathRefused):
        su.sync(
            "http://host",
            tmp_path / "here",
            staging,
            asked.append,
            served,
            route=lambda: next(answers),
        )
    kept = (staging / "aor-h-topo.mbtiles").read_bytes()
    assert len(kept) == 2 << 20 and whole.startswith(kept) and asked == []
    assert su.sync(
        "http://host",
        tmp_path / "here",
        staging,
        asked.append,
        served,
        route=wifi_route,
    )
    assert ("aor-h-topo.mbtiles", 2 << 20) in served.calls
    assert (staging / "aor-h-topo.mbtiles").read_bytes() == whole


@pytest.mark.parametrize("kept", [3000, 0.5])
def test_a_part_copy_is_rebuilt_once_the_node_has_internet(
    tmp_path: Path, node_conf: Path, kept: float
) -> None:
    # Finding setup-2: a copy from the host cut off part way is a byte prefix
    # of the host's file, not a store, so a build resuming it failed on every
    # run once the node had internet.
    host_maps = _host_with(tmp_path, node_conf)
    whole = (host_maps / "aor-h-topo.mbtiles").read_bytes()
    staging = tmp_path / "st"
    staging.mkdir()
    cut = int(kept * len(whole)) if kept < 1 else int(kept)
    (staging / "aor-h-topo.mbtiles").write_bytes(whole[:cut])
    tile = mb.png_solid((10, 20, 30))
    asked: list[dict] = []
    assert su.sync(
        "http://host",
        tmp_path / "here",
        staging,
        asked.append,
        Served(host_maps),
        lambda: True,
        lambda m, st: su.pull_from_source(mb, m, st, lambda _u: tile),
        route=wifi_route,
    )
    assert asked == [
        {"add": [{"id": "aor-h-topo", "title": "h"}], "remove": [], "replace": True}
    ]
    assert mb.validate(staging / "aor-h-topo.mbtiles") == []


def test_a_store_that_is_only_busy_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staging = tmp_path / "st"
    _stage(staging, "aor-h-topo")
    before = (staging / "aor-h-topo.mbtiles").read_bytes()

    def busy(*_a: object, **_k: object) -> dict:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(su, "build_parts", busy)
    m = {
        "id": "aor-h-topo",
        "title": "h",
        "file": "aor-h-topo.mbtiles",
        "pull": {"source": "usgs-topo", "bounds": list(BOX), "zooms": [10, 11]},
    }
    with pytest.raises(sqlite3.OperationalError):
        su.pull_from_source(mb, m, staging, _never)
    assert (staging / "aor-h-topo.mbtiles").read_bytes() == before


def test_a_node_with_internet_downloads_whatever_the_mesh_route(
    tmp_path: Path, node_conf: Path
) -> None:
    host_maps = _host_with(tmp_path, node_conf)

    def from_source(m: dict, staging: Path) -> bool:
        mb.synthetic(staging / m["file"], BOX, (10, 11))
        return True

    asked: list[dict] = []
    assert su.sync(
        "http://host",
        tmp_path / "here",
        tmp_path / "st",
        asked.append,
        Served(host_maps),
        lambda: True,
        from_source,
        route=lambda: "halow",
    )


def _route(path: Path, interface: str | None, at: float) -> Path:
    path.write_text(json.dumps({"interface": interface, "boottime": at}))
    return path


def test_the_bearer_to_the_host_is_read_from_the_mesh_timer_s_route(
    tmp_path: Path,
) -> None:
    net = _sysfs(
        tmp_path / "sys",
        {
            "eth0": "bcmgenet",
            "mesh0": render.MESH_DRIVERS["wifi"],
            "mesh1": render.MESH_DRIVERS["halow"],
        },
    )
    node = tmp_path / "node.json"
    node.write_text(json.dumps({"uplink_interface": "eth0"}))
    route = tmp_path / "route.json"

    def bearer(interface: str | None, age: float = 1.0) -> str | None:
        _route(route, interface, 100.0)
        return su.host_bearer(route, node, net, lambda: 100.0 + age)

    assert bearer("mesh0") == "wifi"
    assert bearer("mesh1") == "halow"
    assert bearer("eth0") == "cable"
    assert bearer("wlan9") is None  # neither a mesh radio nor the cable
    assert bearer(None) is None
    assert bearer("mesh0", su.ROUTE_MAX_AGE_S + 1) is None  # the timer stopped
    assert bearer("mesh0", -1) is None  # from before a reboot's clock
    route.unlink()
    assert su.host_bearer(route, node, net, lambda: 1.0) is None
    route.write_text("not json")
    assert su.host_bearer(route, node, net, lambda: 1.0) is None


# --- the web pages --------------------------------------------------------------


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[int, FakeApi]]:
    api = FakeUserApi(admin="right")
    wiz = su.Wizard(
        su.Gate(su.admin_verifier(lambda: api)),
        mb,
        tmp_path / "st",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=lambda: api,
        online=lambda: False,
        request=[].append,
        join_throttle=su.Throttle(2, 600),
    )
    (tmp_path / "maps").mkdir()
    srv = su.http.server.ThreadingHTTPServer(("127.0.0.1", 0), su.make_handler(wiz))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], api
    srv.shutdown()


def _req(
    port: int,
    method: str,
    path: str,
    form: dict | None = None,
    cookie: str = "",
    real_ip: str = "",
) -> tuple[int, dict, str]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    body = urllib.parse.urlencode(form or {})
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if cookie:
        headers["Cookie"] = cookie
    if real_ip:  # what nginx passes on
        headers["X-Real-IP"] = real_ip
    c.request(method, path, body if method == "POST" else None, headers)
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read().decode()


@pytest.mark.parametrize(
    "failure",
    [ConnectionRefusedError, ValueError, http.client.IncompleteRead, 429, 503],
)
def test_setup_outage_does_not_blame_password_or_grant_access(
    server: tuple[int, FakeApi],
    monkeypatch: pytest.MonkeyPatch,
    failure: type[Exception] | int,
) -> None:
    port, api = server
    original = api.post

    def unavailable(path: str, body: dict) -> tuple[int, dict]:
        if isinstance(failure, int):
            return failure, {"error": "private detail"}
        if failure is http.client.IncompleteRead:
            raise failure(b"private detail")
        raise failure("private detail")

    monkeypatch.setattr(api, "post", unavailable)
    login = {"password": "right"}
    status, headers, body = _req(port, "POST", "/setup/login", login)
    assert status == http.client.SERVICE_UNAVAILABLE
    assert "Set-Cookie" not in headers and "Location" not in headers
    assert headers["Cache-Control"] == "no-store"
    assert "unavailable" in body and "wait" in body.lower()
    said = body.partition("</style>")[2]  # the style has its own "right"
    assert "private detail" not in body and login["password"] not in said
    assert "type=password" not in body
    monkeypatch.setattr(api, "post", original)
    assert _req(port, "POST", "/setup/login", login)[0] == http.client.SEE_OTHER


def test_unavailable_sign_in_keeps_attempt_limit() -> None:
    clock = Clock()
    api = FakeApi(admin="right")
    gate = su.Gate(su.admin_verifier(lambda: api), clock)
    for _ in range(su.MAX_FAILED_LOGINS - 1):
        assert gate.login("wrong") is None
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(api, "post", lambda *_: (503, {}))
        with pytest.raises(su.SignInUnavailable):
            gate.login("right")
    assert gate.locked() and not gate.sessions
    assert gate.login("right") is None
    clock.t += su.LOCKOUT_S + 1
    assert gate.login("right")


def test_setup_needs_the_admin_password_and_a_form_token(
    server: tuple[int, FakeApi],
) -> None:
    port, _api = server
    status, _h, body = _req(port, "GET", "/setup/")
    assert status == 200 and "administrator" in body and "Area" not in body
    assert _req(port, "POST", "/setup/login", {"password": "wrong"})[0] == 401
    status, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    assert status == 303
    cookie = headers["Set-Cookie"].split(";")[0]
    assert (
        "HttpOnly" in headers["Set-Cookie"]
        and "SameSite=Strict" in headers["Set-Cookie"]
    )
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    assert (
        _req(port, "POST", "/setup/users", {"names": "kilo", "csrf": csrf}, cookie)[0]
        == 200
    )
    assert "Area of operations" in home
    body = _req(port, "GET", "/setup/people", cookie=cookie)[2]
    assert "<span>kilo</span><form method=post action=block>" in body
    assert "Block</button>" in body
    refused = _req(port, "POST", "/setup/users", {"names": "x"}, cookie)
    assert refused[0] == 403


@pytest.mark.parametrize(
    "path",
    [
        "/join/",
        "/join/?client=atak",
        "/join/?client=itak",
        "/join/?client=browser",
        "/join/portal",
    ],
)
def test_public_signup_retired(server: tuple[int, FakeApi], path: str) -> None:
    port, api = server
    form = {
        "username": "foxtrot",
        "password": "long-enough",
        "password2": "long-enough",
    }
    for method in ("POST", "GET"):
        status, _, body = _req(port, method, path, form if method == "POST" else None)
        assert status == 410
        assert "<form" not in body and "long-enough" not in body
    assert not api.users and not api.logged_in


# --- blocking ---------------------------------------------------------------------


class FakeUserApi(FakeApi):
    """FakeApi with OpenTAKServer's list, deactivate and activate calls."""

    def __init__(self, admin: str = "right", users: tuple[str, ...] = ()) -> None:
        """Hold the users; all start active."""
        super().__init__(admin, users)
        self.active = dict.fromkeys(users, True)

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
        """Answer deactivate and activate as 1.8.4 does; else as FakeApi."""
        if path == "/api/user/add":
            self.active.setdefault(body["username"], True)
        if path in ("/api/user/deactivate", "/api/user/activate"):
            assert self.logged_in
            self.active[body["username"]] = path.endswith("/activate")
            return 200, {"success": True}
        return super().post(path, body)

    def open(self, url: str, timeout: float = 10) -> io.BytesIO:
        """Serve /api/users/all."""
        assert url == "/api/users/all" and self.logged_in
        rows = [{"username": "administrator", "active": True}]
        rows += [{"username": "gw_mule_a", "active": True}]
        rows += [{"username": n, "active": a} for n, a in self.active.items()]
        return io.BytesIO(json.dumps(rows).encode())


def test_blocking_deactivates_and_unblocking_restores() -> None:
    api = FakeUserApi(users=("alpha", "bravo"))
    assert su.list_users("right", api) == [("alpha", True), ("bravo", True)]
    su.set_blocked("alpha", True, "right", api)
    assert su.list_users("right", api) == [("alpha", False), ("bravo", True)]
    su.set_blocked("alpha", False, "right", api)
    assert api.active["alpha"] is True
    with pytest.raises(su.SetupError):
        su.set_blocked("administrator", True, "right", api)
    with pytest.raises(su.SetupError):
        su.set_blocked("alpha", True, "wrong", api)


def test_names_that_differ_only_in_capitals_keep_the_list_working() -> None:
    """BB-61: one such pair hid every account, so nobody could be blocked."""
    api = FakeUserApi(users=("Rescue", "rescue", "bravo"))
    api.active["Rescue"] = False
    names = [("Rescue", False), ("bravo", True), ("rescue", True)]
    assert su.list_users("right", api) == names


def test_a_blocked_person_cannot_return_by_changing_a_capital() -> None:
    api = FakeUserApi(users=("Rescue",))
    api.active["Rescue"] = False
    assert su.add_users(["rescue"], "right", api) == [("rescue", "", "already exists")]
    assert "rescue" not in api.active


@pytest.mark.parametrize("name", ["Administrator", "GW_test", "gw_radio"])
def test_service_accounts_cannot_be_changed_by_participant_form(name: str) -> None:
    api = FakeUserApi(users=(name,))
    with pytest.raises(su.SetupError):
        su.set_blocked(name, True, "right", api)
    assert api.active[name] and not api.logged_in


@pytest.mark.parametrize("value", [None, "", "yes", "false"])
def test_incomplete_request_never_reactivates_an_account(
    tmp_path: Path, value: str | None
) -> None:
    api = FakeUserApi(users=("example",))
    api.active["example"] = False
    wizard = _wizard(tmp_path, tmp_path / "conf", [].append)
    wizard.api = lambda: api
    form = {"name": "example"}
    if value is not None:
        form["blocked"] = value
    with pytest.raises(su.SetupError):
        wizard.block(form)
    assert not api.active["example"]


@pytest.mark.parametrize("reported", [True, None, "false", 0])
def test_block_requires_matching_boolean_readback(
    tmp_path: Path, reported: object
) -> None:
    api = FakeUserApi(users=("example",))
    wizard = _wizard(tmp_path, tmp_path / "conf", [].append)
    wizard.api = lambda: api

    def stale(url: str, timeout: float = 10) -> io.BytesIO:
        return io.BytesIO(
            json.dumps(
                [
                    {"username": "administrator", "active": True},
                    {"username": "example", "active": reported},
                ]
            ).encode()
        )

    api.open = stale
    with pytest.raises(su.SetupError):
        wizard.block({"name": "example", "blocked": "1"})


def test_missing_roster_does_not_clear_local_blocks(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    su.write_blocked(conf, ["example"], lambda: None)
    asked: list[dict] = []
    wizard = _wizard(tmp_path, conf, asked.append)
    api = FakeUserApi()
    api.open = lambda *args, **kwargs: io.BytesIO(b"null")
    wizard.api = lambda: api
    assert "could not be read" in wizard._accounts_html("token")
    assert asked == []


def test_omitted_account_does_not_erase_a_certificate_block(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    su.write_blocked(conf, ["example"], lambda: None)
    asked: list[dict] = []
    wizard = _wizard(tmp_path, conf, asked.append)
    wizard.sync_blocked([("other", True)])
    assert asked == []
    wizard.sync_blocked([("other", False)])
    assert asked == [{"blocklist": ["example", "other"]}]
    wizard.sync_blocked([("example", True), ("other", False)])
    assert asked[-1] == {"blocklist": ["other"]}


def test_block_confirms_only_local_account_state(tmp_path: Path) -> None:
    api = FakeUserApi(users=("example",))
    asked: list[dict] = []
    wizard = _wizard(tmp_path, tmp_path / "conf", asked.append)
    wizard.api = lambda: api
    message = wizard.block({"name": "example", "blocked": "1"})
    assert "blocked" in message and "existing connections" in message
    assert asked == [{"blocklist": ["example"]}]
    assert "unblocked" in wizard.block({"name": "example", "blocked": "0"})


def test_disconnect_needs_a_single_use_review(tmp_path: Path) -> None:
    asked: list[dict] = []
    wiz = _wizard(tmp_path, tmp_path / "conf", asked.append)
    api = FakeUserApi(users=("alpha",))
    wiz.api = lambda: api
    port = _serve(wiz)

    def login() -> tuple[str, str]:
        _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
        cookie = headers["Set-Cookie"].split(";")[0]
        home = _req(port, "GET", "/setup/", cookie=cookie)[2]
        people = _req(port, "GET", "/setup/people", cookie=cookie)[2]
        assert "action=review-disconnect" in people
        assert "action=disconnect>" not in people + home
        return cookie, home.split("name=csrf value=")[1].split(">")[0]

    cookie, csrf = login()

    def review() -> dict[str, str]:
        status, headers, body = _req(
            port, "POST", "/setup/review-disconnect", {"csrf": csrf}, cookie
        )
        assert status == 200 and headers["Cache-Control"] == "no-store"
        assert "Cancel" in body and "Disconnect everyone now" in body
        token = body.split("name=review value=")[1].split(">")[0]
        return {"csrf": csrf, "review": token, "decision": "confirm"}

    path = "/setup/disconnect"
    _req(port, "POST", path, {"csrf": csrf}, cookie)
    assert not asked
    form = review()
    assert _req(port, "POST", path, form)[0] != 303
    assert _req(port, "POST", path, {**form, "csrf": "bad"}, cookie)[0] == 403
    other, other_csrf = login()
    _req(port, "POST", path, {**form, "csrf": other_csrf}, other)
    _req(port, "POST", path, {**form, "decision": "cancel"}, cookie)
    _req(port, "POST", path, form, cookie)
    assert not asked
    missing = review()
    del missing["decision"]
    _req(port, "POST", path, missing, cookie)
    assert not asked
    queued = review()
    wiz.staging.mkdir(exist_ok=True)
    pending = wiz.staging / "request.json"
    pending.write_text(json.dumps({"add": []}))
    response = _req(port, "POST", path, queued, cookie)[2]
    assert "pending" in response and "action=review-disconnect" not in response
    assert not asked
    pending.unlink()
    _req(port, "POST", path, queued, cookie)
    assert not asked
    stale, form = review(), review()
    _req(port, "POST", path, stale, cookie)
    assert not asked
    assert "Disconnect requested" in _req(port, "POST", path, form, cookie)[2]
    _req(port, "POST", path, form, cookie)
    assert asked == [{"disconnect": True}]
    form = review()
    now = wiz.gate.clock()
    wiz.gate.clock = lambda: now + su.SESSION_S + 1
    _req(port, "POST", path, form, cookie)
    assert asked == [{"disconnect": True}]


def test_disconnect_checks_reload_before_and_after_queueing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    (conf / su.RELOAD_PENDING).touch()
    with pytest.raises(su.SetupError, match="blocklist"):
        wiz.disconnect()
    assert not asked
    calls = []
    monkeypatch.setattr(su.subprocess, "run", lambda *a, **kw: calls.append(a))
    su.request_apply(tmp_path / "staging")({"disconnect": True})
    assert su.main(["apply", "--state", str(tmp_path), "--conf", str(conf)]) != 0
    assert not calls and not (tmp_path / "staging/request.json").exists()
    assert (conf / su.RELOAD_PENDING).exists()
    (conf / su.RELOAD_PENDING).unlink()
    su.request_apply(tmp_path / "staging")({"disconnect": True})
    assert su.main(["apply", "--state", str(tmp_path), "--conf", str(conf)]) == 0
    assert len(calls) == 1 and calls[0][0][-1] == "eud_handler_ssl.service"


def test_disconnect_writer_cannot_replace_a_waiting_action(tmp_path: Path) -> None:
    ask = su.request_apply(tmp_path)
    pending = {"blocklist": ["alpha"]}
    ask(pending)
    with pytest.raises(su.SetupError):
        ask({"disconnect": True})
    assert json.loads((tmp_path / "request.json").read_text()) == pending


def test_disconnect_everyone_asks_the_root_step(tmp_path: Path) -> None:
    asked: list[dict] = []
    wiz = su.Wizard(
        su.Gate(lambda _pw: True),
        mb,
        tmp_path / "st",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=FakeUserApi,
        request=asked.append,
    )
    wiz.disconnect()
    assert asked == [{"disconnect": True}]


# --- one setup for every node ---------------------------------------------------


def _render_ok(tmp: Path, deployment: dict, node: dict, secrets_env: dict) -> None:
    sec = tmp / f"{node['name']}.env"
    sec.write_text("".join(f"{k}={v}\n" for k, v in secrets_env.items()))
    sec.chmod(0o600)
    render.check(deployment, node)
    files = render.render(
        deployment, node, render.read_secrets(sec), tmp / node["name"]
    )
    assert files


def test_the_host_page_makes_a_deployment_the_renderer_accepts(tmp_path: Path) -> None:
    dep, node, sec = su.host_config("Winter FTX 27", "FTX-WIFI", "a-long-admin-pw")
    assert node["role"] == "authority" and node["address"] == "10.77.0.1"
    assert render.find_secret_keys(dep) == []  # no secret in the shared file
    assert len(sec["WIFI_PSK"]) == su.WIFI_PSK_LENGTH
    assert len(__import__("base64").b64decode(sec["MESHTASTIC_PSK"])) == 32
    assert dep["meshtastic"]["channel_name"] == "WINTERFTX27"
    _render_ok(tmp_path, dep, node, sec)
    hostapd = (tmp_path / "mule-1/etc/hostapd/ftx.conf").read_text()
    assert f"wpa_passphrase={sec['WIFI_PSK']}" in hostapd and "ssid=FTX-WIFI" in hostapd


@pytest.mark.parametrize(
    ("name", "ssid", "pw", "match"),
    [
        ("", "W", "a-long-admin-pw", "name"),
        ("X", "", "a-long-admin-pw", "Wi-Fi"),
        ("X", "W" * 33, "a-long-admin-pw", "Wi-Fi"),
        ("X", "W\tF", "a-long-admin-pw", "Wi-Fi"),
        ("X", "W\u200bF", "a-long-admin-pw", "Wi-Fi"),
        ("X", "W", "short", "password"),
    ],
)
def test_the_host_page_refuses_bad_input(
    name: str, ssid: str, pw: str, match: str
) -> None:
    with pytest.raises(su.SetupError, match=match):
        su.host_config(name, ssid, pw)


def test_a_client_joins_only_after_approval_and_renders(tmp_path: Path) -> None:
    clock = Clock()
    reg = su.NodeRegistry(tmp_path / "nodes.json", clock)
    dep, _node, sec = su.host_config("Ex", "W", "a-long-admin-pw")
    token, code = reg.request("10.77.255.7")
    assert len(code) == su.JOIN_CODE_DIGITS == 6
    assert reg.pending() == [("10.77.255.7", clock.t)]  # the code is not listed
    assert reg.bundle(token, dep, sec) is None
    with pytest.raises(su.SetupError, match="shows that number"):
        reg.approve(f"{(int(code) + 1) % 10**6:06d}")
    assert reg.approve(code) == 2
    b = reg.bundle(token, dep, sec)
    assert b is not None and "OTS_ADMIN_PASSWORD" not in b["secrets"]
    assert b["secrets"]["WIFI_PSK"] == sec["WIFI_PSK"]
    assert b["node"]["role"] == "access" and b["node"]["address"] == "10.77.0.2"
    _render_ok(tmp_path, b["deployment"], b["node"], b["secrets"])
    # A second node gets the next index, and the registry survives a restart.
    _t2, c2 = reg.request("10.77.255.8")
    assert su.NodeRegistry(tmp_path / "nodes.json", clock).approve(c2) == 3


def test_one_waiting_request_per_address(tmp_path: Path) -> None:
    # Anyone who reaches the join API cannot fill the list from one address,
    # and a node that asks again replaces its own request.
    reg = su.NodeRegistry(tmp_path / "nodes.json", Clock())
    _t, first = reg.request("10.77.255.9")
    _t, second = reg.request("10.77.255.9")
    assert len(reg.pending()) == 1
    if first != second:
        with pytest.raises(su.SetupError):
            reg.approve(first)
    assert reg.approve(second) == 2


def test_join_requests_expire_and_a_deployment_stops_at_nine(tmp_path: Path) -> None:
    clock = Clock()
    reg = su.NodeRegistry(tmp_path / "nodes.json", clock)
    _old, code = reg.request("10.77.255.2")
    clock.t += su.JOIN_REQUEST_S
    assert reg.pending() == []
    with pytest.raises(su.SetupError, match="shows that number"):
        reg.approve(code)
    for i in range(8):
        reg.approve(reg.request(f"10.77.255.{10 + i}")[1])
    with pytest.raises(su.SetupError, match="nine"):
        reg.approve(reg.request("10.77.255.30")[1])


def test_setup_mode_is_a_lone_host_on_its_own_subnet(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    wifi = su.setup_mode(conf)
    assert wifi["ssid"].startswith("FERAL MULE - Set Up ")
    assert (conf / su.AP_OPEN).exists()
    assert (conf / su.SETUP_MARKER).exists()
    assert oct((conf / "setup-wifi.txt").stat().st_mode & 0o777) == "0o600"
    assert oct((conf / "secrets.env").stat().st_mode & 0o777) == "0o600"
    dep = yaml.safe_load((conf / "deployment.yml").read_text())
    node = yaml.safe_load((conf / "node.yml").read_text())
    assert node["address"] == su.SETUP_ADDRESS == dep["lan"]["authority_address"]
    # Installing again (the one-line install run twice) keeps the setup Wi-Fi.
    secrets_before = (conf / "secrets.env").read_text()
    assert su.setup_mode(conf) == wifi
    assert (conf / "secrets.env").read_text() == secrets_before
    out = tmp_path / "root"
    render.render(dep, node, render.read_secrets(conf / "secrets.env"), out)
    uplink = (out / "etc/systemd/network/12-ftx-uplink.network").read_text()
    assert "Name=setupnone0" in uplink  # the HaLow port stays out of the bridge
    su.configure(
        conf, {"deployment": dep, "node": node, "secrets": {"WIFI_PSK": "x" * 20}}
    )
    assert not (conf / su.SETUP_MARKER).exists()
    with pytest.raises(su.SetupError, match="already set up"):
        su.setup_mode(conf)


def test_join_runs_batman_on_the_cable() -> None:
    present = su.uplink_for_join(mesh_exists=True)
    absent = su.uplink_for_join(mesh_exists=False)
    assert ["/usr/sbin/ip", "link", "set", "eth0", "master", "bat0"] in present
    add = ["/usr/sbin/ip", "link", "add", "bat0", "type", "batadv"]
    assert absent[0] == add and ["/usr/sbin/ip", "link", "delete", "bat0"] not in absent
    # BB-40: the setup-mode bat0 has learned the phone that sets the node up,
    # and the host kept that phone under the old identity, so it is replaced.
    assert present[:2] == [["/usr/sbin/ip", "link", "delete", "bat0"], add]
    # networkd has to know before the cable makes bat0 change carrier.
    reload = present.index(["/usr/bin/networkctl", "reload"])
    assert reload < present.index(
        ["/usr/sbin/ip", "link", "set", "eth0", "master", "bat0"]
    )


def test_join_holds_bat0_out_of_the_bridge_through_networkd(tmp_path: Path) -> None:
    """BB-6 again: networkd put bat0 back in br0 when the cable attached."""
    text = su.join_network_file(su.join_address(lambda n: bytes([7] * n)))
    assert "Name=bat0" in text and "Address=10.77.255.9/16" in text
    assert "Bridge=" not in text and "KeepMaster" not in text
    assert su.in_join_network("10.77.255.9")
    assert all(su.node_for(k)["address"] != "10.77.255.9" for k in range(1, 10))
    # networkd takes the first matching file by name, whatever its folder.
    assert su.JOIN_NETWORK_FILE < "14-ftx-bat0.network"


def test_a_failed_uplink_command_is_reported(tmp_path: Path) -> None:
    def run(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        bad = "master" in cmd
        return subprocess.CompletedProcess(cmd, int(bad), "", "no such device\n")

    failed = tmp_path / su.UPLINK_ERROR
    nmcli = tmp_path / "nmcli"
    kw = {"mesh_exists": True, "runtime": tmp_path / "run", "nmcli": nmcli}
    assert su.join_uplink(tmp_path, run=run, **kw) == 1
    assert "no such device" in failed.read_text()
    assert (tmp_path / "run" / su.JOIN_NETWORK_FILE).stat().st_mode & 0o777 == 0o644
    seen: list[list[str]] = []

    def ok(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    nmcli.touch()
    assert su.join_uplink(tmp_path, run=ok, **kw) == 0
    assert seen[0] == [str(nmcli), "device", "set", "eth0", "managed", "no"]
    assert not failed.exists()


def test_two_new_nodes_do_not_share_mesh_addresses(tmp_path: Path) -> None:
    """BB-31: two nodes in setup mode on one switch had the same bat0 address."""
    import yaml

    render = su._load("ftx_render", su.HERE / "ftx_render.py")
    macs = set()
    for n in (1, 2):
        conf = tmp_path / str(n)
        su.setup_mode(conf, lambda k, n=n: bytes([n] * k))
        dep = yaml.safe_load((conf / "deployment.yml").read_text())
        macs.add(render.node_mac(dep, 1, 2))
    assert len(macs) == 2


@pytest.mark.parametrize(
    "bad", ["with@sign-12345", "with:colon-1234", "ends-in-a-space ", " starts-with-1"]
)
def test_the_page_refuses_a_password_the_tak_server_would(bad: str) -> None:
    """BB-30: OpenTAKServer refused it after the restart: no setup page left."""
    with pytest.raises(su.SetupError):
        su.host_config("Lab", "LAB", bad)
    su.host_config("Lab", "LAB", "p-ss 'w$rd\" \\ #1")


def _wizard(
    tmp: Path,
    conf: Path,
    request: Callable[[dict], None],
    host: Callable[..., tuple[int, object]] | None = None,
) -> su.Wizard:
    kw = {"host": host} if host else {}
    (tmp / "maps").mkdir(parents=True, exist_ok=True)
    # An empty interface list: this machine's own adapters are not the node's.
    (tmp / "net").mkdir(exist_ok=True)
    return su.Wizard(
        su.Gate(lambda pw: pw == "right"),
        mb,
        tmp / "st",
        tmp / "maps",
        admin_password=lambda: "right",
        api=FakeUserApi,
        online=lambda: False,
        request=request,
        conf=conf,
        sys_net=tmp / "net",
        **kw,
    )


def _serve(wiz: su.Wizard) -> int:
    srv = su.http.server.ThreadingHTTPServer(("127.0.0.1", 0), su.make_handler(wiz))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


#: Fake, as a person would type it.
AP_PASSWORD = "example ap password"  # noqa: S105


def _provision(conf: Path) -> Path:
    """Put a new node in setup mode and give it its Wi-Fi password."""
    import ftx_ap

    su.setup_mode(conf)
    root = conf.parent / f"{conf.name}-root"
    ftx_ap.set_password(
        conf, AP_PASSWORD, root, lambda *_a, **_k: None, lambda _s: None
    )
    return root


def test_one_setup_page_makes_a_host_and_a_client_joins_it(tmp_path: Path) -> None:
    # The host, already set up, holding the shared secrets a client receives.
    hconf = tmp_path / "hconf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(hconf, dep, node, sec)
    (hconf / su.JOIN_SECRETS).write_text(
        f"WIFI_PSK={sec['WIFI_PSK']}\nMESHTASTIC_PSK={sec['MESHTASTIC_PSK']}\n"
    )
    host_asked: list[dict] = []
    host = _wizard(tmp_path / "h", hconf, host_asked.append)
    hport = _serve(host)

    def call(
        path: str, method: str = "GET", *, token: str | None = None
    ) -> tuple[int, Any]:
        c = http.client.HTTPConnection("127.0.0.1", hport, timeout=5)
        # The client asks from its HaLow-side join address, as nginx reports.
        headers = {"X-Real-IP": "10.77.255.40"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        c.request(method, path, headers=headers)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"null")

    # A fresh node in setup mode: the page needs no sign-in yet.
    cconf = tmp_path / "cconf"
    _provision(cconf)
    client_asked: list[dict] = []
    client = _wizard(tmp_path / "c", cconf, client_asked.append, host=call)
    cport = _serve(client)
    body = _req(cport, "GET", "/setup/")[2]
    assert "Start a new exercise" in body and "Join by cable" in body
    _s, _h, body = _req(cport, "POST", "/setup/client")
    assert client_asked[0] == {"uplink": True}
    code = body.split("<p class=code>")[1][:6]
    assert "Waiting for approval" in body
    assert "Back to the main MULE" in body and "https://ots.ftx.lan/setup/" in body
    # Nothing is handed over before approval.
    token = client.joining["token"]
    assert call("/setup/node/status", token=token)[0] == 202
    # The administrator signs in on the host and approves the matching code.
    _s, headers, _ = _req(hport, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    page_ = _req(hport, "GET", "/setup/", cookie=cookie)[2]
    assert code not in page_ and "address 10.77.255.40" in page_
    assert "becomes the backup" in page_ and "passwords included" in page_
    csrf = page_.split("name=csrf value=")[1].split(">")[0]
    _req(hport, "POST", "/setup/approve", {"csrf": csrf, "code": code}, cookie)
    body = _req(cport, "GET", "/setup/")[2]
    assert "Joined" in body
    assert "Back to the main MULE" in body and "<b>EX-WIFI</b>.</li>" in body
    got = client_asked[-1]["configure"]
    assert got["node"]["role"] == "access" and got["node"]["address"] == "10.77.0.2"
    assert got["secrets"]["WIFI_PSK"] == sec["WIFI_PSK"]
    assert "OTS_ADMIN_PASSWORD" not in got["secrets"]
    _render_ok(tmp_path, got["deployment"], got["node"], got["secrets"])


def test_an_approved_node_finishes_joining_with_its_page_closed(
    tmp_path: Path,
) -> None:
    # BB-48: the waiting page was the only thing that asked the host, so a
    # node approved after its page was closed never configured itself.
    hconf = tmp_path / "hconf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(hconf, dep, node, sec)
    (hconf / su.JOIN_SECRETS).write_text(
        f"WIFI_PSK={sec['WIFI_PSK']}\nMESHTASTIC_PSK={sec['MESHTASTIC_PSK']}\n"
    )
    host = _wizard(tmp_path / "h", hconf, lambda _r: None)
    hport = _serve(host)
    tokens: list[str] = []

    def call(
        path: str, method: str = "GET", *, token: str | None = None
    ) -> tuple[int, Any]:
        if path.endswith("/request"):
            tokens.append(path)
        c = http.client.HTTPConnection("127.0.0.1", hport, timeout=5)
        headers = {"X-Real-IP": "10.77.255.40"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        c.request(method, path, headers=headers)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"null")

    cconf = tmp_path / "cconf"
    _provision(cconf)
    client_asked: list[dict] = []
    client = _wizard(tmp_path / "c", cconf, client_asked.append, host=call)
    client.join_poll_s = 0.05
    try:
        cport = _serve(client)
        body = _req(cport, "POST", "/setup/client")[2]
        code = body.split("<p class=code>")[1][:6]
        assert "can be closed" in body and "Keep this page open" not in body
        # The page is closed now: nobody asks the client for it again.
        _s, headers, _ = _req(hport, "POST", "/setup/login", {"password": "right"})
        cookie = headers["Set-Cookie"].split(";")[0]
        page_ = _req(hport, "GET", "/setup/", cookie=cookie)[2]
        csrf = page_.split("name=csrf value=")[1].split(">")[0]
        _req(hport, "POST", "/setup/approve", {"csrf": csrf, "code": code}, cookie)
        deadline = time.monotonic() + 5
        while not any("configure" in a for a in client_asked):
            assert time.monotonic() < deadline, "the node never finished joining"
            time.sleep(0.02)
        time.sleep(0.2)  # several more polls: none may configure it twice
        assert sum("configure" in a for a in client_asked) == 1
        assert len(tokens) == 1 and client.joining is None
        # Opened again later, the page says what happened.
        assert "Joined" in _req(cport, "GET", "/setup/")[2]
        assert client.join_watch is not None
        client.join_watch.join(timeout=2)
        assert not client.join_watch.is_alive()
    finally:
        client.join_stop.set()


def test_the_join_page_answers_while_the_node_is_asking_the_host(
    tmp_path: Path,
) -> None:
    # The node's own asking (BB-48) can wait up to 10 s on a lost host; the
    # page shows its last answer meanwhile instead of waiting behind it.
    stuck, asked = threading.Event(), threading.Event()

    def host(
        path: str, _method: str = "GET", *, token: str | None = None
    ) -> tuple[int, Any]:
        if path.endswith("/request"):
            return 200, {"token": "t", "code": "123456"}
        if asked.is_set():
            stuck.wait(10)
        asked.set()
        return 202, None

    cconf = tmp_path / "cconf"
    _provision(cconf)
    client = _wizard(tmp_path, cconf, lambda _r: None, host=host)
    client.join_poll_s = 0.05
    try:
        assert b"Waiting for approval" in client.setup_client_start()
        time.sleep(0.3)  # the node's next ask is now stuck on the host
        start = time.monotonic()
        body = client.setup_home()
        assert time.monotonic() - start < 1
        assert b"123456" in body and b"Waiting for approval" in body
    finally:
        client.join_stop.set()
        stuck.set()


def test_join_requests_come_only_from_the_halow_side(tmp_path: Path) -> None:
    hconf = tmp_path / "hconf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(hconf, dep, node, sec)
    port = _serve(_wizard(tmp_path / "h", hconf, lambda _r: None))
    # A phone on the host's Wi-Fi gets an address from a node's DHCP slice.
    for ip in ("10.77.1.20", "10.77.0.5", "127.0.0.1"):
        assert _req(port, "POST", "/setup/node/request", real_ip=ip)[0] == 403
    status, _h, body = _req(port, "POST", "/setup/node/request", real_ip="10.77.255.3")
    assert status == 200 and len(json.loads(body)["code"]) == 6


def test_setup_mode_answers_only_on_its_setup_wifi(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    asked: list[dict] = []
    port = _serve(_wizard(tmp_path, conf, asked.append))
    assert _req(port, "GET", "/setup/", real_ip="10.78.4.20")[0] == 200
    # From the HaLow side, where a client waiting to join also has an address.
    assert _req(port, "GET", "/setup/", real_ip="10.77.255.40")[0] == 403
    assert _req(port, "POST", "/setup/client", real_ip="10.77.0.1")[0] == 403
    assert asked == []


def test_the_root_step_configures_only_a_node_in_setup_mode(tmp_path: Path) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)  # set up: no setup-mode marker
    (state / "staging").mkdir(parents=True)
    other = su.host_config("Other", "OTHER", "another-long-pw")
    (state / "staging" / "request.json").write_text(
        json.dumps(
            {"configure": {"deployment": other[0], "node": other[1], "secrets": {}}}
        )
    )
    assert su.main(["apply", "--conf", str(conf), "--state", str(state)]) == 1
    assert yaml.safe_load((conf / "deployment.yml").read_text())["name"] == "Ex"


def test_the_host_page_asks_for_the_configuration(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    _provision(conf)
    asked: list[dict] = []
    port = _serve(_wizard(tmp_path, conf, asked.append))
    form = {
        "exercise": "Winter",
        "ssid": "WINTER",
        "password": "a-long-admin-pw",
        "password2": "a-long-admin-pw",
    }
    assert _req(port, "POST", "/setup/host", {**form, "password2": "x"})[0] == 400
    body = _req(port, "POST", "/setup/host", form)[2]
    cfg = asked[0]["configure"]
    assert cfg["node"]["role"] == "authority"
    assert cfg["secrets"]["OTS_ADMIN_PASSWORD"] == "a-long-admin-pw"  # noqa: S105
    # The page cannot read the Wi-Fi password; the root step adds it.
    assert "WIFI_PSK" not in cfg["secrets"] and "WINTER" in body
    su.configure(conf, cfg)
    assert f"WIFI_PSK={AP_PASSWORD}\n" in (conf / "secrets.env").read_text()


def test_the_first_setup_asks_one_thing_per_step(tmp_path: Path) -> None:
    """Host or client first; the host's details on a page of their own."""
    conf = tmp_path / "conf"
    _provision(conf)
    port = _serve(_wizard(tmp_path, conf, [].append))
    choice = _req(port, "GET", "/setup/")[2]
    assert "Step 2 of 3" in choice and "name=exercise" not in choice
    assert "href=host" in choice and "action=client" in choice
    details = _req(port, "GET", "/setup/host")[2]
    assert "Step 3 of 3" in details and "action=host" in details
    assert "name=exercise" in details and "name=cert_days" in details
    # A refused form keeps the person on the step they were typing in.
    form = {"exercise": "W", "ssid": "W", "password": "a-long-admin-pw"}
    status, _h, body = _req(port, "POST", "/setup/host", {**form, "password2": "x"})
    assert status == 400 and "Step 3 of 3" in body and "do not match" in body


def test_the_host_page_puts_what_needs_the_administrator_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Winter FTX", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    wiz = _wizard(tmp_path, conf, [].append)
    wiz.clock_state = tmp_path / "clock.json"
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    body = wiz.home("tok").decode()
    assert "<h1>Winter FTX</h1>" in body and f"Main MULE, {node['name']}" in body
    needs = body.index("Needs you (1)")
    assert needs < body.index("Area of operations")
    assert needs < body.index("<h3>Clock not set") < body.index("Area of")
    wiz.registry.request("10.77.255.40")
    assert "Needs you (2)" in wiz.home("tok").decode()
    # Nothing waiting: no box, and the clock moves under More.
    wiz.registry = su.NodeRegistry(tmp_path / "none-waiting.json")
    wiz.clock_state.write_text(json.dumps({"reason": "set from the phones"}))
    body = wiz.home("tok").decode()
    assert "Needs you" not in body and "Clock set" in body
    assert body.index("<summary>More") < body.index("Set the clock from this phone")
    # Enough phones check the clock: nothing for a person to press.
    for state in (
        {"reason": "set since this boot", "source": "phones", "phones_offset": 0.2},
        {"reason": "network time", "source": "network", "network": True},
        {"reason": "set from the phones", "source": "phones", "action": "step"},
    ):
        wiz.clock_state.write_text(json.dumps(state))
        body = wiz.home("tok").decode()
        assert "Set the clock from this phone" not in body
        assert "corrects itself" in body
    # Network time that set the clock and then went away corrects nothing.
    gone = {"reason": "set since this boot", "source": "network", "network": False}
    wiz.clock_state.write_text(json.dumps(gone))
    body = wiz.home("tok").decode()
    assert "Set the clock from this phone" in body
    assert "corrects itself" not in body


def test_the_setup_pages_follow_the_phones_dark_mode() -> None:
    assert "@media (prefers-color-scheme:dark)" in su.ftx_look.STYLE
    assert "color-scheme:light dark" in su.ftx_look.STYLE


# --- Meshtastic radios (backlog B-16) ------------------------------------------


def test_radio_swap_keeps_a_private_node_record_private(tmp_path: Path) -> None:
    import stat

    radio = _load("ftx_radio_for_setup", FTX / "ftx_radio.py")
    record = tmp_path / "node.yml"
    record.write_text(yaml.safe_dump({"role": "access"}))
    record.chmod(stat.S_IRUSR | stat.S_IWUSR)
    radio.set_lora_device(tmp_path, str(tmp_path / "new"))
    assert not record.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)


@pytest.mark.parametrize("cut", [None, "file", "directory"])
def test_radio_swap_preserves_node_record_across_sync_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str | None
) -> None:
    """Exercise the gateway pre-start path without the optional radio package."""
    import os
    import stat

    radio = _load("ftx_radio_for_setup", FTX / "ftx_radio.py")
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    node["lora_device"] = str(tmp_path / "missing")
    su.write_conf(conf, dep, node, sec)
    record = conf / "node.yml"
    old = record.read_bytes()
    mode = stat.S_IMODE(record.stat().st_mode)
    dev = tmp_path / "replacement"
    dev.touch()
    link = tmp_path / "gateway"
    monkeypatch.setattr(radio, "try_connect", lambda *_: object())
    monkeypatch.setattr(radio, "configure", lambda *args, **kwargs: None)
    calls = []
    sync = os.fsync

    def interrupt(fd: int) -> None:
        step = "directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"
        calls.append(step)
        if step == cut:
            raise OSError("simulated loss")
        sync(fd)

    with record.open("rb") as reader, monkeypatch.context() as fault:
        fault.setattr(os, "fsync", interrupt)
        if cut:
            with pytest.raises(OSError, match="simulated loss"):
                radio.ensure(conf, link, [str(dev)])
            assert not link.is_symlink()
        else:
            assert radio.ensure(conf, link, [str(dev)]) == str(dev)
        assert reader.read() == old
    assert calls == (["file"] if cut == "file" else ["file", "directory"])
    updated = {**node, "lora_device": str(dev)}
    assert _node_file(record) == (node if cut == "file" else updated)
    assert stat.S_IMODE(record.stat().st_mode) == mode
    assert radio.ensure(conf, link, [str(dev)]) == str(dev)
    assert link.resolve() == dev
    assert _node_file(record) == updated


def test_radios_are_listed_by_their_stable_name(tmp_path: Path) -> None:
    by_id = tmp_path / "by-id"
    assert su.radio_devices(by_id) == []
    by_id.mkdir()
    for n in ("usb-B_radio-if00", "usb-A_radio-if00"):
        (by_id / n).touch()
    assert su.radio_devices(by_id) == [
        str(by_id / "usb-A_radio-if00"),
        str(by_id / "usb-B_radio-if00"),
    ]


def _radio_host(tmp_path: Path, own: str = "") -> Path:
    """Return a configured host's folder, with its own radio if one is named."""
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    node["lora_device"] = own
    su.write_conf(conf, dep, node, sec)
    return conf


def test_setting_up_a_radio_runs_the_radio_tool_on_that_device_only(
    tmp_path: Path,
) -> None:
    own, theirs = "/dev/serial/by-id/own", "/dev/serial/by-id/theirs"
    conf, ran = _radio_host(tmp_path, own), []

    def run(code: int, said: str = "") -> Callable[[list[str]], Any]:
        def call(cmd: list[str]) -> Any:  # noqa: ANN401
            ran.append(cmd)
            return su.subprocess.CompletedProcess(cmd, code, said, "")

        return call

    def slow(cmd: list[str]) -> Any:  # noqa: ANN401
        raise su.subprocess.TimeoutExpired(cmd, 1)

    plugged = [own, theirs]
    assert "unplugged" in su.set_up_radio(conf, tmp_path, "/dev/gone", plugged, run(0))
    assert "own radio" in su.set_up_radio(conf, tmp_path, own, plugged, run(0))
    assert ran == []
    said = "radio !22509c08\nset up and checked: private output\n"
    assert su.set_up_radio(conf, tmp_path, theirs, plugged, run(0, said)) == ""
    assert ran[0][1].endswith("ftx_radio.py")
    assert ran[0][2:5] == ["configure", "--dev", theirs]
    assert "not take" in su.set_up_radio(conf, tmp_path, theirs, plugged, run(1))
    assert "in time" in su.set_up_radio(conf, tmp_path, theirs, plugged, slow)
    record = (tmp_path / ftx_again.RECORD).read_text()
    assert "!22509c08" in record and "private output" not in record


def test_the_wizard_shows_the_channel_code_and_leads_to_the_radios(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = _radio_host(tmp_path)
    wiz = _wizard(tmp_path, conf, [].append)
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    body = wiz.home("tok").decode()
    assert "No radio channel yet" in body
    assert 'href="radios"' in body and 'href="add-mule"' in body

    (conf / su.CHANNEL_URL_FILE).write_text("https://meshtastic.org/e/#CgUSAQE\n")
    monkeypatch.setattr(su, "qr_svg", lambda text: f"<svg data-text='{text}'></svg>")
    body = wiz.home("tok").decode()
    assert "<svg style=width:100%;height:auto data-text='https://meshtastic" in body


def _signed_in(port: int) -> tuple[str, str]:
    """Sign in; return the cookie and the form token."""
    _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    return cookie, home.split("name=csrf value=")[1].split(">")[0].strip('"')


def test_radios_are_set_up_one_after_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Plug in, set up, unplug, plug in the next: the page follows each step."""
    usb = tmp_path / "usb"
    usb.mkdir()
    own, first, second = (str(usb / f"usb-Make_Radio_{n}-if00") for n in "012")
    conf, asked = _radio_host(tmp_path, own), []
    wiz = _wizard(tmp_path, conf, asked.append)
    wiz.staging = tmp_path / "state/staging"
    wiz.radios = functools.partial(su.radio_devices, usb)
    monkeypatch.setattr(su, "radio_devices", wiz.radios)
    Path(own).touch()
    port = _serve(wiz)
    assert _req(port, "GET", "/setup/radios?part")[0] == 403
    cookie, csrf = _signed_in(port)

    def seen() -> str:
        return _req(port, "GET", "/setup/radios?part", cookie=cookie)[2]

    def press(form: dict[str, str]) -> tuple[int, Any, str]:
        return _req(port, "POST", "/setup/radios", {"csrf": csrf} | form, cookie)

    whole = _req(port, "GET", "/setup/radios", cookie=cookie)
    assert "connect-src 'self'" in whole[1]["Content-Security-Policy"]
    assert "Back to setup" in whole[2] and "Plug in a radio" in seen()

    Path(first).touch()
    Path(second).touch()
    page = seen()
    assert "2 radios found" in page and first in page and own not in page
    # Nothing is ticked for the person, and nothing is set up without a tick.
    assert "checked" not in page
    assert "Tick a radio" in press({})[2] and "Tick a radio" in press({"dev0": own})[2]
    assert asked == []
    status, headers, _ = press({"dev0": first, "dev1": second})
    assert status == 303 and headers["Location"] == "/setup/radios"
    assert asked == [{"radios": [first, second]}]

    staging = wiz.staging
    staging.mkdir(parents=True, exist_ok=True)
    views = []

    def run(cmd: list[str], **_kw: object) -> Any:  # noqa: ANN401
        views.append(seen())
        good = cmd[cmd.index("--dev") + 1] == first
        said = "radio !22509c08\nset up and checked\n" if good else ""
        return su.subprocess.CompletedProcess(cmd, 0 if good else 1, said, "")

    monkeypatch.setattr(su.subprocess, "run", run)
    (staging / "request.json").write_text(json.dumps(asked[0]))
    su.main(["apply", "--state", str(staging.parent), "--conf", str(conf)])
    assert "Setting up" in views[0] and "1 more after this one" in views[0]
    page = seen()
    assert "Ready. Unplug it." in page and "Set up today: 1" in page
    assert "ending <b>9c08</b>" in page
    assert "Not set up.</b> It did not take the settings. Use a data cable" in page

    # The next radio of a make whose radios all have one name is a new radio.
    Path(second).unlink()
    os.utime(first, ns=(1, 1))
    page = seen()
    assert "Radio found" in page and "Unplug it" not in page
    assert "Set up today: 1" in page


def test_other_firmware_stops_the_first_try_and_not_the_second(tmp_path: Path) -> None:
    """B-60: nothing changes on that radio until the administrator asks again."""
    usb = tmp_path / "usb"
    usb.mkdir()
    dev, ran = str(usb / "usb-Make_Radio_1-if00"), []
    Path(dev).touch()
    conf = _radio_host(tmp_path, str(usb / "own"))

    def run(cmd: list[str]) -> Any:  # noqa: ANN401
        ran.append(cmd)
        held = "--pinned-only" in cmd
        said = "firmware 2.8.1\n" if held else "radio !22509c08\n"
        code = ftx_radio.OTHER_FIRMWARE if held else 0
        return su.subprocess.CompletedProcess(cmd, code, said, "")

    why = su.set_up_radio(conf, tmp_path, dev, [dev], run)
    assert "2.8.1" in why and ftx_radio.FIRMWARE in why and "Nothing was" in why
    assert "cannot read TAK messages" in why
    assert su.set_up_radio(conf, tmp_path, dev, [dev], run) == ""
    assert ["--pinned-only" in cmd for cmd in ran] == [True, False]
    # Another radio in the same socket is asked about afresh.
    ftx_again.finish(tmp_path, dev, "why", "firmware 2.7.9\n")
    assert ftx_again.told_firmware(tmp_path, dev)
    os.utime(dev, ns=(1, 1))
    assert not ftx_again.told_firmware(tmp_path, dev)
    assert "cannot read" not in ftx_again.other_firmware("firmware 2.7.9\n", "2.7.26")
    assert "is unknown" in ftx_again.other_firmware("", "2.7.26")


def test_an_error_reads_as_a_sentence() -> None:
    assert ">The two do not match.</p>" in su.problem("the two do not match")
    assert "role=alert" in su.problem("x") and su.problem("") == ""
    assert "Again?</p>" in su.problem("again?")


def test_a_radio_is_not_offered_when_the_mules_own_is_unknown(tmp_path: Path) -> None:
    wiz = _wizard(tmp_path, tmp_path / "none", [].append)
    wiz.radios = lambda: ["/dev/serial/by-id/x"]
    assert "Not possible yet" in wiz.radios_part("t")
    with pytest.raises(su.SetupError):
        wiz.start_radios({"dev0": "/dev/serial/by-id/x"})


def test_another_mule_is_set_up_from_the_same_phone(tmp_path: Path) -> None:
    """The steps, the way back, and the approval are on one page."""
    wiz = _wizard(tmp_path, _radio_host(tmp_path), [].append)
    port = _serve(wiz)
    cookie, csrf = _signed_in(port)
    page = _req(port, "GET", "/setup/add-mule", cookie=cookie)[2]
    assert (
        "FERAL MULE - Set Up" in page
        and "EX-WIFI" in page
        and "Waiting for the new" in page
    )
    before = _req(port, "GET", "/setup/add-mule?part", cookie=cookie)[2]
    _token, code = wiz.registry.request("10.77.255.40")
    after = _req(port, "GET", "/setup/add-mule?part", cookie=cookie)[2]
    assert "asking to join" in after and code not in after and before != after
    form = {"csrf": csrf, "code": "000000" if code != "000000" else "111111"}
    assert "note bad" in _req(port, "POST", "/setup/add-mule", form, cookie)[2]
    form["code"] = code
    page = _req(port, "POST", "/setup/add-mule", form, cookie)[2]
    assert "Approved: mule-2" in page and "Waiting for the new" in page


def test_radio_alias_and_unreadable_assignment_are_protected(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    tty = tmp_path / "tty"
    tty.touch()
    alias = tmp_path / "by-id"
    alias.symlink_to(tty)
    node["lora_device"] = str(tty)
    su.write_conf(conf, dep, node, sec)
    wiz = _wizard(tmp_path, conf, lambda _: pytest.fail("unexpected request"))
    wiz.radios = lambda: [str(alias)]
    for _ in range(2):
        assert str(alias) not in wiz.radios_part("token")
        with pytest.raises(su.SetupError):
            wiz.start_radios({"dev0": str(alias)})
        (conf / "node.yml").write_text("[")


def test_the_qr_code_is_drawn_when_the_library_is_there() -> None:
    qrcode = pytest.importorskip("qrcode")
    assert qrcode is not None
    svg = su.qr_svg("https://meshtastic.org/e/#CgUSAQE")
    assert svg is not None and svg.startswith("<svg")
    # On a dark page a camera sees only the code's own background.
    assert svg is not None and re.search(r'<rect[^>]*fill="white"', svg)


# --- blocked accounts on the Marti API, 8443 (backlog B-9) ----------------------


def test_the_blocklist_matches_whole_names_only_and_reads_back(tmp_path: Path) -> None:
    import re

    text = su.blocked_map(["b9.dot", "alpha", "alpha"])
    keys = [ln.split('"')[1][1:] for ln in text.splitlines() if ln.startswith('"')]
    assert len(keys) == 2

    def refused(dn: str) -> bool:
        return any(re.search(k, dn) for k in keys)

    assert refused("CN=alpha") and refused("CN=b9.dot") and refused("O=x,CN=alpha")
    assert not refused("CN=b9xdot") and not refused("CN=alphabet")
    assert not refused("CN=xalpha")
    (tmp_path / su.BLOCKED_MAP).write_text(text)
    assert su.blocked_names(tmp_path) == {"alpha", "b9.dot"}
    assert su.blocked_names(tmp_path / "none") == set()
    with pytest.raises(su.SetupError):
        su.blocked_map(['x" 0; default 1; "'])


def test_the_root_step_writes_the_map_and_reloads_only_on_change(
    tmp_path: Path,
) -> None:
    reloads: list[int] = []
    assert su.write_blocked(tmp_path, ["alpha"], lambda: reloads.append(1))
    assert not su.write_blocked(tmp_path, ["alpha"], lambda: reloads.append(1))
    assert su.write_blocked(tmp_path, [], lambda: reloads.append(1))
    assert reloads == [1, 1]
    assert su.blocked_names(tmp_path) == set()
    assert (tmp_path / su.BLOCKED_MAP).stat().st_mode & 0o777 == 0o644


def test_the_wizard_keeps_nginx_in_step_with_blocked_accounts(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []

    def ask(req: dict) -> None:
        asked.append(req)
        su.request_apply(tmp_path / "st")(req)

    wiz = _wizard(tmp_path, conf, ask)
    wiz.sync_blocked([("alpha", True)])
    assert asked == []  # nothing blocked, nothing to write
    wiz.sync_blocked([("alpha", False), ("bravo", True)])
    assert asked[-1] == {"blocklist": ["alpha"]}
    # A newer list replaces a blocklist still waiting.
    wiz.sync_blocked([("alpha", False), ("bravo", False)])
    assert asked[-1] == {"blocklist": ["alpha", "bravo"]}
    n = len(asked)
    wiz.sync_blocked([("alpha", False), ("bravo", False)])
    assert len(asked) == n  # the same list is already waiting
    # Any other waiting request is left alone.
    (tmp_path / "st" / "request.json").unlink()
    su.request_apply(tmp_path / "st")({"add": []})
    wiz.sync_blocked([("alpha", True), ("bravo", True)])
    assert len(asked) == n
    # Once applied, a matching list asks nothing.
    (tmp_path / "st" / "request.json").unlink()
    su.write_blocked(conf, ["alpha", "bravo"], lambda: None)
    wiz.sync_blocked([("alpha", False), ("bravo", False)])
    assert len(asked) == n


def test_failed_reload_retries_same_map(tmp_path: Path) -> None:
    def refused() -> None:
        raise OSError("reload failed")

    names = ["alpha"]
    with pytest.raises(OSError):
        su.write_blocked(tmp_path, names, refused)
    calls = []
    assert su.write_blocked(tmp_path, names, lambda: calls.append(True))
    assert calls
    assert not su.write_blocked(tmp_path, names, refused)


def test_failed_disconnect_is_not_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(cmd: list[str], check: bool) -> object:
        if check:
            raise su.subprocess.CalledProcessError(1, cmd)
        return su.subprocess.CompletedProcess(cmd, 1)

    su.request_apply(tmp_path / "staging")({"disconnect": True})
    monkeypatch.setattr(su.subprocess, "run", refused)
    with pytest.raises(su.subprocess.CalledProcessError):
        su.main(["apply", "--state", str(tmp_path)])


def test_disconnect_preserves_pending_blocklist(tmp_path: Path) -> None:
    ask = su.request_apply(tmp_path / "st")
    wiz = _wizard(tmp_path, tmp_path / "conf", ask)
    pending = {"blocklist": ["alpha"]}
    ask(pending)
    with pytest.raises(su.SetupError):
        wiz.disconnect()
    assert json.loads((tmp_path / "st/request.json").read_text()) == pending


# --- radios refused at the gateway (backlog B-18) -------------------------------


def test_refused_radios_round_trip_and_bad_ids_are_refused(tmp_path: Path) -> None:
    assert su.refused_radios(tmp_path) == set()
    su.write_refused(tmp_path, ["!0000beef", "!22509c08", "!0000beef"])
    assert su.refused_radios(tmp_path) == {"!0000beef", "!22509c08"}
    with pytest.raises(su.SetupError):
        su.write_refused(tmp_path, ["!22509c08\n!evil"])
    assert su.refused_radios(tmp_path) == {"!0000beef", "!22509c08"}


def test_the_heard_list_is_read_defensively(tmp_path: Path) -> None:
    path = tmp_path / "heard.json"
    assert su.heard_radios(path) == []
    path.write_text("{}")
    assert su.heard_radios(path) == []
    path.write_text(
        json.dumps([{"node": "!22509c08", "callsign": "A"}, {"node": "x"}, 3])
    )
    assert su.heard_radios(path) == [{"node": "!22509c08", "callsign": "A"}]


def test_the_wizard_lists_heard_radios_and_refuses_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    wiz.radios = list
    wiz.heard = lambda: [{"node": "!22509c08", "callsign": "ALPHA <b>"}]
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    body = wiz.home("tok").decode()
    assert "ALPHA &lt;b&gt;" in body and "<code>!22509c08</code>" in body
    assert "Refuse</button>" in body
    wiz.refuse({"node": "!22509c08", "refused": "1"})
    assert asked[-1] == {"refuse_radios": ["!22509c08"]}
    su.write_refused(conf, ["!22509c08", "!0000beef"])
    body = wiz.home("tok").decode()
    assert "(not heard lately)" in body and "Allow</button>" in body
    wiz.refuse({"node": "!22509c08", "refused": "0"})
    assert asked[-1] == {"refuse_radios": ["!0000beef"]}
    with pytest.raises(su.SetupError):
        wiz.refuse({"node": "bad", "refused": "1"})


def test_the_host_serves_its_standby_copy_only_with_the_token(tmp_path: Path) -> None:
    """GET /setup/replica/<file> needs the deployment's replica token (B-26)."""
    hconf = tmp_path / "hconf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(hconf, dep, node, sec)
    (hconf / su.JOIN_SECRETS).write_text("REPLICA_TOKEN=example-token\n")
    wiz = _wizard(tmp_path / "h", hconf, lambda _r: None)
    wiz.replica_dir = tmp_path / "replica"
    wiz.replica_dir.mkdir()
    (wiz.replica_dir / "snapshot.json").write_text('{"sha256": "x"}')
    port = _serve(wiz)

    def get(path: str, token: str | None) -> tuple[int, bytes]:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        headers = {su.REPLICA_HEADER: token} if token is not None else {}
        c.request("GET", path, headers=headers)
        r = c.getresponse()
        return r.status, r.read()

    assert get("/setup/replica/snapshot.json", "example-token") == (
        200,
        b'{"sha256": "x"}',
    )
    assert get("/setup/replica/snapshot.json", "wrong")[0] == 403
    assert get("/setup/replica/snapshot.json", None)[0] == 403
    assert get("/setup/replica/secrets.env", "example-token")[0] == 403


# --- HaLow links found on the node (backlog B-13) ----------------------------


def _sysfs(tmp: Path, modules: dict[str, str]) -> Path:
    """Fake /sys/class/net: each interface's driver module link."""
    net = tmp / "net"
    for dev, module in modules.items():
        drv = tmp / "drivers" / dev
        (tmp / "module" / module).mkdir(parents=True, exist_ok=True)
        drv.mkdir(parents=True)
        (drv / "module").symlink_to(tmp / "module" / module)
        (net / dev / "device").mkdir(parents=True)
        (net / dev / "device" / "driver").symlink_to(drv)
    return net


def test_a_halow_hat_is_found_by_its_driver_module(tmp_path: Path) -> None:
    net = _sysfs(tmp_path, {"eth0": "bcmgenet", "wlan0": "brcmfmac", "wlan1": "morse"})
    (net / "lo").mkdir()  # no device link at all
    assert su.detect_mesh_links(net) == [{"interface": "wlan1", "bearer": "halow"}]
    assert su.detect_mesh_links(tmp_path / "absent") is None
    assert su.detect_mesh_links(_sysfs(tmp_path / "other", {"eth0": "bcmgenet"})) == []


def test_replacement_wifi_driver_is_not_a_mesh_candidate(tmp_path: Path) -> None:
    interface = "test1"
    approved = _sysfs(tmp_path / "approved", {interface: "mt76x2u"})
    replacement = _sysfs(tmp_path / "replacement", {interface: "rtw88_8812au"})
    assert su.detect_mesh_links(approved) == [
        {"interface": interface, "bearer": "wifi"}
    ]
    assert su.detect_mesh_links(replacement) == []


def test_halow_is_left_off_rather_than_failing_setup(tmp_path: Path) -> None:
    render = su._load("ftx_render", su.HERE / "ftx_render.py")
    links = [{"interface": "wlan1", "bearer": "halow"}]
    deployment, node, _ = su.host_config("Example", "EXAMPLE", "x" * 12)
    kept, note = su.with_mesh_links(deployment, node, links, render)
    # The repository's region profile does not mark HaLow permitted yet.
    assert "mesh_links" not in kept
    assert "HaLow left off" in note
    assert su.with_mesh_links(deployment, node, [], render) == (node, "")
    kept, note = su.with_mesh_links(deployment, node, None, render)
    assert kept == node and note


def test_the_host_page_takes_both_halow_numbers_or_neither() -> None:
    d, _, env = su.host_config("Example", "EXAMPLE", "x" * 12, halow=("27", "68"))
    assert d["halow"] == {"channel": 27, "op_class": 68}
    assert len(env["MESH_SAE"]) == su.MESH_SAE_LENGTH
    assert "halow" not in su.host_config("Example", "EXAMPLE", "x" * 12)[0]
    with pytest.raises(su.SetupError, match="both"):
        su.host_config("Example", "EXAMPLE", "x" * 12, halow=("27", ""))


@pytest.mark.parametrize(
    "name", ["administrator", "Administrator", "gw_test", "GW_test"]
)
def test_admin_issuance_reserves_existing_service_names(name: str) -> None:
    with pytest.raises(su.SetupError, match="reserved"):
        su.parse_usernames("ordinary\n" + name)


def test_mesh_candidates_preserve_approved_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    net = _sysfs(tmp_path, {"wlan1": "morse", "wlan2": "mt76x2u", "wlan0": "brcmfmac"})
    links = su.detect_mesh_links(net)
    assert links == [
        {"interface": "wlan1", "bearer": "halow"},
        {"interface": "wlan2", "bearer": "wifi"},
    ]
    render = su._load("ftx_render", su.HERE / "ftx_render.py")
    dep, node, _ = su.host_config("Example", "EXAMPLE", "x" * 12, halow=("1", "1"))
    region = render.load_region(dep["region"])
    monkeypatch.setattr(render, "load_region", lambda *_: region)
    region["halow"]["permitted"] = True
    region["wifi"]["mesh_channel"] = "TBD"  # owner-decisions.yml sets it
    kept, note = su.with_mesh_links(dep, node, links, render)
    assert kept["mesh_links"] == links[:1] and "Wi-Fi" in note
    region["wifi"]["mesh_channel"] = 36
    kept, note = su.with_mesh_links(dep, node, links, render)
    assert kept["mesh_links"] == links and not note
    region["halow"]["permitted"] = False
    kept, note = su.with_mesh_links(dep, node, links, render)
    assert kept["mesh_links"] == links[1:] and "HaLow" in note


def test_mesh_does_not_claim_ambiguous_or_reserved_radios() -> None:
    render = su._load("ftx_render", su.HERE / "ftx_render.py")
    dep, node, _ = su.host_config("Example", "EXAMPLE", "x" * 12)
    links = [{"interface": dev, "bearer": "wifi"} for dev in ("wlan2", "wlan3")]
    kept, note = su.with_mesh_links(dep, node, links, render)
    assert kept == node and "multiple candidates" in note
    for key in ("ap_interface", "uplink_interface"):
        kept, note = su.with_mesh_links(
            dep, node, [{"interface": node[key], "bearer": "wifi"}], render
        )
        assert kept == node and "already assigned" in note


def test_future_join_cannot_be_approved(tmp_path: Path) -> None:
    clock = Clock()
    reg = su.NodeRegistry(tmp_path / "nodes.json", clock)
    _, code = reg.request()
    clock.t -= 1
    with pytest.raises(su.SetupError):
        reg.approve(code)


@pytest.mark.parametrize("offset", [-1, su.JOIN_REQUEST_S])
def test_discard_invalid_join_across_restart(tmp_path: Path, offset: int) -> None:
    clock = Clock()
    path = tmp_path / "nodes.json"
    reg = su.NodeRegistry(path, clock)
    _, code = reg.request()
    clock.t += offset
    assert reg.pending() == []
    clock.t -= offset
    with pytest.raises(su.SetupError):
        su.NodeRegistry(path, clock).approve(code)


def test_expired_join_returns_to_setup_without_configuring(tmp_path: Path) -> None:
    clock = Clock()
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    (conf / su.JOIN_SECRETS).write_text("")
    host = _wizard(tmp_path, conf, [].append)
    host.registry.clock = clock
    port = _serve(host)

    def call(
        path: str, method: str = "GET", *, token: str | None = None
    ) -> tuple[int, object]:
        if method == "POST":
            return 200, host.node_request("example.invalid")
        return su.host_call(path, base=f"http://127.0.0.1:{port}", token=token)

    actions: list[dict] = []
    client = _wizard(tmp_path / "client", tmp_path / "client", actions.append, call)
    assert b"Waiting for approval" in client.setup_client_start()
    old = client.joining["token"]
    clock.t += su.JOIN_REQUEST_S
    page = client.setup_home()
    assert b"Join by cable" in page
    assert client.joining is None
    assert actions == [{"uplink": True}]
    assert b"Waiting for approval" in client.setup_client_start()
    assert client.joining["token"] != old


def test_only_the_standby_receives_backup_access(tmp_path: Path) -> None:
    """Check the join response and the actual backup handler together."""
    conf = tmp_path / "host"
    dep, node, secrets = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, secrets)
    common = {key: secrets[key] for key in ("WIFI_PSK", "MESHTASTIC_PSK", "MESH_SAE")}
    common["HOST_CA_PEM_B64"] = "example-ca"
    grants = {**common, "REPLICA_TOKEN": "example-only-replica"}
    (conf / su.JOIN_SECRETS).write_text(
        "".join(f"{k}={v}\n" for k, v in grants.items())
    )
    host = _wizard(tmp_path, conf, [].append)
    host.replica_dir = tmp_path / "copy"
    host.replica_dir.mkdir()
    archive = host.replica_dir / "snapshot.tar"
    archive.write_bytes(b"synthetic backup")
    port = _serve(host)

    def get(path: str, headers: dict[str, str]) -> tuple[int, bytes]:
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.request("GET", path, headers=headers)
            response = client.getresponse()
            return response.status, response.read()
        finally:
            client.close()

    for standby in (True, False):
        request = host.node_request("example.invalid")
        path = "/setup/node/status"
        auth = {"Authorization": f"Bearer {request['token']}"}
        assert get(path, auth)[0] == 202
        index = host.registry.approve(request["code"])
        assert (index == render.STANDBY_INDEX) == standby
        status, body = get(path, auth)
        assert status == 200
        issued = json.loads(body)["secrets"]
        assert issued == (grants if standby else common)
        headers = {su.REPLICA_HEADER: issued["REPLICA_TOKEN"]} if standby else {}
        status, data = get("/setup/replica/snapshot.tar", headers)
        assert status == (200 if standby else 403)
        assert (data == archive.read_bytes()) == standby


def test_unrecognized_secrets_do_not_enter_a_join(tmp_path: Path) -> None:
    registry = su.NodeRegistry(tmp_path / "nodes.json", Clock())
    dep, _, secrets = su.host_config("Ex", "W", "a-long-admin-pw")
    token, code = registry.request()
    registry.approve(code)
    secrets["UNKNOWN_HOST_KEY"] = "example"
    bundle = registry.bundle(token, dep, secrets)
    assert bundle is not None
    assert "UNKNOWN_HOST_KEY" not in bundle["secrets"]


def test_node_poll_keeps_the_grant_out_of_request_logs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    (conf / su.JOIN_SECRETS).write_text("")
    host = _wizard(tmp_path, conf, [].append)
    port = _serve(host)
    token, code = host.registry.request("example.invalid")
    host.registry.approve(code)
    status, _, body = _req(port, "GET", f"/setup/node/{token}")
    assert status == 410 and "secrets" not in body
    status, grant = su.host_call(
        "/setup/node/status", base=f"http://127.0.0.1:{port}", token=token
    )
    assert status == 200 and grant["deployment"]["name"] == "Ex"
    logs = capsys.readouterr().err
    assert token not in logs
    assert "HTTP 410" in logs and "HTTP 200" in logs


def test_poll_requires_one_authorization_header(tmp_path: Path) -> None:
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    (conf / su.JOIN_SECRETS).write_text("")
    host = _wizard(tmp_path, conf, [].append)
    port = _serve(host)
    token, code = host.registry.request("example.invalid")
    host.registry.approve(code)
    grant = f"Bearer {token}"
    for headers in ([], [token], [grant, grant], [grant + ", invalid"]):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.putrequest("GET", "/setup/node/status")
            for value in headers:
                client.putheader("Authorization", value)
            client.endheaders()
            response = client.getresponse()
            assert response.status == 403
            assert b"secrets" not in response.read()
        finally:
            client.close()


@pytest.mark.parametrize("operation", ["join", "replica"])
def test_rejects_redirected_join_and_plaintext_backup(
    operation: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redirect target gets neither a credential nor a say in setup."""
    import http.server
    import ssl
    import urllib.error

    forwarded: list[str | None] = []
    requests = []

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            if self.path != "/elsewhere":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            forwarded.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirect) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{srv.server_port}"
            if operation == "join":
                with pytest.raises(urllib.error.HTTPError):
                    su.host_call(
                        "/setup/node/status", base=base, token="example-" + operation
                    )
            else:
                monkeypatch.syspath_prepend(str(FTX))
                replica = _load("redirect_replica", FTX / "ftx_replica.py")
                monkeypatch.setattr(replica, "host_context", ssl.create_default_context)
                with pytest.raises(ValueError, match="HTTPS"):
                    replica.pull(base + "/setup/replica/", "example-only", tmp_path)
                assert not requests
            assert not forwarded
        finally:
            srv.shutdown()


def test_proxy_check_detects_stripped_authorization(tmp_path: Path) -> None:
    lab = _load("poll_lab", ROOT / "test/ftx-2027-iec/replica_smoke.py")
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    port = _serve(_wizard(tmp_path, conf, [].append))

    class WithoutHeader(http.client.HTTPConnection):
        def putheader(self, header: str, *values: str) -> None:
            if header.lower() != "authorization":
                super().putheader(header, *values)

    for kind in (http.client.HTTPConnection, WithoutHeader):
        client = kind("127.0.0.1", port, timeout=5)
        try:
            if kind is WithoutHeader:
                with pytest.raises(RuntimeError, match="HTTP 403"):
                    lab.check_join_poll(client)
            else:
                lab.check_join_poll(client)
        finally:
            client.close()


def test_host_export_is_admin_only_and_distinct_from_standby_receipt(
    tmp_path: Path,
) -> None:
    from datetime import UTC, datetime

    conf = tmp_path / "conf"
    su.write_conf(conf, *su.host_config("Ex", "EX-WIFI", "a-long-admin-pw"))
    wiz = _wizard(tmp_path / "host", conf, lambda _: None)
    wiz.replica_dir = tmp_path / "backup"
    wiz.replica_dir.mkdir()
    created = datetime(2026, 12, 17, 11, 8, 7, tzinfo=UTC)
    wiz.gate.clock = lambda: created.timestamp() + 1
    data = b"synthetic private archive"
    marker = "a" * 64
    meta = {
        "created": int(created.timestamp()),
        "epoch": 0,
        "size": len(data),
        "sha256": marker,
    }
    (wiz.replica_dir / "snapshot.tar").write_bytes(data)
    (wiz.replica_dir / "snapshot.json").write_text(json.dumps(meta))
    port = _serve(wiz)
    stamp = created.strftime("%Y-%m-%d %H:%M:%S UTC")
    assert stamp not in _req(port, "GET", "/setup/")[2]
    _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    _, headers, body = _req(port, "GET", "/setup/", cookie=cookie)
    assert headers["Cache-Control"] == "no-store"
    assert stamp in body
    assert "No backup MULE is copying this one" in body
    assert marker not in body and data.decode() not in body
    wiz.gate.clock = lambda: created.timestamp() + su.SESSION_S + 2
    assert stamp not in _req(port, "GET", "/setup/", cookie=cookie)[2]


def _host_with_a_standby(
    tmp_path: Path, asked: list[dict], *, radio: bool = True
) -> tuple[su.Wizard, Path]:
    """Return a host that has written a copy, and the file its standby shows up in."""
    import ftx_handover as ho

    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    if radio:
        node["lora_device"] = "/dev/serial/by-id/usb-example"
    su.write_conf(conf, dep, node, sec)
    (conf / su.JOIN_SECRETS).write_text("REPLICA_TOKEN=example-token\n")
    wiz = _wizard(tmp_path / "host", conf, asked.append)
    wiz.replica_dir = tmp_path / "copy"
    wiz.replica_dir.mkdir()
    (wiz.replica_dir / "snapshot.json").write_text(json.dumps({"sha256": "b" * 64}))
    wiz.holds = tmp_path / "standby.json"
    wiz.handover_state = tmp_path / "handover.json"
    wiz.changes = ho.Changes(tmp_path / "changing", wiz.handover_state)
    return wiz, wiz.holds


def test_only_a_standby_with_the_token_says_what_it_holds(tmp_path: Path) -> None:
    import ftx_handover as ho

    wiz, holds = _host_with_a_standby(tmp_path, [])
    port = _serve(wiz)
    path = "/setup/replica/snapshot.json"

    def ask(token: str, held: str) -> int:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(
            "GET", path, headers={su.REPLICA_HEADER: token, ho.HOLDS_HEADER: held}
        )
        return c.getresponse().status

    import ftx_replica as rp

    rp_new = rp.SNAPSHOT + ".new"
    assert rp_new == su.COPY_BEING_MADE
    assert ask("wrong", f"{'b' * 64} none 0") == 403 and not holds.exists()
    assert "No backup MULE is copying this one" in wiz.home("x").decode()
    assert ask("example-token", f"{'a' * 64} none 0") == 200
    assert "is fetching the newest copy" in wiz.home("x").decode()
    assert ask("example-token", f"{'b' * 64} none 2") == 200
    assert "but not 2 files" in wiz.home("x").decode()
    assert ask("example-token", f"{'b' * 64} none 0") == 200
    assert "can be switched off" in wiz.home("x").decode()
    # Someone has joined since: the next copy is due, or being made.
    for sign in (wiz.staging.parent / su.COPY_DUE, wiz.replica_dir / rp_new):
        sign.touch()
        assert "can be switched off" not in wiz.home("x").decode()
        sign.unlink()


def test_a_handover_needs_its_own_review(tmp_path: Path) -> None:
    import ftx_handover as ho

    asked: list[dict] = []
    wiz, holds = _host_with_a_standby(tmp_path, asked)
    port = _serve(wiz)
    _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    assert "action=review-handover" not in home
    assert "not asked for this MULE" in home  # the reason, not only no button
    ho.note_standby(f"{'a' * 64} none 0", path=holds)
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    assert "action=review-handover" in home and "action=handover>" not in home

    def review(action: str) -> dict[str, str]:
        body = _req(port, "POST", f"/setup/review-{action}", {"csrf": csrf}, cookie)[2]
        token = body.split("name=review value=")[1].split(">")[0]
        return {"csrf": csrf, "review": token, "decision": "confirm"}

    def act(action: str, form: dict[str, str]) -> str:
        return _req(port, "POST", f"/setup/{action}", form, cookie)[2]

    act("handover", {"csrf": csrf})
    act("handover", review("disconnect"))  # it confirmed something else
    act("disconnect", review("handover"))
    act("handover", {**review("handover"), "decision": "cancel"})
    assert asked == []
    form = review("handover")
    assert "Handover requested" in act("handover", form)
    act("handover", form)
    assert asked == [{"handover": True}]


@pytest.mark.parametrize(
    ("action", "form", "before", "after"),
    [
        ("tak-map", {"tak_map": "on"}, "TAK-style map: off", "TAK-style map: on"),
        ("voice", {"voice": "on"}, "Voice: off", "Voice: on"),
    ],
)
def test_a_switch_shows_its_new_state_on_the_next_page(
    tmp_path: Path, action: str, form: dict[str, str], before: str, after: str
) -> None:
    # BB-192: root writes the switch a moment later, and the page that said "is on"
    # still showed "off" and a button to turn it on.
    conf = tmp_path / "conf"
    conf.mkdir()

    def root_step(req: dict) -> None:
        def write() -> None:
            if "voice" in req:
                su.ftx_voice.write(conf, req["voice"])
            else:
                su.write_tak_map(conf, req["tak_map"])

        threading.Timer(0.3, write).start()

    port = _serve(_wizard(tmp_path, conf, root_step))
    login = {"password": "right"}
    cookie = _req(port, "POST", "/setup/login", login)[1]["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    assert before in home
    body = _req(port, "POST", f"/setup/{action}", {**form, "csrf": csrf}, cookie)[2]
    assert after in body and before not in body


def test_a_switch_root_never_writes_does_not_hold_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(su, "SWITCH_WAIT_S", 0.2)
    conf = tmp_path / "conf"
    conf.mkdir()
    wiz = _wizard(tmp_path, conf, lambda _req: None)
    began = time.monotonic()
    for name in ("video", "voice", "recordings", "tak_map"):
        wiz.wait_switch(name, {name: "on"})
    wiz.wait_switch("video", {"video": "stop"})  # not a switch: no wait
    assert time.monotonic() - began < 2


def test_starting_again_needs_a_review_and_the_password_on_paper(
    tmp_path: Path,
) -> None:
    asked: list[dict] = []
    wiz, _holds = _host_with_a_standby(tmp_path, asked)
    port = _serve(wiz)
    login = {"password": "right"}
    cookie = _req(port, "POST", "/setup/login", login)[1]["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    assert "action=review-reset" in home and "action=reset>" not in home

    def post(action: str, **form: str) -> str:
        form["csrf"] = csrf
        return _req(port, "POST", f"/setup/{action}", form, cookie)[2]

    def parts(body: str) -> tuple[str, str]:
        code = body.split("<p><code>")[1].split("<")[0]
        return body.split("name=review value=")[1].split(">")[0], code

    new = "another-admin-pw"
    good = {"noted": "yes", "password": new, "password2": new, "decision": "confirm"}
    token, wifi = parts(post("review-reset"))
    assert len(wifi) == su.WIFI_PSK_LENGTH
    post("reset", **good)  # no review
    disconnect = post("review-disconnect").split("name=review value=")[1].split(">")[0]
    post("reset", **good, review=disconnect)
    for wrong, why in (
        ({"noted": ""}, "Write the Wi-Fi password down"),
        ({"password2": "x"}, "do not match"),
        ({"password": "short", "password2": "short"}, "at least"),
        (dict.fromkeys(("password", "password2"), wiz.admin_password()), "lost mule"),
    ):
        token = parts(post("review-reset"))[0]
        body = post("reset", **{**good, **wrong}, review=token)
        assert why in body
        assert parts(body)[1] == wifi  # what is on paper stays right
    token = parts(post("review-reset"))[0]
    post("reset", **{**good, "decision": "cancel"}, review=token)
    assert asked == []
    token = parts(post("review-reset"))[0]
    assert "Starting again" in post("reset", **good, review=token)
    post("reset", **good, review=token)
    assert asked == [{"reset": {"password": new, "wifi": wifi}}]


def test_the_root_step_says_why_it_did_not_start_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ftx_reset

    answers = iter(["nothing changed, no space", None])
    got: list[object] = []

    def begin(conf: Path, asked: dict) -> str | None:
        got.append((conf, asked))
        return next(answers)

    monkeypatch.setattr(ftx_reset, "begin_from_page", begin)
    staging, args = tmp_path / "staging", ["apply", "--conf", str(tmp_path / "c")]
    for status, failed in ((1, 1), (0, 0)):
        su.request_apply(staging)({"reset": {"password": "p", "wifi": "w"}})
        assert su.main([*args, "--state", str(tmp_path)]) == status
        assert len(su.failed_steps(staging)) == failed
        assert not su.request_waiting(staging)
    assert got == [(tmp_path / "c", {"password": "p", "wifi": "w"})] * 2


def test_a_host_without_a_radio_offers_no_handover(tmp_path: Path) -> None:
    import ftx_handover as ho

    wiz, holds = _host_with_a_standby(tmp_path, [], radio=False)
    ho.note_standby(f"{'b' * 64} none 0", path=holds)
    body = wiz.home("x").decode()
    assert "no working Meshtastic radio" in body
    assert "action=review-handover" not in body


def test_nothing_changes_while_the_host_is_handed_over(tmp_path: Path) -> None:
    """A block, a node or an account made meanwhile would be gone afterwards."""
    asked: list[dict] = []
    wiz, _holds = _host_with_a_standby(tmp_path, asked)
    port = _serve(wiz)
    login = {"password": "right"}
    cookie = _req(port, "POST", "/setup/login", login)[1]["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    record = {"phase": "copying", "why": "", "monotonic": time.monotonic()}
    wiz.handover_state.write_text(json.dumps(record))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    for path in (
        *("users", "block", "approve", "remove-node", "refuse", "pins-for", "radio"),
        "internet",
        *("ap-password", "start-points", "clock", "signup", "phone-file", "plan"),
        *("start", "disconnect", "review-handover", "handover", "node/request"),
        *("review-reset", "reset"),
    ):
        status, _h, body = _req(port, "POST", f"/setup/{path}", {"csrf": csrf}, cookie)
        assert (status, "Another MULE is taking over" in body) == (503, True), path
    status, _h, body = _req(port, "POST", su.JOIN_PREFIX, {"name": "late"})
    assert (status, "Another MULE is taking over" in body) == (503, True)
    assert asked == []
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    # Signing in still works, to see how it stands.
    assert _req(port, "POST", "/setup/login", login)[0] == 303
    assert "Handing over" in wiz.home("x").decode()
    record.update(phase="failed", why="The standby did <not> take over")
    wiz.handover_state.write_text(json.dumps(record))
    body = _req(port, "GET", "/setup/", cookie=cookie)[2]
    assert "Not handed over" in body and "did &lt;not&gt; take over" in body
    form = {"csrf": csrf}
    assert _req(port, "POST", "/setup/review-disconnect", form, cookie)[0] == 200


def test_the_root_step_starts_the_handover_and_does_not_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []

    def run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(su.subprocess, "run", run)
    old = tmp_path / "handover.json"
    old.write_text("{}")  # how the last one ended
    monkeypatch.setattr(su.ftx_handover, "STATE_FILE", old)
    su.request_apply(tmp_path / "staging")({"handover": True})
    args = ["apply", "--conf", str(tmp_path / "c"), "--state", str(tmp_path)]
    assert su.main(args) == 0
    want = ["/usr/bin/systemctl", "start", "--no-block", "ftx-handover.service"]
    assert ran == [want] and not old.exists()
    assert not su.request_waiting(tmp_path / "staging")


def test_export_view_refuses_unusable_local_evidence(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    su.write_conf(conf, *su.host_config("Ex", "EX-WIFI", "a-long-admin-pw"))
    wiz = _wizard(tmp_path / "host", conf, lambda _: None)
    wiz.replica_dir = tmp_path / "backup"
    wiz.replica_dir.mkdir()
    manifest = wiz.replica_dir / "snapshot.json"
    archive = wiz.replica_dir / "snapshot.tar"
    now = 1800000000
    wiz.gate.clock = lambda: now
    record = {"created": now, "epoch": 0, "size": 1, "sha256": "b" * 64}

    def unavailable() -> None:
        body = wiz.home("example").decode()
        assert "No copy for the backup MULE yet" in body
        assert "Last host export" not in body
        assert "Area of operations" in body

    unavailable()
    manifest.write_text(json.dumps(record))
    unavailable()
    archive.write_bytes(b"x")
    for change in (
        {"epoch": 1},
        {"created": now + 1},
        {"size": 2},
        {"size": True},
        {"sha256": "short"},
    ):
        manifest.write_text(json.dumps({**record, **change}))
        unavailable()
    manifest.write_text("{")
    unavailable()
    manifest.write_text(json.dumps(record))
    (tmp_path / "epoch").write_text("bad")
    unavailable()
    (tmp_path / "epoch").write_text("1")
    unavailable()
    (tmp_path / "epoch").write_text("0")
    wiz.gate.clock = lambda: float("nan")
    unavailable()


@pytest.mark.parametrize("record", ["account", "radio", "epoch"])
def test_power_cut_publish_order(
    record: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import stat

    replica = _load("power_replica", FTX / "ftx_replica.py")
    events = []
    replace = os.replace
    sync = os.fsync

    def flush(fd: int) -> None:
        events.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "data")
        sync(fd)

    def publish(source: Path, dest: Path) -> None:
        assert source.parent == dest.parent == tmp_path
        events.append("publish")
        replace(source, dest)

    monkeypatch.setattr(os, "fsync", flush)
    monkeypatch.setattr(os, "replace", publish)
    if record == "account":
        su.write_blocked(tmp_path, ["example"], lambda: events.append("reload"))
    elif record == "radio":
        su.write_refused(tmp_path, ["!0000beef"])
    else:
        replica.write_epoch(replica.epoch(tmp_path) + 1, tmp_path)
    expected = ["data", "publish", "directory"]
    if record == "account":
        expected.extend(["reload", "directory"])
    assert events == expected


def test_power_cut_write_error_keeps_previous_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    old = ["example"]
    su.write_blocked(tmp_path, old, lambda: None)

    def fail(fd: int) -> None:
        raise OSError("synthetic storage failure")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError, match="synthetic storage failure"):
        su.write_blocked(tmp_path, [], lambda: pytest.fail("premature reload"))
    assert su.blocked_names(tmp_path) == set(old)
    assert (tmp_path / su.RELOAD_PENDING).exists()


@pytest.mark.parametrize("failure", ["file", "directory", None])
def test_approved_bundle_waits_for_registry_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None
) -> None:
    import os
    import stat

    path = tmp_path / "nodes.json"
    clock = Clock()
    registry = su.NodeRegistry(path, clock)
    dep, _, env = su.host_config("Ex", "W", "example-long-admin")
    token, code = registry.request()
    seen = []
    sync = os.fsync

    def check(fd: int) -> None:
        stage = "directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"
        assert registry.bundle(token, dep, env) is None
        seen.append(stage)
        if stage == failure:
            raise OSError("synthetic storage failure")
        sync(fd)

    monkeypatch.setattr(os, "fsync", check)
    if failure:
        with pytest.raises(OSError, match="synthetic storage failure"):
            registry.approve(code)
        assert registry.bundle(token, dep, env) is None
        if failure == "file":
            assert su.NodeRegistry(path, clock).bundle(token, dep, env) is None
    else:
        assigned = registry.approve(code)
        assert seen == ["file", "directory"]
        assert not path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)
        recovered = su.NodeRegistry(path, clock).bundle(token, dep, env)
        assert recovered == registry.bundle(token, dep, env)
        assert recovered["node"]["index"] == assigned


def test_failed_request_preserves_previous_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    reg = su.NodeRegistry(tmp_path / "nodes.json", Clock())
    token, _ = reg.request()

    def refuse(fd: int) -> None:
        raise OSError("storage")

    monkeypatch.setattr(os, "fsync", refuse)
    with pytest.raises(OSError, match="storage"):
        reg.request()
    assert reg.known(token)


@pytest.mark.parametrize("index", [1, 2])
@pytest.mark.parametrize("stop", ["deployment.yml", "node.yml", "secrets.env"])
def test_recover_setup_after_interrupted_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop: str, index: int
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    su.setup_mode(conf)
    dep, node, env = su.host_config("Example", "EXAMPLE", "example-only-password")
    if index != node["index"]:
        from ftx_render import join_secrets

        node = su.node_for(index, dep["lan"]["prefix"])
        env = join_secrets(index, env)
    args = ["apply", "--conf", str(conf), "--state", str(state)]
    ask = su.request_apply(state / "staging")
    ask({"configure": {"deployment": dep, "node": node, "secrets": env}})
    publish = su.publish_record

    def interrupt(path: Path, text: str, *, public: bool = False) -> None:
        publish(path, text, public=public)
        if path.name == stop:
            raise SystemExit("simulated interruption")

    installs = []

    def install(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert not (conf / su.SETUP_MARKER).exists()
        assert yaml.safe_load((conf / "deployment.yml").read_text()) == dep
        assert _node_file(conf / "node.yml") == node
        assert (
            dict(
                line.split("=", 1)
                for line in (conf / "secrets.env").read_text().splitlines()
            )
            == env
        )
        assert (conf / "secrets.env").stat().st_mode & 0o077 == 0
        installs.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, None, "")

    monkeypatch.setattr(su.subprocess, "run", install)
    with monkeypatch.context() as cut:
        cut.setattr(su, "publish_record", interrupt)
        with pytest.raises(SystemExit, match="simulated interruption"):
            su.main(args)
    assert not installs
    with pytest.raises(su.SetupError):
        su.setup_mode(conf)
    pending = conf / su.CONFIG_PENDING
    assert pending.stat().st_mode & 0o077 == 0
    assert (conf / su.SETUP_MARKER).exists()
    assert not (state / "staging/request.json").exists()
    port = _serve(_wizard(tmp_path, conf, lambda req: pytest.fail("second request")))
    for method in ("GET", "POST"):
        assert _req(port, method, "/setup/host")[0] == 503
    if stop == "node.yml":
        ask({"configure": {"deployment": {}, "node": {}, "secrets": {}}})
    assert su.main(args) == 0
    assert not pending.exists()
    assert not (state / "staging/request.json").exists()
    assert len(installs) == 1 and "--configure" in installs[0]


def test_failed_configuration_is_not_replayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    su.setup_mode(conf)
    dep, node, env = su.host_config("Example", "EXAMPLE", "example-only-password")
    ask = su.request_apply(state / "staging")
    ask({"configure": {"deployment": dep, "node": node, "secrets": env}})

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("synthetic media failure")

    monkeypatch.setattr(su, "write_conf", fail)
    assert su.main(["apply", "--conf", str(conf), "--state", str(state)]) == 1
    kept = json.loads((conf / su.CONFIG_FAILED).read_text())["chosen"]
    assert kept["deployment"] == dep
    assert (conf / su.CONFIG_FAILED).stat().st_mode & 0o077 == 0
    assert not (conf / su.CONFIG_PENDING).exists()
    assert not (state / "staging/request.json").exists()
    assert _req(_serve(_wizard(tmp_path, conf, ask)), "GET", "/setup/")[0] == 503


def test_installer_failure_stays_out_of_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    su.setup_mode(conf)
    dep, node, env = su.host_config("Example", "EXAMPLE", "example-only-password")
    ask = su.request_apply(state / "staging")
    ask({"configure": {"deployment": dep, "node": node, "secrets": env}})

    def refuse(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        assert (conf / su.CONFIG_INSTALLING).exists()
        assert not (conf / su.CONFIG_PENDING).exists()
        return subprocess.CompletedProcess(cmd, 1, None, "")

    monkeypatch.setattr(su.subprocess, "run", refuse)
    assert su.main(["apply", "--conf", str(conf), "--state", str(state)]) == 1
    assert "chosen" in json.loads((conf / su.CONFIG_FAILED).read_text())
    assert not (conf / su.CONFIG_PENDING).exists()
    assert not (conf / su.SETUP_MARKER).exists()
    with pytest.raises(su.SetupError):
        su.setup_mode(conf)


def test_the_host_page_offers_certificate_lifetimes_and_records_the_choice() -> None:
    """Program Owner, 2026-12-18: 3 days, 7 days, 1 month, 3, 6 months, 1 year, none."""
    assert list(su.CERT_LIFETIMES) == ["3", "7", "30", "90", "180", "365", "none"]
    dep, _node, _env = su.host_config("Ex", "EX", "a-long-admin-pw", cert_days="7")
    assert dep["tak"]["certificate_days"] == 7
    dep, _node, _env = su.host_config("Ex", "EX", "a-long-admin-pw", cert_days="none")
    assert dep["tak"]["certificate_days"] == "none"
    dep, _node, _env = su.host_config("Ex", "EX", "a-long-admin-pw")
    assert dep["tak"]["certificate_days"] == int(su.DEFAULT_CERT_LIFETIME)
    with pytest.raises(su.SetupError, match="certificates last"):
        su.host_config("Ex", "EX", "a-long-admin-pw", cert_days="60")


# --- the host's clock from the administrator's phone (Program Owner, 2026-12-18)


def test_the_host_page_sets_the_clock_from_the_administrators_phone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    now = 1_800_000_000.0
    wiz.clock = lambda: now
    wiz.clock_state = tmp_path / "clock.json"
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    body = wiz.home("tok").decode()
    assert "Set the clock from this phone" in body
    assert "Date.now()" in body and "Clock not set" in body
    wiz.clock_state.write_text(json.dumps({"reason": "set from the phones"}))
    assert "set from the phones" in wiz.home("tok").decode()

    wiz.set_clock({"phone_ms": str((now + 90.25) * 1000)})
    assert asked == [{"clock_offset": 90.25}]
    for bad in ({}, {"phone_ms": "soon"}, {"phone_ms": "0"}, {"phone_ms": "nan"}):
        with pytest.raises(su.SetupError):
            wiz.set_clock(bad)
    assert len(asked) == 1


def test_the_root_step_hands_the_clock_offset_to_ftx_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []

    def run(cmd: list[str], check: bool) -> object:
        ran.append(cmd)
        return su.subprocess.CompletedProcess(cmd, 0)

    su.request_apply(tmp_path / "staging")({"clock_offset": -12.5})
    monkeypatch.setattr(su.subprocess, "run", run)
    assert su.main(["apply", "--state", str(tmp_path)]) == 0
    assert ran[0][1].endswith("ftx_clock.py") and ran[0][2:] == ["set-offset", "-12.5"]
    assert not (tmp_path / "staging" / "request.json").exists()


def test_a_changed_blocklist_sends_the_standby_a_new_copy_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []

    def run(cmd: list[str], check: bool) -> object:
        ran.append(cmd)
        return su.subprocess.CompletedProcess(cmd, 0)

    conf = tmp_path / "conf"
    conf.mkdir()
    unit = tmp_path / "ftx-replica-export.service"
    monkeypatch.setattr(su, "REPLICA_EXPORT_UNIT", str(unit))
    monkeypatch.setattr(su.subprocess, "run", run)
    for host, name in ((False, "alpha"), (True, "bravo"), (True, "bravo")):
        if host:
            unit.write_text("")
        su.request_apply(tmp_path / "staging")({"blocklist": [name]})
        assert su.main(["apply", "--state", str(tmp_path), "--conf", str(conf)]) == 0
    exports = [c for c in ran if "ftx-replica-export.service" in c]
    # Only on the host, and only when the list changed.
    assert exports == [
        ["/usr/bin/systemctl", "start", "--no-block", "ftx-replica-export.service"]
    ]


def test_the_host_page_names_a_callsign_two_devices_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    now = 1_800_000_000.0
    wiz.clock = lambda: now
    wiz.callsign_report = tmp_path / "callsign-conflicts.json"
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    assert "Callsign used by two devices" not in wiz.home("tok").decode()
    wiz.callsign_report.write_text(
        json.dumps([{"callsign": "<b>BRAVO-1</b>", "at": now - 60}])
    )
    body = wiz.home("tok").decode()
    assert "Callsign used by two devices: &lt;b&gt;BRAVO-1&lt;/b&gt;" in body
    wiz.clock = lambda: now + 3600
    assert "Callsign used by two devices" not in wiz.home("tok").decode()


# --- security review, 2026-12-18 ---------------------------------------------


@pytest.mark.parametrize("spread", [False, True])
def test_parallel_wrong_passwords_cannot_pass_the_attempt_limit(spread: bool) -> None:
    # From one address the limit is that address's; from a new address each
    # time, the ceiling for every address together (finding setup-8).
    limit = su.MAX_FAILED_LOGINS_ALL if spread else su.MAX_FAILED_LOGINS
    release = threading.Event()
    lock = threading.Lock()
    checked: list[str] = []
    refused: list[None] = []

    def slow_verify(password: str) -> bool:
        with lock:
            checked.append(password)
        release.wait(5)
        return False

    gate = su.Gate(slow_verify)
    tries = 3 * limit

    def guess(client: str) -> None:
        if gate.login("wrong", client) is None:
            with lock:
                refused.append(None)

    threads = [
        threading.Thread(target=guess, args=(f"10.78.3.{n}" if spread else "",))
        for n in range(tries)
    ]
    for t in threads:
        t.start()
    # Every guess either reaches the TAK check or is turned away at once.
    for _ in range(500):
        with lock:
            if len(checked) + len(refused) >= tries:
                break
        threading.Event().wait(0.01)
    release.set()
    for t in threads:
        t.join(5)
    assert len(checked) == limit
    assert len(refused) == tries
    assert gate.locked()


@pytest.mark.parametrize("length", ["-1", "lots"])
def test_a_bad_form_length_is_answered_not_read_to_the_end(
    server: tuple[int, FakeApi], length: str
) -> None:
    import socket

    port, _ = server
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(
            b"POST /setup/login HTTP/1.1\r\nHost: x\r\n"
            b"Content-Type: application/x-www-form-urlencoded\r\n"
            b"Content-Length: " + length.encode() + b"\r\n\r\npassword=wrong"
        )
        # The connection stays open, as an attacker's would.
        answer = s.recv(200)
    assert answer.startswith(b"HTTP/1.0 200") or answer.startswith(b"HTTP/1.0 401")


def test_every_page_carries_the_content_security_policy(
    server: tuple[int, FakeApi],
) -> None:
    port, _ = server
    _, headers, _ = _req(port, "GET", "/setup/")
    policy = headers["Content-Security-Policy"]
    assert policy == su.PAGE_CSP
    for directive in ("frame-ancestors 'none'", "form-action 'self'"):
        assert directive in policy
    assert "default-src 'none'" in policy


# --- joining a host by radio, with no cable (B-13 step 4) -----------------------

#: Obviously fake, in the join code's own symbols.
LAB_SAE = "EXAMPLELABMESHKY"


def test_a_join_code_carries_the_mesh_and_reads_back() -> None:
    dep = {"name": "Ex", "mesh_id": "ftx-0a1b2c"}
    code = su.join_code(dep, LAB_SAE)
    assert code == "0A1B2C-EXAM-PLEL-ABME-SHKY"
    assert su.parse_join_code(" 0a1b2c exam-plel ABME shky ") == {
        "mesh_id": "ftx-0a1b2c",
        "sae": LAB_SAE,
    }
    halow = su.join_code({**dep, "halow": {"channel": 28, "op_class": 68}}, LAB_SAE)
    assert halow == code + "-28-68"
    assert su.parse_join_code(halow)["halow"] == {"channel": 28, "op_class": 68}
    # A deployment from before join codes has none: older mesh ID or passphrase.
    assert su.join_code({"name": "Ex"}, LAB_SAE) is None
    assert su.join_code(dep, "Mixed-case-key16") is None
    for bad in (
        "",
        "0A1B2C-EXAM-PLEL-ABME",
        "0A1B2C-EXAM-PLEL-ABME-SHK1",
        code + "-x-y",
    ):
        with pytest.raises(su.SetupError):
            su.parse_join_code(bad)


def test_a_new_host_gets_a_join_code() -> None:
    dep, _node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    code = su.join_code(dep, sec["MESH_SAE"])
    assert code is not None and su.parse_join_code(code)["sae"] == sec["MESH_SAE"]
    assert render.mesh_id(dep) == dep["mesh_id"]


def test_a_radio_join_writes_the_rendered_mesh_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not the real sizes, so a size written anywhere else shows.
    monkeypatch.setattr(render, "MESH_MTU", {"halow": 1401, "wifi": 1402})
    monkeypatch.setattr(su, "_load", lambda _name, _path: render)
    region = render.load_region("us-915")
    code = su.parse_join_code("0A1B2C-EXAM-PLEL-ABME-SHKY")
    link = {"interface": "wlan1", "bearer": "wifi"}
    cmds = su.radio_join_commands(link, code, region, mesh_exists=False, out=tmp_path)
    profile = tmp_path / "wpa_supplicant-wlan1.conf"
    text = profile.read_text()
    assert profile.stat().st_mode & 0o777 == 0o600
    assert 'ssid="ftx-0a1b2c"' in text and f'sae_password="{LAB_SAE}"' in text
    channel = region["wifi"]["mesh_channel"]
    assert f"frequency={render.wifi_frequency_mhz(channel)}" in text
    assert cmds[0][0] == "wpa_supplicant" and cmds[0][-1] == str(profile)
    # The cable's steps, with the radio in the cable's place (BB-6, BB-31).
    assert cmds[1] == ["/usr/sbin/ip", "link", "add", "bat0", "type", "batadv"]
    assert ["/usr/sbin/batctl", "meshif", "bat0", "bridge_loop_avoidance", "0"] in cmds
    assert ["/usr/sbin/ip", "link", "set", "wlan1", "mtu", "1402"] in cmds
    reload = cmds.index(["/usr/bin/networkctl", "reload"])
    assert reload < cmds.index(
        ["/usr/sbin/ip", "link", "set", "wlan1", "master", "bat0"]
    )
    assert not any(su.UPLINK_PORT in c for c in cmds)
    # HaLow without the channel in the code, or a region that does not permit
    # it, renders nothing.
    halow = {"interface": "wlan1", "bearer": "halow"}
    with pytest.raises(su.SetupError, match=r"halow\.channel"):
        su.radio_join_commands(halow, code, region, mesh_exists=True, out=tmp_path)
    off = {**region, "halow": {**region["halow"], "permitted": False}}
    code = su.parse_join_code("0A1B2C-EXAM-PLEL-ABME-SHKY-28-68")
    with pytest.raises(su.SetupError, match="not marked permitted"):
        su.radio_join_commands(halow, code, off, mesh_exists=True, out=tmp_path)
    cmds = su.radio_join_commands(halow, code, region, mesh_exists=True, out=tmp_path)
    assert ["/usr/sbin/ip", "link", "set", "wlan1", "mtu", "1401"] in cmds
    s1g = (tmp_path / "wpa_supplicant-wlan1.conf").read_text()
    assert "channel=28" in s1g and "op_class=68" in s1g


def test_a_new_node_with_a_mesh_radio_can_join_by_code(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    _provision(conf)
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append, host=lambda *_a, **_k: (202, None))
    port = _serve(wiz)
    assert "radio-join" not in _req(port, "GET", "/setup/")[2]
    # Its only adapter makes the Wi-Fi this page is on, so it cannot join by it too.
    wiz.sys_net = _sysfs(tmp_path / "one", {"wlan1": "mt76x2u"})
    assert "radio-join" not in _req(port, "GET", "/setup/")[2]
    wiz.sys_net = _sysfs(tmp_path / "sys", {"wlan0": "brcmfmac", "wlan1": "mt76x2u"})
    assert "Join by radio" in _req(port, "GET", "/setup/")[2]
    assert "name=code" in _req(port, "GET", "/setup/radio-join")[2]
    status, _h, body = _req(port, "POST", "/setup/radio-join", {"code": "nonsense"})
    assert status == 400 and "join code" in body and asked == []
    # A HaLow code on a node with only a Wi-Fi mesh radio is refused too.
    halow = {"code": "0A1B2C-EXAM-PLEL-ABME-SHKY-28-68"}
    assert _req(port, "POST", "/setup/radio-join", halow)[0] == 400 and asked == []
    good = {"code": "0A1B2C-EXAM-PLEL-ABME-SHKY"}
    _req(port, "POST", "/setup/radio-join", good)
    assert asked == [{"radio_join": {**good, "interface": "wlan1", "bearer": "wifi"}}]


def test_the_parts_page_changes_the_node_that_is_set_up(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    _provision(conf)
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    port = _serve(wiz)
    wiz.sys_net = _sysfs(
        tmp_path / "sys", {"wlan0": "brcmfmac", "wlan1": "mt76x2u", "enp3s0": "r8169"}
    )
    home = _req(port, "GET", "/setup/")[2]
    assert "This MULE has" in home and 'href="parts"' in home
    assert "enp3s0" in _req(port, "GET", "/setup/parts")[2]
    pick = {"phones": "wlan9", "mesh": "", "cable": "enp3s0"}
    status, _h, body = _req(port, "POST", "/setup/parts", pick)
    assert status == 400 and "wlan9 is not plugged in" in body
    pick["phones"] = "wlan1"
    assert _req(port, "POST", "/setup/parts", pick)[0] == 200
    form = {"exercise": "Ex", "ssid": "W", "password": "a-long-admin-pw"}
    form["password2"] = form["password"]
    assert _req(port, "POST", "/setup/host", form)[0] == 200
    node = asked[-1]["configure"]["node"]
    assert (node["ap_interface"], node["uplink_interface"]) == ("wlan1", "enp3s0")
    assert "mesh_links" not in node


def test_the_host_page_says_when_a_part_is_gone(tmp_path: Path) -> None:
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    wiz = _wizard(tmp_path, conf, [].append)
    wiz.sys_net = _sysfs(tmp_path / "sys", {"wlan0": "brcmfmac", "eth0": "bcmgenet"})
    made = {
        "ap_interface": "wlan0",
        "uplink_interface": "eth0",
        "mesh_links": ["halow0"],
        "mesh_drivers": {"halow0": "morse"},
    }
    (conf / "node.json").write_text(json.dumps(made))
    assert "HaLow radio (halow0) is missing" in wiz.home("x").decode()
    (conf / "node.json").write_text(json.dumps({**made, "mesh_links": []}))
    assert "A part is missing" not in wiz.home("x").decode()


def test_setup_mode_uses_the_adapter_that_can_make_a_wifi(tmp_path: Path) -> None:
    import yaml

    net = _sysfs(tmp_path / "sys", {"wlp2s0": "brcmfmac", "enp3s0": "r8169"})
    su.setup_mode(tmp_path / "a", sys_net=net)
    made = yaml.safe_load((tmp_path / "a/node.yml").read_text())
    assert made["ap_interface"] == "wlp2s0"
    assert not (tmp_path / "a" / su.NO_SETUP_WIFI).exists()
    # With none, it says why, for the installer to print.
    su.setup_mode(tmp_path / "b", sys_net=_sysfs(tmp_path / "s2", {"eth0": "r8169"}))
    assert "phones" in (tmp_path / "b" / su.NO_SETUP_WIFI).read_text()


def test_a_link_to_the_host_is_known_whatever_adapter_makes_it(tmp_path: Path) -> None:
    node, route = tmp_path / "node.json", tmp_path / "route.json"
    node.write_text(json.dumps({"mesh_drivers": {"wmesh0": "ath9k_htc"}}))
    _route(route, "wmesh0", 100.0)
    assert su.host_bearer(route, node, tmp_path, lambda: 101.0) == "wifi"


def test_the_root_step_checks_a_radio_join_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    _provision(conf)
    net = _sysfs(tmp_path / "sys", {"wlan1": "mt76x2u"})
    ran: list[tuple] = []

    def join(staging: Path, **kw: object) -> int:
        ran.append((staging, kw["port"], kw["steps"]))
        return 0

    monkeypatch.setattr(su, "RADIO_JOIN_DIR", tmp_path / "join")
    monkeypatch.setattr(
        su,
        "radio_join_commands",
        lambda link, code, _region, **_k: [
            ["joined", link["interface"], code["mesh_id"]]
        ],
    )
    ask = {"code": "0A1B2C-EXAM-PLEL-ABME-SHKY", "interface": "wlan1"}

    def try_(extra: dict) -> int:
        return su.join_by_radio(
            conf,
            {**ask, **extra},
            tmp_path,
            net,
            join,
            run=lambda c, **_k: ran.append(c),
        )

    assert try_({"bearer": "halow"}) == 1
    assert try_({"interface": "wlan9", "bearer": "wifi"}) == 1
    assert try_({"code": "x", "bearer": "wifi"}) == 1
    assert ran == []
    assert try_({"bearer": "wifi"}) == 0
    # The cable's own root step runs it, so a failure reaches the page too.
    # BB-72: the service this runs in ends at once and takes what it started
    # with it, the mesh radio's supplicant too, unless that has its own.
    stop, (staging, port, [first]) = ran
    assert stop == ["/usr/bin/systemctl", "stop", "ftx-radio-join"]
    assert (staging, port) == (tmp_path, "wlan1")
    assert first[0] == "/usr/bin/systemd-run"
    assert "--unit=ftx-radio-join" in first and "--property=Type=forking" in first
    assert first[-3:] == ["joined", "wlan1", "ftx-0a1b2c"]
    (conf / su.SETUP_MARKER).unlink()
    assert try_({"bearer": "wifi"}) == 1


def test_the_host_page_shows_the_join_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    (conf / su.JOIN_SECRETS).write_text(f"MESH_SAE={sec['MESH_SAE']}\n")
    wiz = _wizard(tmp_path, conf, [].append)
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    body = wiz.home("tok").decode()
    assert su.join_code(dep, sec["MESH_SAE"]) in body
    (conf / su.JOIN_SECRETS).write_text("MESH_SAE=OldMixedCaseKey1\n")
    assert "Join by cable only" in wiz.home("tok").decode()


# --- one request at a time (bench bug BB-10) ----------------------------------------


def test_a_second_request_waits_and_never_replaces_the_first(tmp_path: Path) -> None:
    ask = su.request_apply(tmp_path, wait_s=0.0)
    ask({"ap_password": "first example password"})
    with pytest.raises(su.SetupError, match="pending"):
        ask({"add": [], "remove": ["old-map"]})
    waiting = json.loads((tmp_path / su.REQUEST).read_text())
    assert waiting == {"ap_password": "first example password"}
    # A blocklist the wizard merged into a waiting one is the exception.
    (tmp_path / su.REQUEST).unlink()
    ask({"blocklist": ["a"]})
    ask({"blocklist": ["a", "b"]})
    assert json.loads((tmp_path / su.REQUEST).read_text()) == {"blocklist": ["a", "b"]}


def test_a_request_made_during_another_is_kept(tmp_path: Path) -> None:
    """A map install deleted whatever request.json held when it ended."""
    ask = su.request_apply(tmp_path, wait_s=0.0)
    ask({"add": [], "remove": ["old-map"]})
    working = su.claim_request(tmp_path)
    assert su.request_waiting(tmp_path)
    ask({"refuse_radios": ["!0000beef"]})
    working.unlink()  # the install ends
    assert json.loads((tmp_path / su.REQUEST).read_text()) == {
        "refuse_radios": ["!0000beef"]
    }
    su.claim_request(tmp_path).unlink()
    assert not su.request_waiting(tmp_path)


def test_a_request_goes_through_once_the_root_step_takes_the_first(
    tmp_path: Path,
) -> None:
    ask = su.request_apply(tmp_path, wait_s=5.0)
    ask({"disconnect": True})
    taker = threading.Timer(0.2, lambda: su.claim_request(tmp_path).unlink())
    taker.start()
    ask({"clock_offset": 1.0})
    taker.join()
    assert json.loads((tmp_path / su.REQUEST).read_text()) == {"clock_offset": 1.0}


def test_a_merged_blocklist_never_replaces_a_request_that_came_after_its_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Finding setup-5: the blocklist merge checked request.json held a
    # blocklist, then replaced it. Between the two the root step can take that
    # blocklist and another writer (the map sync is another process) can put
    # its own request there, which the replace then destroyed.
    ask = su.request_apply(tmp_path, wait_s=5.0)
    ask({"blocklist": ["alice"]})
    seen: list[dict] = []
    other_done = threading.Event()

    def root_takes() -> None:
        working = su.claim_request(tmp_path)
        seen.append(json.loads(working.read_text()))
        working.unlink()

    def another_writer() -> None:
        su.request_apply(tmp_path, wait_s=5.0)(
            {"add": [], "remove": ["aor-old-topo"], "replace": False}
        )
        other_done.set()

    real = su._waiting_blocklist
    writer = threading.Thread(target=another_writer)

    def checked_then_raced(path: Path) -> bool:
        ok = real(path)
        root_takes()
        writer.start()
        other_done.wait(0.5)  # a writer that is not held back is done by now
        return ok

    monkeypatch.setattr(su, "_waiting_blocklist", checked_then_raced)
    ask({"blocklist": ["alice", "bob"]})
    monkeypatch.setattr(su, "_waiting_blocklist", real)
    while not other_done.is_set() or (tmp_path / su.REQUEST).exists():
        if (tmp_path / su.REQUEST).exists():
            root_takes()
        other_done.wait(0.05)
    writer.join(5)
    assert seen[0] == {"blocklist": ["alice"]}
    assert sorted(seen[1:], key=str) == sorted(
        [
            {"blocklist": ["alice", "bob"]},
            {"add": [], "remove": ["aor-old-topo"], "replace": False},
        ],
        key=str,
    )


def test_accounts_already_made_are_shown_when_the_tak_server_stops() -> None:
    """BB-15: the error lost passwords that are shown only once."""

    class Stops(FakeApi):
        def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
            if body["username"] == "bravo":
                raise ConnectionResetError
            return super().post(path, body)

    api = Stops()
    rows = su.add_users(["alpha", "bravo", "charlie"], "right", api)
    assert rows[0] == ("alpha", api.users["alpha"], "created")
    assert rows[1][1] and rows[1][2].startswith("no answer")
    assert rows[2] == ("charlie", "", "not tried: add again")


def _setup_mode_wizard(tmp_path: Path) -> su.Wizard:
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    wiz = _wizard(tmp_path, conf, lambda _req: None)
    wiz.set_ap_password({"password": AP_PASSWORD, "password2": AP_PASSWORD})
    (conf / su.AP_OPEN).unlink(missing_ok=True)  # what the root step does
    return wiz


def test_the_admin_and_wifi_passwords_must_differ(tmp_path: Path) -> None:
    """BB-3: every participant gets the Wi-Fi password."""
    wiz = _setup_mode_wizard(tmp_path)
    form = {"exercise": "Lab", "ssid": "LAB", "cert_days": "30"}
    with pytest.raises(su.SetupError, match="different passwords"):
        wiz.setup_host({**form, "password": AP_PASSWORD, "password2": AP_PASSWORD})
    other = "another example one"
    assert b"Setting up" in wiz.setup_host(
        {**form, "password": other, "password2": other}
    )


def test_the_passwords_must_differ_after_the_page_restarted_too(tmp_path: Path) -> None:
    """B-35: only the page's memory knew the Wi-Fi password, so a restart lost it."""
    _setup_mode_wizard(tmp_path)
    conf = tmp_path / "conf"
    su.note_wifi_password(conf, AP_PASSWORD)  # what the root step does
    kept = (conf / su.WIFI_CHECK).read_text()
    assert AP_PASSWORD not in kept
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)  # started again
    form = {"exercise": "Lab", "ssid": "LAB", "cert_days": "30"}
    with pytest.raises(su.SetupError, match="different passwords"):
        wiz.setup_host({**form, "password": AP_PASSWORD, "password2": AP_PASSWORD})
    assert asked == []
    other = "another example one"
    assert b"Setting up" in wiz.setup_host(
        {**form, "password": other, "password2": other}
    )


def test_the_root_step_leaves_the_password_check_only_during_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    monkeypatch.setattr(su, "apply_password", lambda *_a: None)
    args = ["apply", "--conf", str(conf), "--state", str(tmp_path)]
    ask = su.request_apply(tmp_path / "staging")
    ask({"ap_password": AP_PASSWORD})
    assert su.main(args) == 0
    assert su.is_wifi_password(conf, AP_PASSWORD)
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    sec = {**sec, "WIFI_PSK": AP_PASSWORD}
    su.configure(conf, {"deployment": dep, "node": node, "secrets": sec})
    assert not (conf / su.WIFI_CHECK).exists()
    ask({"ap_password": AP_PASSWORD})  # changed later, on a configured host
    assert su.main(args) == 0
    assert not (conf / su.WIFI_CHECK).exists()


@pytest.mark.parametrize("broken", ["", "x", "00:zz", ":"])
def test_a_damaged_password_check_does_not_stop_setup(
    tmp_path: Path, broken: str
) -> None:
    (tmp_path / su.WIFI_CHECK).write_text(broken)
    assert not su.is_wifi_password(tmp_path, AP_PASSWORD)
    assert not su.is_wifi_password(tmp_path / "none", AP_PASSWORD)


def test_each_password_box_says_who_gets_it(tmp_path: Path) -> None:
    """B-35: the Program Owner wants it "distinctly clear" which one is being set."""
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    wiz = _wizard(tmp_path, conf, lambda _req: None)
    wifi = wiz.ap_password_page().decode()
    assert "Wi-Fi password" in wifi and su.WIFI_FOR in wifi
    assert "administrator password" in wifi  # that it is not this one
    (conf / su.AP_OPEN).unlink()
    host = wiz.host_form_page().decode()
    assert "Administrator password" in host and su.ADMIN_FOR in host
    assert "Admin password" not in host
    assert "not the Wi-Fi password" in host


def test_a_wifi_password_change_cannot_reuse_the_admin_one(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    (conf / su.SETUP_MARKER).unlink()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    wiz.admin_password = lambda: AP_PASSWORD
    with pytest.raises(su.SetupError, match="different passwords"):
        wiz.set_ap_password({"password": AP_PASSWORD, "password2": AP_PASSWORD})
    assert asked == []


def test_a_refused_host_form_keeps_all_but_the_passwords(tmp_path: Path) -> None:
    """BB-4: a short password emptied the names."""
    wiz = _setup_mode_wizard(tmp_path)
    typed = {
        "exercise": 'Lab "one" <x>',
        "ssid": "LAB",
        "halow_channel": "46",
        "password": "synthetic-short",
        "password2": "synthetic-short",
        "cert_days": "30",
    }
    text = wiz.host_form_page("too short", typed).decode()
    assert 'value="Lab &quot;one&quot; &lt;x&gt;"' in text
    assert 'value="LAB"' in text and 'value="46"' in text
    assert "<details open>" in text
    assert "synthetic-short" not in text
    assert "<details open>" not in wiz.host_form_page().decode()


def test_the_waiting_page_says_why_the_cable_link_failed(tmp_path: Path) -> None:
    """BB-6: the reason was written down, but not shown."""
    conf = tmp_path / "conf"
    su.setup_mode(conf)

    def nobody(*_a: object, **_k: object) -> tuple[int, object]:
        raise OSError

    wiz = _wizard(tmp_path, conf, lambda _req: None, nobody)
    wiz.joining = {"token": None, "code": None, "tries": 0}
    assert b"did not start" not in wiz.setup_client_poll()
    wiz.staging.mkdir(parents=True, exist_ok=True)
    (wiz.staging / su.UPLINK_ERROR).write_text("link set eth0 up: <no device>\n")
    text = wiz.setup_client_poll().decode()
    assert "did not start" in text and "&lt;no device&gt;" in text


def test_a_root_step_that_failed_is_on_the_host_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-11: the page said saved or requested, and only the journal knew."""
    state, conf = tmp_path / "state", tmp_path / "conf"
    su.setup_mode(conf)
    (conf / su.SETUP_MARKER).unlink()
    staging = state / "staging"
    argv = ["apply", "--state", str(state), "--conf", str(conf)]

    def refuse(*_a: object) -> None:
        raise su.PasswordError("hostapd <refused> it")

    monkeypatch.setattr(su, "apply_password", refuse)
    # Not this machine's own unit: a host built here has one.
    monkeypatch.setattr(su, "REPLICA_EXPORT_UNIT", str(tmp_path / "no-unit"))

    def broken(cmd: list[str], **_k: object) -> None:
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(su.subprocess, "run", broken)
    su.request_apply(staging)({"ap_password": AP_PASSWORD})
    assert su.main(argv) == 1
    su.request_apply(staging)({"disconnect": True})
    with pytest.raises(subprocess.CalledProcessError):
        su.main(argv)
    wiz = _wizard(tmp_path, conf, lambda _req: None)
    wiz.staging = staging
    text = wiz.home("t").decode()
    assert "Wi-Fi password was not changed: hostapd &lt;refused&gt; it" in text
    assert "phones were not disconnected" in text
    assert AP_PASSWORD not in text

    monkeypatch.setattr(su, "apply_password", lambda *_a: None)
    su.request_apply(staging)({"ap_password": AP_PASSWORD})
    assert su.main(argv) == 0
    assert "was not changed" not in wiz.home("t").decode()


def test_a_copy_the_page_may_not_read_is_not_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-38: right after a takeover the request ended without an answer."""
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    (conf / su.JOIN_SECRETS).write_text("REPLICA_TOKEN=synthetic\n")
    wiz = _wizard(tmp_path, conf, lambda _req: None)

    def denied(*_a: object, **_k: object) -> bool:
        raise PermissionError

    monkeypatch.setattr(Path, "is_file", denied)
    assert wiz.replica_file("snapshot.json", "synthetic") is None


def test_the_host_page_says_when_this_phone_and_the_host_disagree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-26: the host was 44 s slow and read as confirmed; the page never said."""
    import shutil

    node = shutil.which("node")
    if node is None:
        pytest.skip("node runs the page's own script")
    conf = tmp_path / "conf"
    su.write_conf(conf, *su.host_config("Ex", "EX-WIFI", "a-long-admin-pw"))
    wiz = _wizard(tmp_path, conf, [].append)
    now = 1_800_000_000.0
    wiz.clock = lambda: now
    wiz.clock_state = tmp_path / "clock.json"
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    assert "clockdiff" not in wiz.home("tok").decode()  # not set: Needs you says so
    wiz.clock_state.write_text(json.dumps({"reason": "set from the phones"}))
    body = wiz.home("tok").decode()
    assert f"data-node-ms={int(now * 1000)}" in body
    script = body.split("<script>")[1].split("</script>")[0]
    # The page's own script, with this phone's clock off by phone_s.
    harness = """
const els = {clockdiff: {dataset: {nodeMs: process.argv[2]}, hidden: true},
             clockdifftext: {textContent: ""}, nothingneeds: {hidden: false}};
global.document = {getElementById: id => els[id]};
Date.now = () => Number(process.argv[2]) + Number(process.argv[3]) * 1000;
eval(process.argv[1]);
console.log(JSON.stringify([els.clockdiff.hidden, els.clockdifftext.textContent,
                            els.nothingneeds.hidden]));
"""
    seen = {}
    for phone_s in (44.2, -12, 3, 0):
        out = subprocess.run(  # noqa: S603 - node and this test's own script
            [node, "-e", harness, script, str(int(now * 1000)), str(phone_s)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        seen[phone_s] = json.loads(out)
    # It needs the administrator, so "Nothing needs you" goes.
    assert seen[44.2] == [False, "This phone is 44 s ahead of the host.", True]
    assert seen[-12] == [False, "This phone is 12 s behind the host.", True]
    assert seen[3] == [True, "", False] and seen[0] == [True, "", False]
    assert body.index("id=nothingneeds") < body.index("<script>")
    # The same limit as the status page's clock row.
    status = _load("ftx_status_bb26", FTX / "ftx_status.py")
    assert su.CLOCK_DIFFERS_S == status.CLOCK_DIFFERS_S


# --- removing a node frees its number (bench bug BB-23) ------------------------------


def test_a_removed_node_frees_its_number(tmp_path: Path) -> None:
    registry = su.NodeRegistry(tmp_path / "nodes.json", Clock())
    numbers = []
    tokens = []
    for _ in range(8):
        token, code = registry.request()
        tokens.append(token)
        numbers.append(registry.approve(code))
    assert numbers == list(range(2, 10)) and registry.approved() == numbers
    with pytest.raises(su.SetupError, match="nine nodes"):
        registry.approve(registry.request()[1])
    registry.remove(3)
    assert 3 not in registry.approved()
    # The removed node's token no longer fetches the deployment.
    dep, _, sec = su.host_config("Ex", "W", "a-long-admin-pw")
    assert registry.bundle(tokens[1], dep, sec) is None
    assert registry.approve(registry.request()[1]) == 3
    with pytest.raises(su.SetupError, match="not an approved node"):
        registry.remove(42)
    # Kept across a restart of the page.
    assert su.NodeRegistry(tmp_path / "nodes.json", Clock()).approved() == list(
        range(2, 10)
    )


def test_the_host_page_removes_a_node_only_when_told_it_is_off(
    tmp_path: Path,
) -> None:
    conf = tmp_path / "host"
    su.write_conf(conf, *su.host_config("Ex", "W", "a-long-admin-pw"))
    (conf / su.JOIN_SECRETS).write_text("")
    wiz = _wizard(tmp_path, conf, [].append)
    assert "Remove a MULE" not in wiz.home("tok").decode()
    _token, code = wiz.registry.request("example.invalid")
    said = wiz.approve({"code": code})
    assert "backup MULE" in said and "LoRa radio" in said
    body = wiz.home("tok").decode()
    assert "Remove a MULE" in body and "mule-2 (backup)" in body
    with pytest.raises(su.SetupError, match="wiped or switched off"):
        wiz.remove_node({"index": "2"})
    assert wiz.registry.approved() == [2]
    said = wiz.remove_node({"index": "2", "gone": "1"})
    assert "Removed mule-2" in said and wiz.registry.approved() == []


# --- a failed configuration can be tried again (bench bug BB-12) ---------------------


def test_a_failed_setup_says_why_and_can_be_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-12: configure.failed made every page say only "Setup failed", for good."""
    conf, state = tmp_path / "conf", tmp_path / "state"
    su.setup_mode(conf)
    dep, node, env = su.host_config("Example", "EXAMPLE", "example-only-password")
    staging = state / "staging"
    su.request_apply(staging)(
        {"configure": {"deployment": dep, "node": node, "secrets": env}}
    )
    args = ["apply", "--conf", str(conf), "--state", str(state)]
    runs: list[list[str]] = []
    said = "+ secret=example-only-password\ninstall.sh: no space left on the card\n"

    def install(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        runs.append(cmd)
        return subprocess.CompletedProcess(cmd, 1 if len(runs) == 1 else 0, None, said)

    monkeypatch.setattr(su.subprocess, "run", install)
    assert su.main(args) == 1
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    wiz.staging = staging
    port = _serve(wiz)
    status, _h, body = _req(port, "GET", "/setup/")
    assert status == 503 and "no space left on the card" in body
    # Only the installer's own lines reach the page, never what else it printed.
    assert "example-only-password" not in body
    assert "Try again with the same settings" in body
    status, _h, body = _req(port, "POST", "/setup/retry-setup")
    assert status == 202 and asked == [{"retry_configure": True}]
    # The root step runs the same configuration again, from the kept copy.
    su.request_apply(staging)(asked[0])
    assert su.main(args) == 0
    assert len(runs) == 2 and runs[1] == runs[0]
    assert not (conf / su.CONFIG_FAILED).exists()
    assert not (staging / f"failed-{su.CONFIGURE_STEP}.txt").exists()
    assert yaml_load(conf / "deployment.yml") == dep


def test_a_failed_setup_is_tried_again_only_from_the_setup_wifi(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    su.setup_mode(conf)
    (conf / su.CONFIG_FAILED).write_text(json.dumps({"chosen": {}}))
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    monkeypatch.setattr(su, "on_setup_wifi", lambda _addr: False)
    port = _serve(wiz)
    status, _h, body = _req(port, "POST", "/setup/retry-setup")
    assert status == 503 and asked == []
    assert "join this MULE's setup Wi-Fi" in body
    assert "retry-setup" not in body


def yaml_load(path: Path) -> object:
    import yaml

    return yaml.safe_load(path.read_text())


def test_a_node_keeps_the_identity_it_was_first_given(tmp_path: Path) -> None:
    """BB-37: its mesh addresses come from it, through every later write."""
    conf = tmp_path / "conf"
    su.setup_mode(conf, lambda k: bytes(range(1, k + 1)))
    first = yaml.safe_load((conf / "node.yml").read_text())["identity"]
    assert re.fullmatch(r"[0-9a-f]{6}", first)
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    assert "identity" not in node  # the page does not choose it
    su.configure(conf, {"deployment": dep, "node": node, "secrets": sec})
    assert yaml.safe_load((conf / "node.yml").read_text())["identity"] == first


def test_two_nodes_get_different_identities(tmp_path: Path) -> None:
    ids = {su.node_identity(tmp_path / str(n)) for n in range(4)}
    assert len(ids) == 4


def test_a_radio_whose_name_has_no_account_is_flagged_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Program Owner, 2026-12-22: "Let in, but flag it"."""
    conf = tmp_path / "conf"
    conf.mkdir()
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    wiz.radios = list
    names = ("Rescue 12", "Stranger", "Gone")
    wiz.heard = lambda: [
        {"node": f"!0000000{i}", "callsign": n} for i, n in enumerate(names)
    ]
    accounts = [("rescue_12", True), ("gone", False)]
    monkeypatch.setattr(su, "list_users", lambda *_a: accounts)
    rows = wiz.home("tok").decode().split("<div class=row>")
    row = {n: next(r for r in rows if r.startswith(f"<span>{n}<")) for n in names}
    assert "Not signed up" not in row["Rescue 12"]
    assert "Not signed up" in row["Stranger"].split("</form>")[0]
    assert "relayed" in row["Stranger"]
    assert "account blocked" in row["Gone"]

    def down(*_a: object) -> None:
        raise OSError("TAK is starting")

    monkeypatch.setattr(su, "list_users", down)
    assert ", <b>Not signed up" not in wiz.home("tok").decode()


def test_the_administrator_chooses_who_shows_on_lora(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    assert "Who shows on LoRa: everyone" in su.ftx_team.card(conf, "t")
    form = {"team": "1", "team_name": "Rescue", "team_leave": "30"}
    assert "one marker" in wiz.team_marker(form)
    setting = {"on": True, "name": "Rescue", "leave_m": 30}
    assert asked == [{"team_marker": setting}]
    su.ftx_team.write(conf, setting)
    page = su.ftx_team.card(conf, "t")
    assert "one marker a team" in page and 'value="Rescue"' in page
    for bad in ({"team_name": "<b>"}, {"team_leave": "7"}, {"team_leave": "x"}):
        assert "Not saved" in wiz.team_marker({**form, **bad})
    assert len(asked) == 1


@pytest.mark.parametrize(
    "bad", [None, [], {}, {"on": True, "name": "<b>", "leave_m": 20}]
)
def test_the_root_step_checks_the_team_setting_again(
    tmp_path: Path, bad: object
) -> None:
    with pytest.raises(ValueError, match="team marker"):
        su.ftx_team.write(tmp_path, bad)
    assert not (tmp_path / su.ftx_team.FILE).exists()


def test_the_first_setup_carries_the_team_choice(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    _provision(conf)
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    form = {"exercise": "Ex", "ssid": "W", "password": "a-long-admin-pw", "team": "1"}
    wiz.setup_host({**form, "password2": form["password"]})
    su.configure(conf, asked[-1]["configure"])
    got = su.ftx_team.current(conf)
    assert (got.on, got.name, got.leave_m) == (True, "Fire Team", 30)


def test_the_administrator_chooses_whose_pins_go_on_lora(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    assert "Pins over LoRa: iPhones and Android" in wiz._pins_for_html("t")
    wiz.pins_for({"iphone": "1"})
    assert asked == [{"pins_iphone_only": True}]
    su.write_pins_for(conf, True)
    assert "Pins over LoRa: iPhones only" in wiz._pins_for_html("t")
    su.write_pins_for(conf, False)
    assert not (conf / su.PINS_IPHONE_ONLY).exists()


def test_starting_points_are_chosen_behind_the_admin_sign_in(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    wiz.start_page.path = tmp_path / "points.json"
    port = _serve(wiz)
    path = su.SETUP_PREFIX + "start-points"

    def ask(method: str, cookie: str = "", **form: str) -> str:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        body = su.urllib.parse.urlencode(form) if form else None
        c.request(method, path, body, {"Cookie": cookie})
        return c.getresponse().read().decode()

    assert "Add your own" not in ask("GET")
    sid = wiz.gate.login("right")
    cookie, csrf = f"ftxsetup={sid}", wiz.gate.csrf(sid)
    assert "Add your own" in ask("GET", cookie)
    point = {"do": "drop", "label": "MEET", "position": "38.0, -98.0"}
    ask("POST", cookie, csrf="wrong", **point)
    assert wiz.start_page.points() == []
    assert "MEET" in ask("POST", cookie, csrf=csrf, **point)
    bad = ask("POST", cookie, csrf=csrf, **(point | {"position": "nowhere"}))
    assert "class=bad" in bad
    ask("POST", cookie, csrf=csrf, do="share", name="Day one")
    assert json.loads(wiz.start_page.path.read_text())["name"] == "Day one"
    assert "Day one: 1 shared" in wiz.home("tok").decode()


def test_a_new_account_is_copied_to_the_standby_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-97: whoever joined in the 5 minutes before a takeover lost the account."""
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "node.json").write_text(json.dumps({"domain": "example.test"}))
    wiz = _wizard(tmp_path, conf, lambda _body: None)
    due = wiz.staging.parent / su.COPY_DUE
    made: dict[str, bytes] = {"tak.zip": b"x"}
    monkeypatch.setattr(su.ftx_person, "connection_files", lambda *_a: made)

    listed = su.list_users
    code = wiz.sign_up.turn_on()
    person = {"code": code, "notice": "yes", "callsign": "Alpha"}
    wiz.join(person)
    assert due.exists()
    due.unlink()
    # Nobody new: nothing to copy.
    with pytest.raises(su.SetupError):
        wiz.join(person | {"code": "wrong"})
    assert not due.exists()
    wiz.users({"names": "Bravo"})
    assert due.exists()
    due.unlink()
    monkeypatch.setattr(su, "list_users", lambda *_a: [("Bravo", True)])
    wiz.phone_file({"name": "Bravo"})  # a new certificate
    assert due.exists()
    due.unlink()

    # The person has joined even if the copy cannot be asked for.
    monkeypatch.setattr(su, "list_users", listed)
    monkeypatch.setattr(su.Path, "touch", _refuses)
    assert wiz.join(person | {"callsign": "Charlie"})


def _refuses(*_a: object, **_k: object) -> None:
    raise PermissionError("read-only")


def test_the_copy_after_joining_never_misses_a_later_account() -> None:
    units = ROOT / "os/ftx-2027-iec/templates/units"
    marker = f"/var/lib/fml-ftx/setup/{su.COPY_DUE}"
    # PathExists= is looked at again when the service ends; PathChanged= is not.
    assert f"\nPathExists={marker}\n" in (units / "ftx-join-copy.path").read_text()
    steps = [
        x.removeprefix("ExecStart=")
        for x in (units / "ftx-join-copy.service").read_text().splitlines()
        if x.startswith("ExecStart=")
    ]
    # Everyone who joins together, then the marker, then a copy from after that.
    assert steps == [
        "/bin/sleep 5",
        f"/bin/rm -f {marker}",
        "/usr/bin/systemctl restart ftx-replica-export.service",
    ]
    install = (ROOT / "os/ftx-2027-iec/install.sh").read_text()
    assert install.count("ftx-replica-export.timer ftx-join-copy.path") == 2


def test_the_host_page_offers_the_public_or_the_exercises_own_frequency(
    tmp_path: Path,
) -> None:
    dep, _node, _env = su.host_config("Ex", "EX", "a-long-admin-pw")
    assert dep["meshtastic"]["frequency"] == "public"
    dep, _node, _env = su.host_config("Ex", "EX", "a-long-admin-pw", lora="private")
    assert dep["meshtastic"]["frequency"] == "private"
    with pytest.raises(su.SetupError, match="frequency"):
        su.host_config("Ex", "EX", "a-long-admin-pw", lora="other")
    wiz = _setup_mode_wizard(tmp_path)
    assert "<option value=public selected>" in wiz.host_form_page().decode()
    typed = {"exercise": "Lab", "ssid": "LAB", "lora": "private"}
    again = wiz.host_form_page("too short", typed).decode()
    assert "<option value=private selected>" in again
    asked: list[dict] = []
    wiz.request = asked.append
    other = "another example one"
    wiz.setup_host({**typed, "password": other, "password2": other})
    sent = asked[-1]["configure"]["deployment"]
    assert sent["meshtastic"]["frequency"] == "private"


def test_a_persons_page_may_run_its_check_script(tmp_path: Path) -> None:
    """Without this the browser blocks phone-check.js, and nothing says so."""
    (tmp_path / "node.json").write_text('{"domain": "ftx.lan"}')
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    token = wizard.links.add("ann", {"iphone": b"x"})
    srv = su.http.server.ThreadingHTTPServer(("127.0.0.1", 0), su.make_handler(wizard))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        status, headers, body = _req(port, "GET", f"{su.FILE_PREFIX}{token}")
    finally:
        srv.shutdown()
    assert status == 200 and "/phone-check.js" in body
    policy = dict(
        part.strip().split(" ", 1)
        for part in headers["Content-Security-Policy"].split(";")
    )
    assert "'self'" in policy["script-src"].split()
    assert policy["connect-src"] == "'self'"


def test_the_host_page_does_not_wait_for_the_tak_server(tmp_path: Path) -> None:
    """It took 7 to 10 s to open on a busy host (Pi 4, 2026-12-27)."""
    answering, asked = threading.Event(), []

    class Slow(FakeUserApi):
        def open(self, url: str, timeout: float = 10) -> io.BytesIO:
            asked.append(url)
            answering.wait(10)
            return super().open(url, timeout)

    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    wizard.api = lambda: Slow(users=("example",))
    port = _serve(wizard)
    _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    started = time.monotonic()
    status, headers, body = _req(port, "GET", "/setup/", cookie=cookie)
    assert status == 200 and time.monotonic() - started < 1
    assert asked == []
    assert "<a href=people>" in body  # a browser without scripts gets there too
    assert "connect-src 'self'" in headers["Content-Security-Policy"]
    answering.set()
    status, _, part = _req(port, "GET", "/setup/people?part", cookie=cookie)
    assert status == 200 and part.startswith("<details id=accounts>")
    assert "<span>example" in part
    status, _, whole = _req(port, "GET", "/setup/people", cookie=cookie)
    assert status == 200 and part in whole and "<h1>People</h1>" in whole


def test_the_page_after_an_error_may_load_the_people(tmp_path: Path) -> None:
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    port = _serve(wizard)
    _, headers, _ = _req(port, "POST", "/setup/login", {"password": "right"})
    cookie = headers["Set-Cookie"].split(";")[0]
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    csrf = home.split("name=csrf value=")[1].split(">")[0]
    form = {"names": "not a valid name!", "csrf": csrf}
    _, headers, body = _req(port, "POST", "/setup/users", form, cookie)
    assert "<b class=bad>" in body and "people?part" in body
    assert "connect-src 'self'" in headers["Content-Security-Policy"]


def test_the_people_list_needs_the_administrator(tmp_path: Path) -> None:
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    port = _serve(wizard)
    status, _, body = _req(port, "GET", "/setup/people?part")
    assert (status, body) == (403, "")
    _, _, body = _req(port, "GET", "/setup/people")
    assert "Sign in" in body and "accounts" not in body


def test_a_page_that_reloads_itself_does_not_load_the_people(tmp_path: Path) -> None:
    """During a map pull it reloads every 5 s, before a busy host can answer."""
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    assert "fetch('people?part')" in wizard.home("token").decode()
    wizard.places_fetch = SimpleNamespace(
        asked=None, state={"running": True, "now": "fire stations", "error": ""}
    )
    page = wizard.home("token").decode()
    assert 'http-equiv="refresh"' in page
    assert "<a href=people>" in page and "people?part" not in page


def test_the_people_list_shows_who_needs_help_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    monkeypatch.setattr(
        su,
        "list_users",
        lambda *_a: [("ann", True), ("ben", True), ("cat", True), ("dan", False)],
    )
    people = su.ftx_people
    state = {"ann": people.CONNECTED, "ben": people.AWAY, "cat": people.NOT_JOINED}
    monkeypatch.setattr(people, "read", lambda names, _get: (state, 1))
    page = wizard._accounts_html("token")
    order = [page.index(f"<span>{n}") for n in ("cat", "ben", "ann", "dan")]
    assert order == sorted(order)
    assert "4 accounts, 1 connected, 1 not connected now, 1 not joined yet" in page
    assert "1 connected with no position" in page

    def unread(*_a: object) -> None:
        raise ValueError("no list")

    # Blocking must stay possible when the states cannot be read.
    monkeypatch.setattr(people, "read", unread)
    page = wizard._accounts_html("token")
    assert page.count("<button>Block</button>") == 3 and "not joined" not in page


def test_a_radio_on_newer_firmware_is_pointed_out(tmp_path: Path) -> None:
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    heard = {"node": "!0000beef", "callsign": "Eve", "uid": "", "last_heard": 1}
    wizard.heard = lambda: [heard]
    assert "newer" not in wizard._heard_html("token")
    wizard.heard = lambda: [{**heard, "newer": True}]
    page = wizard._heard_html("token")
    assert "1 radio(s) heard use a newer TAK format" in page
    assert su.ftx_radio.FIRMWARE in page


def test_someone_who_fills_the_lora_channel_is_named_with_what_to_change(
    tmp_path: Path,
) -> None:
    """One iPhone sent 21 positions in 4 minutes, 45 % of the channel (2026-12-30)."""
    wizard = _wizard(tmp_path, tmp_path, lambda _r: None)
    heard = {"node": "!0000a001", "callsign": "ALPHA", "uid": "", "last_heard": 1}
    wizard.heard = lambda: [heard]
    assert "fills" not in wizard._heard_html("token")
    fills = {"packets": 21, "positions": 21, "minutes": 4, "part": 45}
    wizard.heard = lambda: [{**heard, "fills": fills}]
    page = wizard._heard_html("token")
    assert "<b>ALPHA</b> fills the LoRa channel: 21 positions in 4 minutes" in page
    assert "about 45 % of it" in page and "come back to the Wi-Fi" in page
    assert "Meshtastic app alone" in page
    unknown = {**fills, "part": None}
    wizard.heard = lambda: [{**heard, "callsign": "<i>", "fills": unknown}]
    page = wizard._heard_html("token")
    assert "&lt;i&gt;" in page and " % " not in page
    wizard.heard = lambda: [{**heard, "fills": {"packets": "x"}}]
    assert "fills the" not in wizard._heard_html("token")


def test_only_a_signed_in_administrator_is_marked_for_opentakserver_s_pages(
    tmp_path: Path,
) -> None:
    """Participants never see OpenTAKServer's own pages; the administrator keeps them.

    FINAL-SPRINT.md, part 2: the link is on the host page.
    """
    conf = tmp_path / "conf"
    conf.mkdir()
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    port = _serve(wiz)
    status, headers, body = _req(port, "GET", su.SETUP_PREFIX + "ots")
    assert "ftxots" not in headers.get("Set-Cookie", "") and "password" in body
    sid = wiz.gate.login("right")
    status, headers, _ = _req(
        port, "GET", su.SETUP_PREFIX + "ots", None, f"ftxsetup={sid}"
    )
    assert status == http.client.SEE_OTHER and headers["Location"] == "/dashboard"
    assert headers["Set-Cookie"] == su.OTS_MARK and "Secure" in su.OTS_MARK
    # Read by the browser map's own script, so not HttpOnly; it lets nobody in.
    assert "HttpOnly" not in su.OTS_MARK
    assert "href=ots>Open OpenTAKServer" in wiz.home(wiz.gate.csrf(sid) or "").decode()


def _own_package_zip(name: str = "Exercise overlays") -> bytes:
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(
            "MANIFEST/manifest.xml",
            '<MissionPackageManifest version="2"><Configuration>'
            f'<Parameter name="name" value="{name}"/></Configuration>'
            "</MissionPackageManifest>",
        )
        z.writestr("a.kml", "<kml/>")
    return out.getvalue()


def _upload(
    port: int, cookie: str, fields: dict[str, str], file: bytes, length: int = -1
) -> tuple[int, str]:
    """Send the host page's upload form as a browser does (multipart/form-data)."""
    edge = "----ftx-example-boundary"
    head = "Content-Disposition: form-data; name="
    parts = [
        f'--{edge}\r\n{head}"{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()
    ]
    parts.append(
        f'--{edge}\r\nContent-Disposition: form-data; name="package"; '
        'filename="overlays.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode()
        + file
        + b"\r\n"
    )
    body = b"".join(parts) + f"--{edge}--\r\n".encode()
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.putrequest("POST", "/setup/own-package")
    c.putheader("Content-Type", f"multipart/form-data; boundary={edge}")
    c.putheader("Content-Length", str(len(body) if length < 0 else length))
    c.putheader("Cookie", cookie)
    c.endheaders()
    if length < 0:
        c.send(body)
    r = c.getresponse()
    return r.status, r.read().decode()


def test_the_administrator_uploads_a_tak_package_people_can_take(
    tmp_path: Path,
) -> None:
    """Program Owner, 2026-12-30: checked, kept, offered (ftx_own_package)."""
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    wiz = _wizard(tmp_path, conf, lambda _r: None)
    port = _serve(wiz)
    # Nobody signed in can upload one.
    status, body = _upload(port, "", {"csrf": "x"}, _own_package_zip())
    assert "action=login" in body and "Your own TAK package" not in body
    assert su.ftx_own_package.offer(wiz.own_package) is None
    cookie, csrf = _signed_in(port)
    home = _req(port, "GET", "/setup/", cookie=cookie)[2]
    assert "Your own TAK package" in home and "enctype=multipart/form-data" in home
    status, body = _upload(port, cookie, {"csrf": "stale"}, _own_package_zip())
    assert status == 403
    status, body = _upload(port, cookie, {"csrf": csrf}, b"not a zip")
    assert status == 400 and "Not uploaded. That file is not a zip." in body
    status, body = _upload(port, cookie, {"csrf": csrf}, _own_package_zip())
    assert status == 200
    assert "Exercise overlays is offered to everyone who joins" in body
    offered = su.ftx_own_package.offer(wiz.own_package)
    assert offered is not None and "Exercise overlays" in body
    # Anyone on the Wi-Fi takes it by its address, with no sign-in.
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", offered["href"])
    r = c.getresponse()
    assert r.status == 200 and r.read() == _own_package_zip()
    assert (
        r.getheader("Content-Disposition") == 'attachment; filename="mule-package.zip"'
    )
    assert _req(port, "GET", su.ftx_own_package.HREF + "0" * 64 + ".zip")[0] == 404
    # Too large: refused before it is read, with what to do.
    over = su.ftx_own_package.MAX_BYTES + su.OWN_PACKAGE_SLACK + 1
    status, body = _upload(port, cookie, {"csrf": csrf}, b"", length=over)
    assert status == 413 and "Make the package smaller" in body
    # Step 3, Layers, offers it on the join page and the person's own steps.
    (conf / "node.json").write_text('{"domain": "ftx.lan"}')
    token = wiz.links.add("alpha", {"iphone": b"x"})
    joined = _req(port, "GET", "/join/", cookie=f"ftxjoined=alpha/{token}")[2]
    steps = _req(port, "GET", f"{su.FILE_PREFIX}{token}")[2]
    for shown in (joined, steps):
        layers = shown.split("id=step-layers", 1)[1].split("</section>", 1)[0]
        assert "data-none" not in layers and "Exercise overlays" in layers
        assert f'href="{offered["href"]}"' in layers
    _req(port, "POST", "/setup/own-package-remove", {"csrf": csrf}, cookie)
    assert su.ftx_own_package.offer(wiz.own_package) is None
    joined = _req(port, "GET", "/join/", cookie=f"ftxjoined=alpha/{token}")[2]
    assert "Exercise overlays" not in joined


def test_the_form_parser_reads_a_browsers_upload() -> None:
    edge = "b"
    body = (
        (
            f'--{edge}\r\nContent-Disposition: form-data; name="csrf"\r\n\r\ntok\r\n'
            f'--{edge}\r\nContent-Disposition: form-data; name="package"; '
            'filename="a.zip"\r\n\r\n'
        ).encode()
        + b"PK\x03\x04\r\n\x00\xff"
        + f"\r\n--{edge}--\r\n".encode()
    )
    got = su.form_parts(f"multipart/form-data; boundary={edge}", body)
    assert got["csrf"] == ("", b"tok")
    assert got["package"] == ("a.zip", b"PK\x03\x04\r\n\x00\xff")
    assert su.form_parts("application/x-www-form-urlencoded", b"csrf=x") == {}


def test_the_administrator_turns_voice_on_and_the_root_step_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    assert "<summary>Voice: off</summary>" in wiz.home("tok").decode()
    assert "Voice is on" in wiz.voice({"voice": "on"})
    assert asked == [{"voice": {"on": True, "atak": False}}]
    assert "ATAK voice is on" in wiz.voice({"voice": "atak-on"})
    assert asked[-1] == {"voice": {"on": True, "atak": True}}
    assert "not changed" in wiz.voice({"voice": "loud"})
    assert len(asked) == 2
    monkeypatch.setattr(su.subprocess, "run", lambda *a, **kw: None)
    su.request_apply(tmp_path / "staging")({"voice": {"on": True, "atak": False}})
    assert su.main(["apply", "--state", str(tmp_path), "--conf", str(conf)]) == 0
    assert su.ftx_voice.is_on(conf) and not su.ftx_voice.atak_on(conf)
    assert "<summary>Voice: on</summary>" in wiz.home("tok").decode()
    su.request_apply(tmp_path / "staging")({"voice": {"on": False, "atak": True}})
    assert su.main(["apply", "--state", str(tmp_path), "--conf", str(conf)]) == 1
    assert su.ftx_voice.is_on(conf)
