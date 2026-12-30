"""Tests for one live camera at a time (os/ftx-2027-iec/ftx_video.py, B-51)."""

from __future__ import annotations

import http.client
import importlib.util
import json
import re
import sys
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_recordings as rec  # noqa: E402
import ftx_replica  # noqa: E402
import ftx_video as v  # noqa: E402
import ftx_where as w  # noqa: E402


def load(name: str) -> ModuleType:
    """Import a file whose name is not a module name."""
    spec = importlib.util.spec_from_file_location(name, FTX / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


listing = load("patch-ots-video")


class Clock:
    """Time the test moves."""

    now = 1000.0

    def __call__(self) -> float:
        """Say what time it is."""
        return self.now


class Media:
    """Stands in for MediaMTX: its process and what it answers."""

    def __init__(self) -> None:
        """Start with nothing asked and nothing received."""
        self.calls: list[tuple[int, str, str]] = []
        self.received = 0
        self.readers: list[dict[str, str]] = []
        self.offer_status = 201
        self.alive = True
        self.sessions = 0
        self.headers: dict[str, str] = {}
        #: What each change to the path's settings asked (ftx_recordings.py).
        self.bodies: list[bytes] = []
        self.patch_status = 200

    def __call__(
        self, port: int, method: str, path: str, body: bytes = b"", **headers: str
    ) -> tuple[int, bytes, str]:
        """Answer as MediaMTX does."""
        self.calls.append((port, method, path))
        self.headers = headers
        if port == v.API and method == "PATCH":
            self.bodies.append(body)
            return self.patch_status, b"{}", ""
        if port == v.API:
            return (
                200,
                json.dumps(
                    {"bytesReceived": self.received, "readers": self.readers}
                ).encode(),
                "",
            )
        if method == "POST":
            self.sessions += 1
            return self.offer_status, b"answer", f"{path}/s{self.sessions}"
        return 200, b"piece", ""

    def start(self, _command: list[str]) -> SimpleNamespace:
        """Pretend to run it."""
        return SimpleNamespace(
            poll=lambda: None if self.alive else 1,
            terminate=lambda: None,
            wait=lambda _s: 0,
            kill=lambda: None,
        )


@pytest.fixture(autouse=True)
def _installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """MediaMTX is on this node, unless a test says otherwise."""
    monkeypatch.setattr(v, "MEDIAMTX", sys.executable)


@pytest.fixture
def media() -> Media:
    """One MediaMTX."""
    return Media()


@pytest.fixture
def slow() -> set[str]:
    """Addresses whose link is too slow."""
    return set()


@pytest.fixture
def video(tmp_path: Path, media: Media, slow: set[str]) -> v.Video:
    """Video switched on, on a TAK host."""
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    v.write(tmp_path, True)
    out = v.Video(
        tmp_path,
        tmp_path / "run",
        media,
        lambda a: a not in slow,
        media.start,
        rec.Store(tmp_path / "store"),
        free=lambda _p: 10**12,
    )
    out.stage.clock = Clock()
    out.tick()
    return out


def pass_time(video: v.Video, seconds: float) -> None:
    """Move the clock."""
    video.stage.clock.now += seconds  # type: ignore[attr-defined]


def test_the_first_person_gets_the_place_and_the_next_is_told_who(
    video: v.Video, media: Media
) -> None:
    assert video.share("ann", "10.77.1.1", b"offer") == b"answer"
    with pytest.raises(v.RefusedError, match="ann is sharing now"):
        video.share("bob", "10.77.1.2", b"offer")
    # Bob was refused before MediaMTX heard of him.
    assert [c for c in media.calls if c[1] == "POST"] == [
        (v.WHIP, "POST", "/live/whip")
    ]
    assert video.page("bob", "10.77.1.2")["who"] == "ann"
    assert video.page("ann", "10.77.1.1")["mine"] is True


def test_two_people_starting_at_once_give_one_camera(video: v.Video) -> None:
    got: list[str] = []

    def one(name: str) -> None:
        try:
            video.share(name, "10.77.1.1", b"offer")
            got.append(name)
        except v.RefusedError:
            pass

    threads = [threading.Thread(target=one, args=(f"p{i}",)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 1 and video.stage.turn and video.stage.turn.who == got[0]


def test_the_same_person_starting_again_replaces_their_own_camera(
    video: v.Video, media: Media
) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    video.share("ann", "10.77.1.1", b"offer")
    assert (v.WHIP, "DELETE", "/live/whip/s1") in media.calls
    assert video.stage.turn and video.stage.turn.session == "/live/whip/s2"


def test_no_video_for_30_seconds_frees_the_place(video: v.Video, media: Media) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    for seconds in (20, 20, 20):
        media.received += 1000
        pass_time(video, seconds)
        video.tick()
    assert video.stage.turn  # still sending
    pass_time(video, v.SILENT_S + 1)
    video.tick()
    assert video.stage.turn is None
    assert (v.WHIP, "DELETE", "/live/whip/s1") in media.calls
    assert "stopped arriving" in video.page("ann", "10.77.1.1")["ended"]
    assert video.page("bob", "10.77.1.2")["ended"] == ""
    video.share("bob", "10.77.1.2", b"offer")


def test_a_turn_is_15_minutes_unless_they_keep_sharing(
    video: v.Video, media: Media
) -> None:
    video.share("ann", "10.77.1.1", b"offer")

    def wait(seconds: float) -> None:
        media.received += 1
        pass_time(video, seconds)
        media.received += 1
        video.stage.heard(media.received)
        video.tick()

    wait(v.TURN_S - 5)
    with pytest.raises(v.RefusedError, match="not sharing"):
        video.stage.keep("bob")
    video.stage.keep("ann")
    wait(v.TURN_S - 5)
    assert video.stage.turn
    wait(10)
    assert video.stage.turn is None
    assert "15 minutes" in video.page("ann", "10.77.1.1")["ended"]


def test_at_most_8_watch_and_one_who_left_makes_room(video: v.Video) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    for i in range(v.WATCH_MAX):
        assert video.piece("index.m3u8", f"10.77.1.{i + 10}") == b"piece"
        video.piece("live_seg1.ts", f"10.77.1.{i + 10}")  # the same person
    assert video.page("ann", "10.77.1.1")["watching"] == v.WATCH_MAX
    with pytest.raises(v.RefusedError, match="most at once"):
        video.piece("index.m3u8", "10.77.1.99")
    with pytest.raises(v.RefusedError, match="most at once"):
        video.watch("10.77.1.99", b"offer")
    pass_time(video, v.GONE_S + 1)
    video.piece("index.m3u8", "10.77.1.99")


def test_browsers_and_tak_apps_share_the_same_limit(
    video: v.Video, media: Media
) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    for _ in range(v.WATCH_MAX):
        video.watch("10.77.1.5", b"offer")
    with pytest.raises(v.RefusedError):
        video.piece("index.m3u8", "10.77.1.6")
    # MediaMTX's own count follows; its HLS maker is a reader but not a person.
    media.readers = [{"type": "webRTCSession"}, {"type": "hlsMuxer"}]
    video.tick()
    assert video.stage.watching() == 1


def test_a_slow_link_refuses_video_and_ends_one_that_runs(
    video: v.Video, slow: set[str]
) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    slow.add("10.77.1.2")
    for ask in (
        lambda: video.watch("10.77.1.2", b"offer"),
        lambda: video.piece("index.m3u8", "10.77.1.2"),
    ):
        with pytest.raises(v.RefusedError, match="too slow"):
            ask()
    assert "too slow" in video.page("bob", "10.77.1.2")["slow"]
    slow.add("10.77.1.1")
    video.tick()
    assert video.stage.turn is None


def test_nobody_shares_and_nothing_to_watch(video: v.Video) -> None:
    with pytest.raises(v.RefusedError, match="Nobody"):
        video.watch("10.77.1.1", b"offer")
    with pytest.raises(v.RefusedError, match="Nobody"):
        video.piece("index.m3u8", "10.77.1.1")


@pytest.mark.parametrize("setting", ['{"on": false}', "", None, "[]", '{"on": 1.5}'])
def test_off_until_the_administrator_turns_it_on(
    tmp_path: Path, media: Media, setting: str | None
) -> None:
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    if setting is not None:
        (tmp_path / v.FILE).write_text(setting)
    video = v.Video(tmp_path, tmp_path / "run", media, lambda _a: True, media.start)
    video.tick()
    assert video.media is None and not video.page("ann", "x")["on"]
    with pytest.raises(v.RefusedError, match="off"):
        video.share("ann", "10.77.1.1", b"offer")


def test_only_the_tak_host_offers_video(tmp_path: Path, media: Media) -> None:
    (tmp_path / "node.json").write_text('{"role": "access"}')
    v.write(tmp_path, True)
    video = v.Video(tmp_path, tmp_path / "run", media, lambda _a: True, media.start)
    video.tick()
    assert video.media is None
    (tmp_path / "node.json").write_text('{"role": "authority"}')  # a takeover
    video.tick()
    assert video.media is not None
    # The replacement host was given the administrator's choice.
    assert v.FILE in ftx_replica.CONF_FILES


def test_turning_it_off_and_a_crash_both_end_the_turn(
    video: v.Video, media: Media
) -> None:
    video.share("ann", "10.77.1.1", b"offer")
    media.alive = False
    video.tick()
    assert "restarted" in video.page("ann", "10.77.1.1")["ended"]
    media.alive = True
    video.share("ann", "10.77.1.1", b"offer")
    v.write(video.conf, False)
    video.tick()
    assert video.media is None and video.stage.turn is None


def test_a_refused_offer_leaves_the_place_free(video: v.Video, media: Media) -> None:
    media.offer_status = 400
    with pytest.raises(v.RefusedError, match="did not take"):
        video.share("ann", "10.77.1.1", b"offer")
    assert video.stage.turn is None


def test_mediamtx_listens_here_only_and_records_nothing_at_first(
    tmp_path: Path,
) -> None:
    config = json.loads(v.media_config("s3cret", tmp_path))
    listens = {k: a for k, a in config.items() if k.endswith("Address")}
    assert {k for k, a in listens.items() if not a.startswith("127.0.0.1:")} == {
        "webrtcLocalUDPAddress"
    }
    assert not any(config[k] for k in ("rtsp", "rtmp", "srt", "moq"))
    live = config["paths"]["live"]
    assert live["overridePublisher"] is False
    # Recording is turned on for one turn at a time, never by the file.
    assert live["record"] is False and "pathDefaults" not in config
    # MediaMTX deletes after 1d unless told; the exercise record is kept 30 days.
    assert live["recordDeleteAfter"] == "0s"
    assert live["recordPath"] == f"{tmp_path}/%path/%s-%f"
    assert live["recordFormat"] == "fmp4" and live["recordPartDuration"] == "1s"


def test_the_settings_file_is_private(video: v.Video) -> None:
    if sys.platform != "win32":
        assert (video.run / "mediamtx.yml").stat().st_mode & 0o077 == 0


@pytest.fixture
def server(video: v.Video) -> Iterator[int]:
    """Run the real web server around it."""
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), v.make_handler(video))
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    yield http_server.server_address[1]
    http_server.shutdown()
    http_server.server_close()


def call(
    port: int, method: str, path: str, who: str = "ann", site: str = "same-origin"
) -> tuple[int, Any]:
    """Ask as nginx passes it on."""
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"X-Real-IP": "10.77.1.1", "Sec-Fetch-Site": site}
    if who:
        headers["X-FTX-Who"] = who
    link.request(method, path, b"offer" if method == "POST" else None, headers)
    reply = link.getresponse()
    body = reply.read()
    link.close()
    json_like = reply.headers["Content-Type"] == "application/json"
    return reply.status, json.loads(body) if json_like else body


