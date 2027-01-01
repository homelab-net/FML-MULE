"""Tests for os/ftx-2027-iec/ftx_person.py: one person's connection file (B-36)."""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
_spec = importlib.util.spec_from_file_location("ftx_person", FTX / "ftx_person.py")
assert _spec is not None and _spec.loader is not None
person = importlib.util.module_from_spec(_spec)
sys.modules["ftx_person"] = person
_spec.loader.exec_module(person)


@pytest.fixture(autouse=True)
def _no_maps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the node no maps, whatever the machine running the tests holds."""
    monkeypatch.setattr(person, "MAP_SOURCES", tmp_path / "no-sources")


class Server:
    """OpenTAKServer's four calls, in memory."""

    def __init__(self, broken: str = "") -> None:
        """Hold another person's file from before."""
        self.files = {"bo_CONFIG_iTAK.zip": b"bo"}
        self.broken, self.hosts = broken, set()
        self.base, self.opener = "http://127.0.0.1:8081", self

    def open(self, request, timeout: float) -> object:  # noqa: ANN001
        """Answer one request."""
        path, method = request.full_url.removeprefix(self.base), request.get_method()
        self.hosts.add(request.get_header("Host"))
        if self.broken and self.broken in path:
            raise urllib.error.HTTPError(path, 500, "broken", None, None)  # type: ignore[arg-type]
        body: object = {}
        if method == "POST":
            name = json.loads(request.data)["username"]
            self.files |= {f"{name}{e}": e.encode() for e in person.APPS.values()}
        elif method == "DELETE":
            self.files = {n: d for n, d in self.files.items() if n != path[-len(n) :]}
        elif "download" in path:
            return io.BytesIO(self.files[path.partition("hash=")[2]])
        else:
            body = {"results": [{"filename": n, "hash": n} for n in self.files]}
        return io.BytesIO(json.dumps(body).encode())


def test_the_file_is_taken_and_not_left_for_others() -> None:
    server = Server()
    got = person.connection_files(server, "ann", "ots.ftx.lan")
    assert got == {"iphone": b"_CONFIG_iTAK.zip", "android": b"_CONFIG.zip"}
    assert list(server.files) == ["bo_CONFIG_iTAK.zip"]
    assert server.hosts == {"ots.ftx.lan"}  # it becomes the address in the file


def test_a_failed_download_still_clears_the_listing() -> None:
    server = Server(broken="download")
    with pytest.raises(person.PersonError, match="500"):
        person.connection_files(server, "ann", "ots.ftx.lan")
    assert list(server.files) == ["bo_CONFIG_iTAK.zip"]


def test_a_link_ends_by_time_by_use_and_by_a_newer_one() -> None:
    now = SimpleNamespace(t=0.0)
    links = person.Links(lambda: now.t)
    first = links.add("ann", {"iphone": b"1"})
    assert links.name(first) == "ann" and links.name("guess") is None
    assert links.take(first, "android") is None
    second = links.add("ann", {"iphone": b"2"})
    assert links.name(first) is None
    assert links.take(second, "iphone") == b"2"
    now.t = person.AFTER_DOWNLOAD_S - 1
    assert links.take(second, "iphone") == b"2"
    now.t += 2
    assert links.take(second, "iphone") is None and links.name(second) is None
    third = links.add("ann", {"iphone": b"3"})
    now.t += person.LINK_S
    assert links.name(third) is None


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_the_tak_certificate_suits_the_name_phones_are_given(tmp_path: Path) -> None:
    """BB-56."""
    ca, leaf = tmp_path / "ca", tmp_path / "ca/certs/opentakserver/opentakserver"
    leaf.parent.mkdir(parents=True)

    def run(*a: str, feed: str = "") -> str:
        return subprocess.run(  # noqa: S603
            a, check=True, capture_output=True, text=True, input=feed
        ).stdout

    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-days", "30", "-subj",
        "/CN=test CA", "-passout", "pass:secret", "-keyout",
        str(ca / "ca-do-not-share.key"), "-out", str(ca / "ca.pem"))  # fmt: skip
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-subj",
        "/C=WW/O=ZZ/CN=opentakserver", "-keyout", f"{leaf}.nopass.key", "-out",
        f"{leaf}.pem")  # fmt: skip
    key = run("openssl", "x509", "-in", f"{leaf}.pem", "-noout", "-pubkey")
    script = ["sh", str(FTX / "ftx-browser-tls.sh"), "tak", str(ca), "ots.ftx.lan"]
    run(*script, feed="secret\n")
    for name in ("ots.ftx.lan", "opentakserver"):
        run("openssl", "verify", "-CAfile", str(ca / "ca.pem"), "-verify_hostname",
            name, f"{leaf}.pem")  # fmt: skip
    text = run("openssl", "x509", "-in", f"{leaf}.pem", "-noout", "-subject", "-pubkey")
    assert key in text and "opentakserver" in text
    assert Path(f"{leaf}.pem").read_text().count("BEGIN CERTIFICATE") == 2
    done = Path(f"{leaf}.pem").read_bytes()
    run(*script)  # a second install needs no password and changes nothing
    assert Path(f"{leaf}.pem").read_bytes() == done


