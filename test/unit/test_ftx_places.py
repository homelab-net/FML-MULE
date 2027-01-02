"""Places from the setup page to the phone files, and between nodes.

SIMULATED: fake sources, no nginx, no phone. The area is the synthetic Kansas
point and every name is invented.
"""

from __future__ import annotations

import functools
import http.client
import http.server
import io
import json
import re
import stat
import sys
import threading
import time
import types
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

FTX = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_places as pl  # noqa: E402
import ftx_points as fp  # noqa: E402
import ftx_setup as su  # noqa: E402

BOX = su.region_bbox(su.aor_bbox(38.03, -98.02))
AREA = [round(v, 5) for v in BOX]
OTHER = [round(v, 5) for v in su.region_bbox(su.aor_bbox(39.5, -98.02))]


def place(n: int = 1, name: str = "Example") -> fp.Place:
    """Return one invented place inside the area."""
    return fp.Place(f"x:{n}", name, 38.0, -98.0, "Example list")


def ask(
    found: dict[str, list],
    failed: dict[str, str] | None = None,
    area: list | None = None,
) -> dict[str, Any]:
    """Return the request a download with these results makes."""
    failed = failed or {}
    asked: list[dict] = []
    pl.Fetch(
        list(found | failed),
        tuple(area or AREA),  # type: ignore[arg-type]
        asked.append,
        lambda: False,
        lambda _k, _b, progress: (found, failed),
    ).run()
    return asked[0]["places"]


def states(listed: dict | None) -> dict[str, tuple]:
    """Return each kind's state and whether a file came with it."""
    assert listed is not None
    return {e["id"]: (e["state"], "file" in e) for e in listed["layers"]}


def files(folder: Path) -> set[str]:
    """Return the names in the set in use."""
    return {p.name for p in (folder / pl.CURRENT).iterdir()}


# --- installing ---------------------------------------------------------------


def test_a_set_is_installed_readable_and_packed_for_atak(tmp_path: Path) -> None:
    pl.install(
        ask({"hospitals": [place()], "fuel": [], "police": [place(2)]}), tmp_path
    )
    assert files(tmp_path) == {
        "1-hospitals.kml", "2-police.kml", "places.zip", "index.html", "set.json",
        "1-hospitals.zip", "2-police.zip",
    }  # fmt: skip
    current = tmp_path / pl.CURRENT
    for p in current.iterdir():
        assert stat.S_IMODE(p.stat().st_mode) == 0o644, p  # nginx is another user
    assert stat.S_IMODE(current.stat().st_mode) == 0o755
    with zipfile.ZipFile(current / "places.zip") as z:
        manifest = ET.fromstring(z.read("MANIFEST/manifest.xml"))  # noqa: S314
        listed = {c.get("zipEntry") for c in manifest.iter("Content")}
        assert listed == {"1-hospitals.kml", "2-police.kml"}
        assert listed == set(z.namelist()) - {"MANIFEST/manifest.xml"}
        for name in listed:
            assert z.read(str(name)) == (current / str(name)).read_bytes()
        named = {p.get("name") for p in manifest.iter("Parameter")}
        assert named == {"uid", "name"}


def test_an_update_rewrites_the_page_and_nothing_else(tmp_path: Path) -> None:
    assert not pl.refresh(tmp_path)  # a node without places
    pl.install(ask({"hospitals": [place()]}), tmp_path)
    at = tmp_path / pl.CURRENT
    before = {p.name: p.read_bytes() for p in at.iterdir()}
    assert not pl.refresh(tmp_path)
    (at / "index.html").write_text("the steps of an older version")
    assert pl.refresh(tmp_path)
    assert {p.name: p.read_bytes() for p in at.iterdir()} == before
    assert stat.S_IMODE((at / "index.html").stat().st_mode) == 0o644