def test_the_web_side_needs_a_name_and_our_own_page(server: int) -> None:
    assert call(server, "GET", "/video/state", who="")[0] == 404
    assert call(server, "POST", "/video/share", who="")[0] == 403
    assert call(server, "POST", "/video/share", who="a b")[0] == 403
    assert call(server, "POST", "/video/share", site="cross-site")[0] == 403
    assert call(server, "POST", "/video/share") == (201, b"answer")
    status, said = call(server, "POST", "/video/share", who="bob")
    assert status == 409 and "ann is sharing" in said["why"]
    # Only the person who shares can stop it from the map.
    assert call(server, "POST", "/video/stop", who="bob")[1]["live"] is True
    assert call(server, "POST", "/video/keep", who="bob")[0] == 409
    assert call(server, "POST", "/video/keep")[1]["left"] == v.TURN_S
    assert call(server, "POST", "/video/stop")[1]["live"] is False


def test_tak_apps_get_the_pieces_and_nothing_else(server: int, media: Media) -> None:
    call(server, "POST", "/video/share")
    assert call(server, "GET", "/live/index.m3u8", who="") == (200, b"piece")
    assert media.headers["Authorization"].startswith("Bearer ")
    for bad in ("/live/../config", "/live/", "/live/x.txt", "/live/a/b.ts"):
        assert call(server, "GET", bad, who="")[0] == 404