# OpenTAKServer 1.8.4's ATAK file (certificate_authority.generate_zip): an
# outer package listing one inner package, which lists the settings and the two
# certificates. The folder names are the fixed ones generate_zip uses; the
# certificate bytes are made up.
OUTER, INNER = "80b828699e074a239066d454a76284eb", "5c2bfcae3d98c9f4d262172df99ebac5"


def _zip(entries: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return out.getvalue()


def _contents(manifest: bytes) -> list[str]:
    root = ET.fromstring(manifest)  # noqa: S314 (built by this test)
    return [c.get("zipEntry") for c in root.iter("Content")]


def _manifest(*entries: str) -> bytes:
    rows = "".join(f'<Content ignore="false" zipEntry="{e}"/>' for e in entries)
    return (
        '<MissionPackageManifest version="2"><Configuration>'
        '<Parameter name="uid" value="u"/></Configuration>'
        f"<Contents>{rows}</Contents></MissionPackageManifest>"
    ).encode()


def ots_android_file(name: str = "ann", settings: bytes = b"<preferences/>") -> bytes:
    inner = {
        f"{INNER}/preference.pref": settings,
        f"{INNER}/truststore-root.p12": b"made-up authority",
        f"{INNER}/{name}.p12": b"made-up certificate",
    }
    inner[person.MANIFEST] = _manifest(*inner)
    packed = f"{OUTER}/{name}.zip"
    return _zip({packed: _zip(inner), person.MANIFEST: _manifest(packed)})


def _open(package: bytes) -> tuple[zipfile.ZipFile, zipfile.ZipFile]:
    outer = zipfile.ZipFile(io.BytesIO(package))
    return outer, zipfile.ZipFile(io.BytesIO(outer.read(f"{OUTER}/ann.zip")))


def test_the_android_file_carries_the_node_s_map_sources() -> None:
    sources = {"aor-imagery": b"<customMapSource>1</customMapSource>",
               "aor-topo": b"<customMapSource>2</customMapSource>"}  # fmt: skip
    before_outer, before_inner = _open(ots_android_file())
    outer, inner = _open(person.for_atak(ots_android_file(), "ann", sources))
    assert outer.read(person.MANIFEST) == before_outer.read(person.MANIFEST)
    for map_id, data in sources.items():
        assert inner.read(f"{INNER}/{map_id}.xml") == data
    listed = _contents(inner.read(person.MANIFEST))
    assert listed == _contents(before_inner.read(person.MANIFEST)) + [
        f"{INNER}/{m}.xml" for m in sorted(sources)
    ]
    assert set(listed) == set(inner.namelist()) - {person.MANIFEST}
    for kept in before_inner.namelist():  # the certificates as made
        if kept.endswith(".p12"):
            assert inner.read(kept) == before_inner.read(kept)


@pytest.mark.parametrize(
    "package",
    [b"not a zip", _zip({"MANIFEST/manifest.xml": b"<x/>"}),
     _zip({f"{OUTER}/a.zip": _zip({"a.p12": b"k"}), f"{OUTER}/b.zip": b""})],
    # A zip holds the time, so names made from it differ between parallel workers.
    ids=["not a zip", "no inner package", "two inner packages"],
)  # fmt: skip
def test_a_file_laid_out_otherwise_is_refused(package: bytes) -> None:
    with pytest.raises(person.PersonError):
        person.for_atak(package, "ann", {"aor-topo": b"<customMapSource/>"})


def test_a_windows_computer_is_shown_wintak_first() -> None:
    """It keeps its own callsign on import, so the page says where to set it."""
    page = person.steps("t0k", "ann", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
    first, folded = page.split("<details>", 1)
    assert "WinTAK" in first and 'href="t0k/android.zip"' in first
    assert "My Callsign" in first and "<b>ann</b>" in first
    assert "ATAK ready" not in first and "iPhone" not in first
    assert "Get ATAK ready" in folded and "iphone.zip" in folded


@pytest.mark.parametrize("agent", ["iPhone", "Android", "Macintosh", ""])
def test_every_other_device_can_still_find_the_computer_steps(agent: str) -> None:
    page = person.steps("t0k", "ann", agent)
    assert "Import Manager" in page.split("<details>", 1)[1]


def test_the_android_file_names_the_person() -> None:
    """BB-98: ATAK kept the name it picked itself, and the map showed a stranger."""
    names = {"class": "class java.lang.String"}
    for settings in (
        b"<preferences/>",
        b"<?xml version='1.0' standalone='yes'?>\n<preferences>"
        b'<preference version="1" name="cot_streams"><entry key="count">1</entry>'
        b'</preference><preference version="1" name="com.atakmap.app_preferences">'
        b'<entry key="repoStartupSync">true</entry></preference></preferences>',
    ):
        made = ots_android_file(settings=settings)
        _, inner = _open(person.for_atak(made, "ann", {}))
        root = ET.fromstring(inner.read(f"{INNER}/preference.pref"))  # noqa: S314
        groups = root.findall("preference[@name='com.atakmap.app_preferences']")
        assert len(groups) == 1
        entry = groups[0].find("entry[@key='locationCallsign']")
        assert entry is not None and entry.text == "ann"
        assert entry.attrib == names | {"key": "locationCallsign"}
        for other in ET.fromstring(settings).iter("entry"):  # noqa: S314
            kept = root.find(f".//entry[@key='{other.get('key')}']")
            assert kept is not None and kept.text == other.text


def test_only_the_android_file_gets_the_maps_and_a_bad_one_still_connects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "aor-topo.xml").write_bytes(b"<customMapSource/>")
    (sources / "-odd.xml").write_bytes(b"<customMapSource/>")  # not a map id
    (sources / "notes.txt").write_bytes(b"not a source")
    monkeypatch.setattr(person, "MAP_SOURCES", sources)
    assert person.map_sources() == {"aor-topo": b"<customMapSource/>"}
    server, real = Server(), ots_android_file()
    original_open = server.open

    def serve_real(request, timeout: float) -> object:  # noqa: ANN001
        if "download" in request.full_url and request.full_url.endswith("_CONFIG.zip"):
            return io.BytesIO(real)
        return original_open(request, timeout)

    server.open = serve_real  # type: ignore[method-assign]
    got = person.connection_files(server, "ann", "ots.ftx.lan")
    assert got["iphone"] == person.APPS["iphone"].encode()
    assert f"{INNER}/aor-topo.xml" in _open(got["android"])[1].namelist()
    broken = person.connection_files(Server(), "ann", "ots.ftx.lan")
    assert broken["android"] == person.APPS["android"].encode()  # handed over as made
    assert "no callsign or maps" in capsys.readouterr().err


class PagedServer(Server):
    """OpenTAKServer 1.8.4's listing: filters, pages, oldest first.

    blueprints/ots_api/data_package_api.py data_packages(): search() on
    filename, hash and others ("query.where(getattr(model, field) == arg)"),
    then api.paginate(): "page" (default 1) and "per_page" (default 10),
    answering "results", "total_pages", "current_page", "per_page" and
    "total". No ORDER BY unless asked, so here the oldest come first.
    """

    def __init__(self, old: int, filters: bool = True) -> None:
        """Hold old packages of other people, listed before any new one."""
        super().__init__()
        self.files = {f"mission{i}.zip": b"x" for i in range(old)} | self.files
        self.filters = filters

    def open(self, request, timeout: float) -> object:  # noqa: ANN001
        """Answer a listing as OpenTAKServer does; the rest as Server does."""
        url = urllib.parse.urlsplit(request.full_url)
        if request.get_method() != "GET" or "download" in url.path:
            return super().open(request, timeout)
        q = dict(urllib.parse.parse_qsl(url.query))
        page, per = int(q.get("page", 1)), int(q.get("per_page", 10))
        names = list(self.files)
        if self.filters and "filename" in q:
            names = [n for n in names if n == q["filename"]]
        pages = max(1, -(-len(names) // per))
        if page > pages and page != 1:
            raise urllib.error.HTTPError(request.full_url, 404, "", None, None)  # type: ignore[arg-type]
        rows = names[(page - 1) * per : page * per]
        body = {
            "results": [{"filename": n, "hash": n} for n in rows],
            "total_pages": pages,
            "current_page": page,
            "per_page": per,
            "total": len(names),
        }
        return io.BytesIO(json.dumps(body).encode())


#: More old packages than one listing page holds, at any page size used.
MANY = 2500


@pytest.mark.parametrize("filters", [True, False])
def test_a_new_file_past_the_first_page_is_found_and_taken_back(
    filters: bool,
) -> None:
    """Finding 2 (BB-55): it stayed listed for every signed-in user."""
    server = PagedServer(MANY, filters)
    got = person.connection_files(server, "ann", "ots.ftx.lan")
    assert set(got) == set(person.APPS)
    assert not [n for n in server.files if n.startswith("ann")]
    assert len(server.files) == MANY + 1  # nobody else's file was touched


def test_a_file_never_found_is_still_looked_for_on_every_page() -> None:
    server = PagedServer(MANY, filters=False)
    server.broken = "download"
    with pytest.raises(person.PersonError):
        person.connection_files(server, "ann", "ots.ftx.lan")
    assert not [n for n in server.files if n.startswith("ann")]


def test_the_page_says_truly_how_long_the_map_password_is_shown() -> None:
    """Finding 11: it said "not shown again", and a reload showed it again.

    The link that shows it also hands over the person's identity file, so it
    is shown for as long as the link lasts (a phone reloads a page it left
    for the TAK app) and the page now says so.
    """
    now = SimpleNamespace(t=0.0)
    links = person.Links(lambda: now.t)
    token = links.add("ann", {"iphone": b"1"}, "example-map-pass")
    first = person.steps(token, "ann", password=links.note(token))
    again = person.steps(token, "ann", password=links.note(token))
    assert "example-map-pass" in first and "example-map-pass" in again
    assert "not shown again" not in first  # the old, untrue promise
    now.t += person.LINK_S
    assert links.note(token) == ""


def test_the_steps_page_checks_the_connection_live() -> None:
    page = person.steps("tok", "ann", "iPhone")
    assert 'src="/phone-check.js"' in page and "id=phone-check" in page
    assert "Upload\nServer Package" in page and "Connect ATAK" in page
    assert "Local Network" in page
    # Without JavaScript the page still says how to tell.
    assert "your own position shows on the map" in page.replace("\n", " ")


MAPS = [("aor-topo", "Topographic"), ("aor-imagery", "Satellite")]
AGENTS = {
    "iphone": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)",
    "android": "Mozilla/5.0 (Linux; Android 16)",
    "computer": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "": "Mozilla/5.0 (X11; Linux x86_64)",
}


def _sections(page: str) -> list[str]:
    return [p.split(">", 1)[0] for p in page.split('<section class="card step"')[1:]]


@pytest.mark.parametrize("kind", AGENTS)
def test_the_page_after_joining_is_one_path_of_four_steps(kind: str) -> None:
    """Part 2: connect, the node's map, layers, check, on every device, in order."""
    page = person.steps("tok", "ann", AGENTS[kind], maps=MAPS, layers=True)
    found = _sections(page)
    assert [s.split("data-step=")[1].split()[0] for s in found] == [
        "connect",
        "map",
        "layers",
        "check",
    ]
    # The node marks what it can see; the person marks the rest, or skips it.
    assert "data-seen=tak" in found[0] and "data-seen=map" in found[1]
    assert "data-seen=layers" in found[2] and "data-seen" not in found[3]
    assert page.count("data-mark=skip") == 4
    assert "id=path-done" in page and 'src="/phone-check.js"' in page
    assert 'data-path="ann"' in page


def test_each_app_is_shown_its_own_map_and_layer_steps() -> None:
    iphone = person.steps("tok", "ann", AGENTS["iphone"], maps=MAPS, layers=True)
    # Satellite first, a file for each map, and iTAK's own menu names.
    assert iphone.index("Get Satellite") < iphone.index("Get Topographic")
    assert 'href="/sources/aor-imagery.xml"' in iphone and "Add Map Source" in iphone
    assert "Add Mission Package" in iphone
    assert 'href="http://go.ftx.lan/points/current/"' in iphone
    android = person.steps("tok", "ann", AGENTS["android"], maps=MAPS, layers=True)
    assert "Mobile" in android and "/sources/" not in android
    assert 'href="http://go.ftx.lan/points/current/places.zip"' in android
    computer = person.steps("tok", "ann", AGENTS["computer"], maps=MAPS, layers=True)
    assert computer.count("Not yet tried on WinTAK") == 2
    assert "places.zip" in computer
    other = person.steps("tok", "ann", AGENTS[""], maps=MAPS, layers=True)
    assert all(app in other for app in ("<h3>iPhone</h3>", "<h3>WinTAK</h3>"))


def test_a_node_with_no_map_or_layers_says_there_is_nothing_to_do() -> None:
    page = person.steps("tok", "ann", AGENTS["iphone"], maps=[], layers=False)
    found = _sections(page)
    assert "data-none" in found[1] and "data-none" in found[2]
    assert "no map yet" in page and "no layers yet" in page
    assert "data-none" not in found[0] and "data-none" not in found[3]


def test_the_maps_are_read_from_the_node_by_their_titles(tmp_path: Path) -> None:
    folder = tmp_path / "sources"
    folder.mkdir()
    (folder / "aor-topo.xml").write_text(
        "<customMapSource><name>Topographic</name></customMapSource>"
    )
    (folder / "aor-imagery.xml").write_text("not xml")
    assert person.map_titles(person.map_sources(folder)) == [
        ("aor-imagery", "aor-imagery"),  # unreadable: still offered, by its id
        ("aor-topo", "Topographic"),
    ]


def _step_bodies(page: str) -> list[str]:
    """Each step's whole section, its tag and what it holds."""
    parts = page.split('<section class="card step"')[1:]
    return [p.split("</section>", 1)[0] for p in parts]


OWN = {
    "name": "Exercise <overlays>",
    "href": "/setup/own-package/ab.zip",
    "size_mb": 1.5,
}


@pytest.mark.parametrize("kind", ["iphone", "android", "computer", ""])
def test_step_3_offers_the_administrators_own_package(kind: str) -> None:
    """The administrator's package is in step 3, Layers, for every app (Part 4 hook)."""
    page = person.steps("tok", "ann", AGENTS[kind], maps=MAPS, layers=True, own=OWN)
    layers = _step_bodies(page)[2]
    assert "Exercise &lt;overlays&gt;" in layers and "1.5 MB" in layers
    assert 'href="/setup/own-package/ab.zip"' in layers
    assert "Exercise" not in "".join(_step_bodies(page)[i] for i in (0, 1, 3))
    # Only the package: step 3 is still a step, not "nothing to do".
    alone = _step_bodies(person.steps("tok", "ann", AGENTS[kind], maps=[], own=OWN,
                                   layers=False))[2]  # fmt: skip
    assert "data-none" not in alone and "no layers yet" not in alone
    assert 'href="/setup/own-package/ab.zip"' in alone


def test_the_join_page_offers_the_administrators_own_package() -> None:
    page = person.joined("ann", None, AGENTS["android"], maps=MAPS, layers=False,
                         own=OWN)  # fmt: skip
    assert 'href="/setup/own-package/ab.zip"' in _step_bodies(page)[2]
    none = person.joined("ann", None, AGENTS["android"], maps=MAPS, layers=False)
    assert "data-none" in _step_bodies(none)[2]