def test_each_kind_is_a_package_of_markers_for_itak(tmp_path: Path) -> None:
    def read(name: str) -> tuple[dict, list[ET.Element]]:
        with zipfile.ZipFile(tmp_path / pl.CURRENT / name) as z:
            manifest = ET.fromstring(z.read("MANIFEST/manifest.xml"))  # noqa: S314
            top = manifest.findall("Configuration/Parameter")
            items = manifest.findall("Contents/Content")
            names = [str(c.get("zipEntry")) for c in items]
            assert {*names, "MANIFEST/manifest.xml"} == set(z.namelist())
            events = [ET.fromstring(z.read(n)) for n in names]  # noqa: S314
        assert [c.find("Parameter").get("value") for c in items] == [  # type: ignore[union-attr]
            e.get("uid") for e in events
        ]
        return {p.get("name"): p.get("value") for p in top}, events

    pl.install(ask({"hospitals": [place(1), place(2)], "police": [place()]}), tmp_path)
    about, events = read("1-hospitals.zip")
    assert about["name"] == "1 Hospitals"
    assert len({e.get("uid") for e in events}) == len(events) == 2
    for e, p in zip(events, (place(1), place(2)), strict=True):
        point, detail = e.find("point"), e.find("detail")
        assert point is not None and detail is not None
        assert float(point.get("lat", 0)) == pytest.approx(p.lat, abs=1e-6)
        assert float(point.get("lon", 0)) == pytest.approx(p.lon, abs=1e-6)
        assert detail.find("contact").get("callsign") == p.name  # type: ignore[union-attr]
        assert p.ident in str(detail.findtext("remarks"))
        assert detail.find("color").get("argb") == "-65536"  # type: ignore[union-attr]
        assert str(e.get("stale"))[:4] > str(e.get("start"))[:4]
    other, _ = read("2-police.zip")
    assert other["uid"] != about["uid"]
    # A later download holds the same markers, in the same package.
    pl.install(ask({"hospitals": [place(2)]}), tmp_path)
    again, (same,) = read("1-hospitals.zip")
    assert (again["uid"], same.get("uid")) == (about["uid"], events[1].get("uid"))
    assert (
        'href="1-hospitals.zip"' in (tmp_path / pl.CURRENT / "index.html").read_text()
    )


def test_the_page_offers_only_what_is_here_under_its_tier(tmp_path: Path) -> None:
    pl.install(
        ask({"hospitals": [place()], "fuel": []}, {"police": "timed out"}), tmp_path
    )
    text = (tmp_path / pl.CURRENT / "index.html").read_text()
    how, about = text.split("What is here, and from when")
    assert how.count("class=get") == 1 and "rgb(255,0,0)" in how
    assert fp.TIERS[1] in how and fp.TIERS[2] not in how
    assert "on your phone only, unless you send it" in how
    assert "Fuel stations</b>: none listed" in about
    assert "Police stations</b>: did not download" in about


def test_a_failed_kind_keeps_the_same_areas_older_copy_and_says_so(
    tmp_path: Path,
) -> None:
    first = ask({"hospitals": [place()], "police": [place(2)]})
    for e in first["layers"]:
        e["day"] = "2026-12-01"
    pl.install(first, tmp_path)
    listed = pl.install(
        ask({"police": [place(3)]}, {"hospitals": "timed out"}), tmp_path
    )
    assert states(listed) == {"police": ("ok", True), "hospitals": ("failed", True)}
    kept = next(e for e in listed["layers"] if e["id"] == "hospitals")
    assert (kept["day"], kept["why"]) == ("2026-12-01", "timed out")
    assert "x:1" in (tmp_path / pl.CURRENT / "1-hospitals.kml").read_text()
    text = (tmp_path / pl.CURRENT / "index.html").read_text()
    assert "the last download failed; 1 kept from 2026-12-01" in text