def test_the_administrator_can_stop_it(server: int, video: v.Video) -> None:
    call(server, "POST", "/video/share")
    assert call(server, "GET", "/admin/state", who="")[1]["who"] == "ann"
    call(server, "POST", "/admin/stop", who="", site="")
    assert video.stage.turn is None
    assert "administrator" in video.page("ann", "10.77.1.1")["ended"]


def test_nginx_never_passes_the_administrators_addresses_on() -> None:
    for name in ("nginx-ots.conf", "nginx-portal.conf"):
        conf = (FTX / "templates" / name).read_text("utf-8")
        blocks = re.findall(r"location ([^{]+)\{([^}]*:8094[^}]*)\}", conf)
        assert len(blocks) == 1
        where, block = blocks[0]
        assert "admin" not in where and "X-Real-IP $$remote_addr" in block
    # The name comes from OpenTAKServer, never from the browser.
    ots = (FTX / "templates" / "nginx-ots.conf").read_text("utf-8")
    assert "proxy_set_header X-FTX-Who $$ftx_who;" in ots
    assert "auth_request /ftx-who;" in ots


def test_the_setup_card_says_the_state_in_words(tmp_path: Path) -> None:
    assert "Live video: off" in v.card(tmp_path, "t", lambda: "ann")
    v.write(tmp_path, True)
    assert "Live video: on<" in v.card(tmp_path, "t", lambda: "")
    page = v.card(tmp_path, "t", lambda: "ann")
    assert "on, ann is sharing" in page and "Stop ann's camera" in page
    with pytest.raises(ValueError):
        v.write(tmp_path, "yes")


# --- which phones have a fast link (ftx_where.py) ------------------------------


def node(
    name: str, link: str | None, *phones: tuple[str, int, float]
) -> dict[str, Any]:
    """One node's own list."""
    return {"node": name, "id": name, "phones": list(phones), "link": link}


MACS = {"aa": ["10.77.1.1"], "bb": ["10.77.1.2"], "cc": ["10.77.1.3"]}


def links(tmp_path: Path, *others: dict[str, Any], expected: int = 1) -> Path:
    """Write the host's list."""
    path = tmp_path / "links.json"
    own = node("m1", None, ("aa", -40, 1.0), ("cc", -80, 60.0))
    w.write(path, w.by_link(own, list(others), MACS, expected))
    return path


@pytest.mark.parametrize(
    ("link", "there", "unknown"),
    [("wifi", True, True), ("cable", True, True), ("halow", False, False),
     (None, False, False)],
)  # fmt: skip
def test_video_goes_where_the_link_is_fast(
    tmp_path: Path, link: str | None, there: bool, unknown: bool
) -> None:
    path = links(tmp_path, node("m2", link, ("bb", -50, 1.0), ("cc", -50, 2.0)))
    assert v.fast("10.77.1.1", path)  # on the host's own Wi-Fi
    assert v.fast("10.77.1.2", path) is there
    assert v.fast("10.77.1.3", path) is there  # walked over: heard there last
    assert v.fast("10.77.1.9", path) is unknown


def test_a_silent_node_or_an_old_list_is_not_fast(tmp_path: Path) -> None:
    path = links(tmp_path, expected=1)
    assert v.fast("10.77.1.1", path) and not v.fast("10.77.1.9", path)
    assert v.fast("10.77.1.9", links(tmp_path, expected=0))  # one MULE alone
    written = json.loads(path.read_text())["mono"]
    assert not v.fast("10.77.1.1", path, written + v.LINKS_AGE_S + 1)
    assert not v.fast("10.77.1.1", tmp_path / "none.json")


def test_a_node_says_which_radio_it_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(w.time, "clock_gettime", lambda _c: 500.0, raising=False)
    monkeypatch.setattr(w.time, "CLOCK_BOOTTIME", 7, raising=False)
    route = tmp_path / "route.json"
    for name, age, want in (
        ("wmesh0", 5, "wifi"),
        ("halow0", 5, "halow"),
        ("eth0", 5, "cable"),
        ("wmesh0", w.ROUTE_AGE_S + 1, None),
        (None, 5, None),
        ("lan9", 5, None),
    ):
        route.write_text(json.dumps({"interface": name, "boottime": 500.0 - age}))
        assert w.link_to_host({"uplink_interface": "eth0"}, route) == want
    assert w.link_to_host({}, tmp_path / "none") is None
    # The host reads it from the other node's file.
    assert w.read_node(node("m2", "halow"))["link"] == "halow"  # type: ignore[index]
    assert w.read_node({**node("m2", None), "link": 5})["link"] is None  # type: ignore[index]