def test_a_backup_list_is_named_and_never_replaces_the_usual_one(
    tmp_path: Path,
) -> None:
    why = {"police": "timed out"}
    index = tmp_path / pl.CURRENT / "index.html"
    # With nothing here yet, the backup is used and says what it is.
    listed = pl.install(ask({"police": [place(1)]}, why), tmp_path)
    assert states(listed) == {"police": ("ok", True)}
    assert "a usual list did not answer" in index.read_text()
    # A newer backup replaces an older one.
    pl.install(ask({"police": [place(2)]}, why), tmp_path)
    assert "x:2" in (tmp_path / pl.CURRENT / "2-police.kml").read_text()
    # The usual list replaces it, and is then kept over a later backup.
    pl.install(ask({"police": [place(3)]}), tmp_path)
    assert "usual list" not in index.read_text()
    listed = pl.install(ask({"police": [place(4)]}, why), tmp_path)
    assert states(listed) == {"police": ("failed", True)}
    assert "x:3" in (tmp_path / pl.CURRENT / "2-police.kml").read_text()
    # For another area the backup is all there is.
    listed = pl.install(ask({"police": [place(5)]}, why, OTHER), tmp_path)
    assert states(listed) == {"police": ("ok", True)}


def test_a_new_area_with_every_source_failing_leaves_no_old_places(
    tmp_path: Path,
) -> None:
    pl.install(ask({"hospitals": [place()]}), tmp_path)
    listed = pl.install(ask({}, {"hospitals": "timed out"}, OTHER), tmp_path)
    assert states(listed) == {"hospitals": ("failed", False)}
    assert files(tmp_path) == {"index.html", "set.json"}
    assert "did not download; none here" in (
        tmp_path / pl.CURRENT / "index.html"
    ).read_text("utf-8")


def test_nothing_ticked_removes_everything(tmp_path: Path) -> None:
    pl.install(ask({"hospitals": [place()]}), tmp_path)
    assert pl.install(ask({}), tmp_path)["layers"] == []
    assert files(tmp_path) == {"index.html", "set.json"}


def test_a_power_cut_at_any_write_leaves_one_whole_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class PowerCutError(BaseException):
        pass

    real, replace = pl.publish_bytes, pl.os.replace
    cuts = 0
    for at in range(1, 20):
        folder = tmp_path / str(at)
        pl.install(ask({"hospitals": [place(1)]}), folder)
        before = files(folder)
        left = at

        def step() -> None:
            nonlocal left
            left -= 1
            if left == 0:
                raise PowerCutError

        def publish(path: Path, data: bytes, *, public: bool = False) -> None:
            step()
            real(path, data, public=public)

        def move(a: Path, b: Path) -> None:
            if Path(b).name == pl.CURRENT:
                step()
            replace(a, b)

        monkeypatch.setattr(pl, "publish_bytes", publish)
        monkeypatch.setattr(pl.os, "replace", move)
        new = ask({"police": [place(2)]}, area=OTHER)
        try:
            pl.install(new, folder)
        except PowerCutError:
            cuts += 1
            listed = pl.read_set(folder)
            assert listed is not None and listed["area"] == AREA
            assert files(folder) == before
        monkeypatch.setattr(pl, "publish_bytes", real)
        monkeypatch.setattr(pl.os, "replace", replace)
        # The next attempt finishes and clears what was left.
        pl.install(new, folder)
        assert states(pl.read_set(folder)) == {"police": ("ok", True)}
        assert len(list(folder.iterdir())) == 2
    assert cuts == 6  # the layer, its markers, the package, page, list and link


@pytest.mark.parametrize(
    "change",
    [
        {"area": [1, 2, 3]},
        {"files": {"hospitals": "<html/>"}},
        {"files": {}},
        {"layers": [{"id": "../../etc/passwd", "state": "none"}]},
        {"layers": [{"id": "hospitals", "state": "ok", "count": 1, "day": "<b>"}]},
        {"made": "soon"},
    ],
)
def test_a_request_that_is_not_a_set_changes_nothing(
    tmp_path: Path, change: dict
) -> None:
    pl.install(ask({"police": [place()]}), tmp_path)
    before = pl.read_set(tmp_path)
    with pytest.raises((pl.PlacesError, ET.ParseError)):
        pl.install(ask({"hospitals": [place()]}) | change, tmp_path)
    assert pl.read_set(tmp_path) == before


def test_too_much_is_refused_before_it_is_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pl, "MAX_BYTES", 1000)
    asked: list[dict] = []
    many = {"fuel": [place(n) for n in range(50)]}
    job = pl.Fetch(
        ["fuel"], BOX, asked.append, lambda: False, lambda *_a, **_k: (many, {})
    )
    job.run()
    assert not asked and "Tick fewer kinds" in job.state["error"]


def test_a_download_waits_for_other_root_steps_and_is_not_lost() -> None:
    asked: list[dict] = []
    waits = iter([True, True, True, False])
    slept: list[float] = []
    pl.Fetch(
        ["fuel"],
        BOX,
        asked.append,
        lambda: next(waits),
        lambda *_a, **_k: ({"fuel": [place()]}, {}),
        slept.append,
    ).run()
    assert len(asked) == 1 and len(slept) == 3


# --- copying between nodes ----------------------------------------------------


def served(folder: Path) -> Callable[..., io.BytesIO]:
    """Return an opener answering as the host's nginx does for its places."""

    def opener(url: str) -> io.BytesIO:
        path = folder / urllib.parse.urlparse(url).path.removeprefix("/points/")
        if not path.is_file():
            raise urllib.error.HTTPError(url, 404, "none", None, None)  # type: ignore[arg-type]
        return io.BytesIO(path.read_bytes())

    return opener


def copy(host: Path, node: Path) -> bool:
    """Copy the host's set to a node, installing it as root would."""
    asked: list[dict] = []
    got = pl.sync("http://host", asked.append, served(host), lambda: None, node)
    for req in asked:
        pl.install(json.loads(json.dumps(req))["places"], node)
    return got


def test_a_node_copies_the_hosts_set_once_and_makes_its_own_package(
    tmp_path: Path,
) -> None:
    host, node = tmp_path / "host", tmp_path / "node"
    pl.install(ask({"police": [place()]}, {"fuel": "timed out"}), host)
    assert copy(host, node) and pl.read_set(node) == pl.read_set(host)
    assert files(node) == files(host)
    assert not copy(host, node)


def test_a_takeover_by_an_older_or_empty_host_undoes_nothing(tmp_path: Path) -> None:
    host, standby, node = (tmp_path / n for n in ("host", "standby", "node"))
    pl.install(ask({"police": [place()]}), host)
    copy(host, standby)
    pl.install(ask({"fuel": [place(2)]}, area=OTHER), host)
    copy(host, node)
    assert not copy(standby, node) and not copy(tmp_path / "none", node)
    assert states(pl.read_set(node)) == {"fuel": ("ok", True)}
    # An older request that was already queued is dropped too.
    old = pl.read_set(standby)
    assert old is not None
    text = (standby / pl.CURRENT / "2-police.kml").read_text()
    pl.install(old | {"files": {"police": text}}, node)
    assert states(pl.read_set(node)) == {"fuel": ("ok", True)}


def test_a_copy_checks_the_path_and_the_checksum(tmp_path: Path) -> None:
    host, node = tmp_path / "host", tmp_path / "node"
    pl.install(ask({"police": [place()]}), host)
    asked: list[dict] = []

    def refuse() -> None:
        raise su.PathRefused("halow")

    with pytest.raises(su.PathRefused):
        pl.sync("http://host", asked.append, served(host), refuse, node)
    (host / pl.CURRENT / "2-police.kml").write_text("changed on the way")
    with pytest.raises(pl.PlacesError, match="checksum"):
        pl.sync("http://host", asked.append, served(host), lambda: None, node)
    assert not asked