def test_a_mule_updated_without_the_video_program_says_so(
    video: v.Video, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # --configure downloads nothing, so an updated mule has no MediaMTX.
    monkeypatch.setattr(v, "MEDIAMTX", str(tmp_path / "absent"))
    page = v.card(tmp_path, "t", lambda: "")
    assert "not installed" in page and "<button" not in page
    video.tick()
    video.tick()
    assert video.media is None and not video.page("ann", "x")["on"]


# --- the TAK apps' list (patch-ots-video.py) -------------------------------------


def test_tak_apps_list_the_camera_only_while_it_is_on(tmp_path: Path) -> None:
    source = (
        "import json\nfrom urllib.parse import urlparse\nfrom flask import request\n"
        "\ndef video():\n" + listing.OLD + "\ndef get_videos():\n" + listing.OLD_JSON
    )
    out = listing.patch(source)
    assert listing.patch(out) == out and out.count("videos = ftx_live_camera()") == 2
    asked = SimpleNamespace(url_root="https://ots.example.lan:8443/")
    space: dict[str, Any] = {"json": json, "urlparse": urlparse, "request": asked}
    exec(listing.MARKER, space)  # noqa: S102
    setting = tmp_path / "video.json"
    assert space["ftx_live_camera"](str(setting)) == []
    v.write(tmp_path, False)
    assert space["ftx_live_camera"](str(setting)) == []
    v.write(tmp_path, True)
    (entry,) = space["ftx_live_camera"](str(setting))
    assert f"<alias>{v.TITLE}</alias>" in entry.xml
    assert f"<path>/{v.STREAM}/index.m3u8</path>" in entry.xml
    # OpenTAKServer puts its own name there: feed.find("address").string.replace_with.
    # An empty element has no string, and every TAK app's list then fails.
    assert ElementTree.fromstring(entry.xml).findtext("address")  # noqa: S314
    shown = json.loads(json.dumps(entry.to_marti_json(None)))
    assert shown["alias"] == shown["feeds"][0]["alias"] == v.TITLE
    url = f"http://ots.example.lan/{v.STREAM}/index.m3u8"
    assert shown["feeds"][0]["url"] == url
    with pytest.raises(ValueError, match="differs"):
        listing.patch("import json\n")


def test_tak_apps_list_live_cameras_only_never_old_clips(tmp_path: Path) -> None:
    """2026-12-30: test clips stood in iTAK's video list beside the live camera."""
    head = "import json\nfrom urllib.parse import urlparse\nimport types as request\n"
    pinned = (
        f"{head}\ndef video():\n    if True:\n        if True:\n{listing.OLD}"
        "                return list(videos)\n"
        f"\ndef get_videos():\n{listing.OLD_JSON}    return list(videos)\n"
    )
    clip = SimpleNamespace(xml="<feed><alias>test clip</alias></feed>")
    database = SimpleNamespace(
        session=SimpleNamespace(
            execute=lambda _q: SimpleNamespace(scalars=lambda: iter([clip]))
        ),
        select=lambda _model: None,
    )
    v.write(tmp_path, True)
    setting = str(tmp_path / "video.json")
    earlier = pinned.replace(listing.OLD, listing.EARLIER).replace(
        listing.OLD_JSON, listing.EARLIER_JSON
    )
    earlier = earlier.rstrip() + "\n" + listing.MARKER
    for source in (pinned, earlier):
        out = listing.patch(source)
        assert listing.patch(out) == out
        space: dict[str, Any] = {"db": database, "VideoStream": None, "Element": str}
        exec(out.replace('="/etc/fml-ftx/video.json"', f'="{setting}"'), space)  # noqa: S102
        space["request"] = SimpleNamespace(url_root="https://ots.example.lan/")
        for listed in (space["video"](), space["get_videos"]()):
            assert clip not in listed
            assert [entry.to_marti_json(None)["alias"] for entry in listed] == [v.TITLE]
    v.write(tmp_path, False)
    assert space["video"]() == [] and space["get_videos"]() == []