def test_places_wait_for_a_known_path_then_may_cross_halow(tmp_path: Path) -> None:
    """Program Owner, 2026-12-22: HaLow may carry what is under 50 MB."""
    assert pl.MAX_BYTES < 50_000_000
    host, staging = tmp_path / "host", tmp_path / "st"
    staging.mkdir()
    pl.install(ask({"police": [place()]}), host)
    su.sync_places("http://host", staging, lambda: None, served(host), tmp_path / "n")
    assert not (staging / su.REQUEST).exists()
    assert "Places are copied only over" in (staging / pl.WAITING).read_text()
    assert not (staging / su.SYNC_WAITING).exists()  # the maps' own note
    su.sync_places(
        "http://host", staging, lambda: "halow", served(host), tmp_path / "n"
    )
    assert (staging / su.REQUEST).exists() and not (staging / pl.WAITING).exists()


def test_places_that_cannot_be_copied_do_not_stop_the_maps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    maps: list[str] = []
    monkeypatch.setattr(su, "sync", lambda base, *_a, **_k: maps.append(base))

    def down(*_a: object, **_k: object) -> None:
        raise OSError("the host is down")

    monkeypatch.setattr(pl, "sync", down)
    args = ["sync", "--from", "http://host", "--state", str(tmp_path)]
    assert su.main([*args, "--places", str(tmp_path / "p")]) == 0
    assert maps == ["http://host"]


# --- the root step and the setup page -----------------------------------------


def apply(tmp: Path) -> int:
    """Run the root step on what is waiting."""
    args = ["--conf", tmp / "conf", "--state", tmp, "--maps", tmp / "maps"]
    return su.main(["apply", *map(str, [*args, "--places", tmp / "places"])])


def test_the_root_step_leaves_the_maps_alone_and_reports_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_a: object, **_k: object) -> None:
        raise AssertionError("the map install ran")

    monkeypatch.setattr(su, "apply", never)
    monkeypatch.setattr(su.subprocess, "run", never)
    staging = tmp_path / "staging"
    su.request_apply(staging)({"places": ask({"police": [place()]})})
    assert apply(tmp_path) == 0 and not su.request_waiting(staging)
    assert states(pl.read_set(tmp_path / "places")) == {"police": ("ok", True)}
    su.request_apply(staging)({"places": {"area": "nowhere"}})
    assert apply(tmp_path) == 1 and not su.request_waiting(staging)
    assert "The places were not installed" in su.failed_steps(staging)[0]


def test_ticks_become_layers_on_the_page_and_on_a_second_node(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: form, download, root step, page, files, then another node."""

    def source(url: str, body: bytes | None, _part: object = None) -> bytes:
        if url in (*fp.OVERPASS, fp.CHAINS_LATEST, fp.OVERTURE_CATALOG):
            raise ConnectionResetError("reset")
        assert body is None
        s = next(s for x in fp.LAYERS for s in x.services if url.startswith(s.url))
        at = {"y": 38.0, "x": -98.0}
        has = {s.ident: "R1", s.name: f"Example {s.prefix}"}
        return json.dumps({"features": [{"attributes": has, "geometry": at}]}).encode()

    monkeypatch.setattr(
        su.ftx_places,
        "Fetch",
        functools.partial(
            pl.Fetch,
            gather=lambda kinds, box, progress: fp.gather(kinds, box, source, progress),
        ),
    )
    (tmp_path / "maps").mkdir()
    staging, folder = tmp_path / "staging", tmp_path / "places"
    wiz = su.Wizard(
        su.Gate(lambda pw: pw == "right"),
        su.tools_module(FTX.parents[1] / "tools"),
        staging,
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=lambda: None,  # type: ignore[arg-type, return-value]
        online=lambda: False,
        places=folder,
    )
    plan = wiz.make_plan({"position": "38.03, -98.02"}, "t").decode()
    assert plan.count("<input type=checkbox") == len(fp.LAYERS) + len(fp.TIERS) + 1
    # No kind is chosen for the administrator.
    assert "checked" not in plan.split("<h2>Sharper")[0]
    assert "OpenStreetMap" in plan  # who learns the area is said

    ticks = {"tier-2": "1", "kind-hospitals": "1"}
    assert "no internet" in wiz.start_places(ticks)
    wiz.online = lambda: True
    assert wiz.start_places(ticks) == "Places are downloading."
    until = time.monotonic() + 10
    while wiz.places_fetch.state["running"] and time.monotonic() < until:  # type: ignore[union-attr]
        time.sleep(0.01)
    assert "being installed" in wiz._places_html()
    assert apply(tmp_path) == 0

    want = {
        "hospitals": ("ok", True),
        "police": ("ok", True),
        "wastewater": ("ok", True),
        "schools": ("ok", True),
        "nursing-homes": ("ok", True),
        "prisons": ("ok", True),
        "water-plants": ("ok", True),
        "aid-hubs": ("failed", False),
        "hardware": ("failed", False),
        "boat-launches": ("failed", False),
    }
    assert states(pl.read_set(folder)) == want
    shown = wiz._places_html()
    assert "being installed" not in shown
    assert "Boat launches and marinas: did not download; none here (" in shown
    wiz.online = lambda: False  # online, the page samples real map tiles
    again = wiz.make_plan({"position": "38.03, -98.02"}, "t").decode()
    assert again.split("<h2>Sharper")[0].count(" checked") == len(
        want
    )  # so a re-run keeps them

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_a: object) -> None:
            pass

    www = tmp_path / "www"
    www.mkdir()
    (www / "points").symlink_to(folder)
    handler = functools.partial(Quiet, directory=str(www))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
        c.request("GET", "/points/current/")
        text = c.getresponse().read().decode()
        # The files; the menu's links are other pages' (ftx_look.MENU).
        for link in re.findall(r'href="([^"/][^"]*)"', text):
            c.request("GET", f"/points/current/{link}")
            r = c.getresponse()
            assert r.status == 200 and r.read()
        node = tmp_path / "node"
        su.sync_places(base, node / "staging", lambda: "wifi", folder=node / "places")
        assert apply(node) == 0
        srv.shutdown()
    assert states(pl.read_set(node / "places")) == want


def test_the_kinds_are_rows_with_the_text_beside_its_box(tmp_path: Path) -> None:
    """A long name wrapped under its box, and the last box touched the next heading."""
    wizard = types.SimpleNamespace(places=tmp_path)
    form = su.Wizard._kinds_html(wizard)
    assert form.startswith("<div class=ticks>") and form.endswith("</div>")
    boxes = form.count("<input type=checkbox")
    assert boxes == form.count("<label class=agree><input type=checkbox") > 25
    assert ".ticks+h2{margin-top" in su.page("x", "").decode()


# --- places with notes in ATAK and WinTAK (Program Owner, 2026-12-30) ----------


def _sections(folder: Path) -> dict[str, str]:
    """Return the places page's folded parts by their title."""
    text = (folder / pl.CURRENT / "index.html").read_text()
    parts = re.findall(r"<details><summary>(.*?)</summary>(.*?)</details>", text)
    return dict(parts)


def test_atak_and_wintak_get_places_with_notes_only_once_turned_on(
    tmp_path: Path,
) -> None:
    pl.install(ask({"hospitals": [place()], "police": [place(2)]}), tmp_path)
    off = _sections(tmp_path)
    # Off at first: ATAK takes every kind in one file, as layers, and no more.
    assert pl.read_set(tmp_path)["notes"] is False  # type: ignore[index]
    assert 'href="places.zip"' in off["Android, ATAK"]
    assert "1-hospitals.zip" not in off["Android, ATAK"]
    assert "Windows, WinTAK" not in off
    made = pl.read_set(tmp_path)["made"]  # type: ignore[index]
    pl.set_notes(True, tmp_path, clock=lambda: 0)
    on = _sections(tmp_path)
    for app in ("Android, ATAK", "Windows, WinTAK"):
        # The same packages of markers iTAK has, one for each kind.
        assert 'href="1-hospitals.zip"' in on[app] and 'href="2-police.zip"' in on[app]
        assert "Each kind is a package of its own" in on[app]
    assert on["iPhone, iTAK"] == off["iPhone, iTAK"]
    listed = pl.read_set(tmp_path)
    assert listed and listed["notes"] is True and listed["made"] > made
    # A new download keeps the choice; turning it off brings back the one file.
    pl.install(ask({"hospitals": [place()]}), tmp_path)
    assert pl.read_set(tmp_path)["notes"] is True  # type: ignore[index]
    pl.set_notes(False, tmp_path, clock=lambda: 0)
    assert 'href="places.zip"' in _sections(tmp_path)["Android, ATAK"]


def test_the_other_nodes_follow_the_switch(tmp_path: Path) -> None:
    host, node = tmp_path / "host", tmp_path / "node"
    pl.install(ask({"police": [place()]}), host)
    assert copy(host, node) and pl.read_set(node)["notes"] is False  # type: ignore[index]
    pl.set_notes(True, host, clock=lambda: 0)
    assert copy(host, node)
    assert pl.read_set(node)["notes"] is True  # type: ignore[index]
    assert 'href="2-police.zip"' in _sections(node)["Windows, WinTAK"]
    # Anything but true from a host is off.
    (host / pl.CURRENT / pl.LIST).write_text(
        json.dumps(pl.read_set(host) | {"notes": "yes", "made": 10**10})
    )
    assert copy(host, node) and pl.read_set(node)["notes"] is False  # type: ignore[index]


def test_a_note_on_a_place_stays_on_the_phone_until_its_author_sends_it(
    tmp_path: Path,
) -> None:
    """B-45: nothing in a marker sends it, or a note added to it, anywhere."""
    pl.install(ask({"hospitals": [place()]}), tmp_path)
    pl.set_notes(True, tmp_path, clock=lambda: 0)
    with zipfile.ZipFile(tmp_path / pl.CURRENT / "1-hospitals.zip") as z:
        manifest = ET.fromstring(z.read("MANIFEST/manifest.xml"))  # noqa: S314
        names = [str(c.get("zipEntry")) for c in manifest.iter("Content")]
        events = [ET.fromstring(z.read(n)) for n in names]  # noqa: S314
    params = {p.get("name") for p in manifest.iter("Parameter")}
    # No onReceive action: an import opens nothing and sends nothing on.
    assert params <= {"uid", "name"}
    for event in events:
        detail = event.find("detail")
        assert detail is not None
        # No addressee: a TAK app sends a point only when its user sends it.
        assert detail.find("marti") is None and detail.find("__group") is None
        assert event.get("type") == "b-m-p-s-m"  # a spot marker, not a message
    page = (tmp_path / pl.CURRENT / "index.html").read_text()
    assert "A note you add to a place is on your phone only, unless you send it" in page


def test_the_setup_page_switch_asks_root_and_says_what_it_did(tmp_path: Path) -> None:
    folder = tmp_path / "places"
    pl.install(ask({"police": [place()]}), folder)
    wiz = types.SimpleNamespace(
        places=folder,
        places_fetch=None,
        _places_notes_html=su.Wizard._places_notes_html,
    )
    shown = su.Wizard._places_html(wiz, "tok")  # type: ignore[arg-type]
    assert "action=places-notes" in shown and "<b>off</b>" in shown
    assert "name=set value=on" in shown and "Turn it on" in shown
    staging = tmp_path / "staging"
    su.request_apply(staging)({"places_notes": True})
    assert apply(tmp_path) == 0 and not su.request_waiting(staging)
    assert pl.read_set(folder)["notes"] is True  # type: ignore[index]
    assert "<b>on</b>" in su.Wizard._places_html(wiz, "tok")  # type: ignore[arg-type]
