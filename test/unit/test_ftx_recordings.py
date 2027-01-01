"""Tests for recordings of the live camera (os/ftx-2027-iec/ftx_recordings.py).

FINAL-SPRINT.md part 3. MediaMTX is a fake (test_ftx_video.Media): these say what
this program asks MediaMTX to do and what it keeps, not what MediaMTX writes.
test/ftx-2027-iec/recording_run.py runs the real MediaMTX.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from test_ftx_video import Clock, Media

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_recordings as rec  # noqa: E402
import ftx_video as v  # noqa: E402

#: Sat Jan 23 2027, 14:32 UTC: the exercise, in invented time.
EXERCISE = 1800714720.0
GB = 10**9


class Wall:
    """The wall clock, which the test moves."""

    now = EXERCISE

    def __call__(self) -> float:
        """Say what time it is."""
        return self.now


class Card:
    """How much the card has free."""

    free = 100 * GB

    def __call__(self, _path: Path) -> int:
        """Answer as shutil.disk_usage(path).free does."""
        return self.free


@pytest.fixture(autouse=True)
def _installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """MediaMTX is on this node."""
    monkeypatch.setattr(v, "MEDIAMTX", sys.executable)


@pytest.fixture(autouse=True)
def _utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Set the MULE's own time to UTC, so that the words can be checked."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def media() -> Media:
    """One MediaMTX."""
    return Media()


@pytest.fixture
def wall() -> Wall:
    """Return the wall clock."""
    return Wall()


@pytest.fixture
def card() -> Card:
    """Return the node's card."""
    return Card()


@pytest.fixture
def video(tmp_path: Path, media: Media, wall: Wall, card: Card) -> v.Video:
    """Video switched on, on a TAK host. Recordings are left as they are."""
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    v.write(tmp_path, True)
    out = v.Video(
        tmp_path,
        tmp_path / "run",
        media,
        lambda _a: True,
        media.start,
        rec.Store(tmp_path / "store"),
        wall,
        card,
    )
    out.stage.clock = Clock()
    out.tick()
    return out


def patches(media: Media) -> list[str]:
    """Return what was asked of MediaMTX's path settings, in order."""
    return [p for _port, m, p in media.calls if m == "PATCH"]


def recorded_file(video: v.Video, at: float, seconds: float, size: int = 1000) -> Path:
    """Stand in for MediaMTX writing one file that began at at."""
    video.store.files.mkdir(parents=True, exist_ok=True)
    path = video.store.files / f"{rec.name_for(at)}.mp4"
    path.write_bytes(b"x" * size)
    os.utime(path, (at + seconds, at + seconds))
    return path


def share(video: v.Video, who: str, wall: Wall, told: bool = True) -> None:
    """One person starts sharing, and their browser starts sending a moment later."""
    video.share(who, "10.77.1.1", b"offer", told)
    wall.now += 1


def test_recordings_are_off_until_the_administrator_turns_them_on(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    assert not rec.is_on(tmp_path)
    assert video.page("ann", "10.77.1.1")["recorded"] is False
    share(video, "ann", wall, told=False)
    assert video.stage.turn and not video.stage.turn.note
    assert patches(media) == [] and video.store.listing() == []
    card = rec.card(tmp_path, "t", {"room": "", "list": []})
    assert "Recordings: off" in card and "Turn recordings on" in card
    with pytest.raises(ValueError):
        rec.write(tmp_path, "yes")


def test_each_turn_is_a_new_recording_and_none_is_overwritten(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    first = recorded_file(video, wall.now, 120)
    wall.now += 200
    video.finish()
    share(video, "BRAVO", wall)
    second = recorded_file(video, wall.now, 60)
    wall.now += 100
    video.finish()
    # The same person again, at the very same moment: still a turn of its own.
    share(video, "BRAVO", wall)
    wall.now -= 1
    share(video, "BRAVO", wall)
    video.finish()
    found = video.recordings()["list"]
    assert [i["who"] for i in found] == ["ALPHA", "BRAVO", "BRAVO", "BRAVO"]
    assert found[0]["files"] == [first.name] and found[1]["files"] == [second.name]
    assert [i["seconds"] for i in found[:2]] == [120, 60]
    assert len({i["id"] for i in found}) == 4
    assert all(i["state"] == "recorded" for i in found)
    # Turned on once, and left on while the turns follow each other.
    assert patches(media) == ["/v3/config/paths/patch/live"]
    assert json.loads(video.store.notes.joinpath(found[0]["id"] + ".json").read_text())[
        "ended"
    ]


def test_the_person_is_told_before_they_start(
    video: v.Video, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    assert video.page("ann", "10.77.1.1")["recorded"] is True
    # A page that showed "not recorded" a moment ago is refused, not recorded.
    with pytest.raises(v.RefusedError, match="now recorded"):
        video.share("ann", "10.77.1.1", b"offer", told=False)
    assert video.stage.turn is None and video.store.listing() == []
    share(video, "ann", wall)
    assert video.page("ann", "10.77.1.1")["recorded"] is True
    # Someone watching is not the one being recorded, and is shown the same.
    assert video.page("bob", "10.77.1.1")["recorded"] is True


def test_a_full_store_stops_recording_and_the_video_goes_on(
    video: v.Video, media: Media, wall: Wall, card: Card, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ann", wall)
    recorded_file(video, wall.now, 10, size=rec.MOST_BYTES - rec.PIECE_BYTES)
    video.tick()
    turn = video.stage.turn
    assert turn and turn.who == "ann" and not turn.note
    assert "DELETE" not in [m for _p, m, _x in media.calls], "the sender stays"
    assert json.loads(media_bodies(media)[-1]) == {"record": False}
    said = video.page("ann", "10.77.1.1")
    assert said["recorded"] is False and "2 GB" in said["unrecorded"]
    (item,) = video.recordings()["list"]
    assert item["stopped"] == "full" and "stopped early" in rec.label(item)
    # The administrator is told, on the setup page.
    assert video.recordings()["room"] == "full"
    shown = rec.card(tmp_path, "t", video.recordings())
    assert "stopped: no room" in shown and "Live video goes on" in shown
    # The next person is not recorded, and is told so before they start.
    video.finish()
    assert video.page("bob", "10.77.1.1")["recorded"] is False
    share(video, "bob", wall, told=False)
    assert video.stage.turn and not video.stage.turn.note


def test_the_last_3_gb_of_the_card_are_never_used(
    video: v.Video, wall: Wall, card: Card, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    card.free = rec.KEEP_FREE_BYTES + rec.PIECE_BYTES + 1
    share(video, "ann", wall)
    assert video.stage.turn and video.stage.turn.note
    card.free -= 2
    video.tick()
    assert video.stage.turn and not video.stage.turn.note
    assert "3 GB" in video.page("ann", "10.77.1.1")["unrecorded"]


def test_turning_recordings_off_stops_one_that_runs(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ann", wall)
    rec.write(tmp_path, False)
    video.tick()
    assert video.stage.turn and not video.stage.turn.note
    # Turned on again: the turn that was told it is no longer recorded stays so.
    rec.write(tmp_path, True)
    video.tick()
    assert not video.stage.turn.note
    assert [json.loads(b) for b in media_bodies(media)] == [
        {"record": True},
        {"record": False},
    ]


def test_mediamtx_refusing_to_record_leaves_the_video_unrecorded(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    media.patch_status = 500
    share(video, "ann", wall)
    assert video.stage.turn and not video.stage.turn.note
    assert video.store.listing() == [] and video.recording is False


def test_a_refused_offer_leaves_no_recording(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    media.offer_status = 400
    with pytest.raises(v.RefusedError):
        video.share("ann", "10.77.1.1", b"offer", True)
    assert video.store.listing() == []


def test_a_crash_leaves_the_recording_listed_as_cut_off(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ann", wall)
    recorded_file(video, wall.now, 30)
    # The power goes: this program never closes the note. MediaMTX restarts.
    after = v.Video(
        tmp_path,
        tmp_path / "run",
        media,
        lambda _a: True,
        media.start,
        rec.Store(tmp_path / "store"),
        wall,
        Card(),
    )
    after.tick()
    (item,) = after.recordings()["list"]
    assert item["state"] == "cut" and item["seconds"] == 30
    assert rec.label(item).endswith("recorded, the MULE stopped during it")
    assert after.recording is False  # MediaMTX starts with record false


def media_bodies(media: Media) -> list[bytes]:
    """Return the bodies of every PATCH."""
    return media.bodies


# --- kept 30 days, deleted by the administrator, played from the page ----------------


def test_recordings_are_kept_30_days_and_then_deleted(
    video: v.Video, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    old = recorded_file(video, wall.now, 60)
    video.finish()
    wall.now += rec.KEEP_S - 3600
    share(video, "BRAVO", wall)
    recorded_file(video, wall.now, 60)
    video.finish()
    video.stage.clock.now += v.PRUNE_S  # type: ignore[attr-defined]
    video.tick()
    assert len(video.recordings()["list"]) == 2
    wall.now += 2 * 3600
    video.stage.clock.now += v.PRUNE_S  # type: ignore[attr-defined]
    video.tick()
    assert [i["who"] for i in video.recordings()["list"]] == ["BRAVO"]
    assert not old.exists()


def test_a_clock_that_was_never_set_deletes_nothing(tmp_path: Path) -> None:
    store = rec.Store(tmp_path)
    store.begin("ALPHA", 1000.0)
    assert store.prune(1000.0 + 2 * rec.KEEP_S, "") == []
    assert len(store.listing()) == 1


def test_the_one_being_recorded_is_never_deleted(
    video: v.Video, media: Media, wall: Wall, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    (item,) = video.recordings()["list"]
    assert item["state"] == "recording"
    assert not video.delete(item["id"])
    wall.now += rec.KEEP_S + 1
    video.stage.clock.now += v.SILENT_S - 1  # type: ignore[attr-defined]
    video.pruned = float("-inf")
    media.received += 1000  # the video still arrives
    video.tick()
    assert video.stage.turn
    assert (
        video.recordings()["list"]
        and rec.confirm_body(video.recordings(), item["id"], "t") is None
    )
    video.finish()
    assert video.delete(item["id"]) and video.recordings()["list"] == []
    assert not video.delete("../../etc/passwd")


def test_each_line_says_who_when_how_long_and_whether_it_is_done() -> None:
    item = {"who": "ALPHA", "began": EXERCISE, "seconds": 12 * 60 + 10}
    assert rec.label({**item, "state": "recorded"}) == (
        "ALPHA, Sat Jan 23, 14:32, 12 minutes, recorded"
    )
    assert rec.label({**item, "state": "recording", "seconds": 20}) == (
        "ALPHA, Sat Jan 23, 14:32, under 1 minute, recording now"
    )
    assert rec.label({**item, "who": "", "state": "cut", "seconds": 61}).startswith(
        "Someone, Sat Jan 23, 14:32, 1 minute, recorded, the MULE stopped"
    )


def test_the_page_lists_each_to_play_or_download_and_says_after_a_takeover(
    tmp_path: Path,
) -> None:
    item = {
        "id": "1800714720-000000",
        "who": "ALPHA",
        "began": EXERCISE,
        "seconds": 720,
        "state": "recorded",
        "stopped": "",
        "files": ["1800714721-000000.mp4", "1800718321-000000.mp4"],
    }
    body = rec.page_body({"room": "", "list": [item]}, took=False)
    assert "ALPHA, Sat Jan 23, 14:32, 12 minutes, recorded" in body
    assert '<video controls preload=none src="recordings/1800714721-000000.mp4"' in body
    assert "Download part 2 of 2" in body and "recordings?delete=1800714720" in body
    assert "took over" not in body
    taken = rec.page_body({"room": "", "list": []}, took=True)
    assert "took over as the TAK host" in taken and "no recordings" in taken
    takeover = tmp_path / "takeover.json"
    assert not rec.took_over(takeover)
    takeover.write_text('{"epoch": 2}')
    assert rec.took_over(takeover)
    assert "did not answer" in rec.page_body(None, took=False)
    asks = rec.confirm_body({"list": [item]}, item["id"], "tok")
    assert asks and "cannot be brought back" in asks and "value=confirm" in asks


@pytest.fixture
def served(video: v.Video) -> Iterator[int]:
    """Run ftx_video.py's own web server around it."""
    http_server = ThreadingHTTPServer(("127.0.0.1", 0), v.make_handler(video))
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    yield http_server.server_address[1]
    http_server.shutdown()
    http_server.server_close()


def fetch(port: int, path: str, **headers: str) -> tuple[int, bytes, dict[str, str]]:
    """Ask as the setup page does, on loopback."""
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    link.request("GET", path, None, headers)
    reply = link.getresponse()
    body = reply.read()
    link.close()
    return reply.status, body, dict(reply.headers)


def test_a_player_gets_the_part_it_asks_for(
    video: v.Video, wall: Wall, served: int, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    path = recorded_file(video, wall.now, 30)
    path.write_bytes(bytes(range(256)) * 4)
    where = f"/admin/recordings/{path.name}"
    status, body, headers = fetch(served, where)
    assert status == 200 and len(body) == 1024 and headers["Accept-Ranges"] == "bytes"
    # Safari asks for the first two bytes before it plays anything.
    status, body, headers = fetch(served, where, Range="bytes=0-1")
    assert (status, body, headers["Content-Range"]) == (206, b"\0\1", "bytes 0-1/1024")
    assert fetch(served, where, Range="bytes=1020-")[1] == bytes(range(252, 256))
    assert fetch(served, where, Range="bytes=-2")[1] == bytes(range(254, 256))
    assert fetch(served, where, Range="bytes=5000-")[0] == 416
    for bad in ("../turns/x.json", "x.mp4", "1800714721-000000.mp4.json"):
        assert fetch(served, "/admin/recordings/" + bad)[0] == 404
    status, body, _ = fetch(served, "/admin/recordings")
    assert status == 200 and json.loads(body)["list"][0]["who"] == "ALPHA"


def test_the_administrator_deletes_one_on_loopback(
    video: v.Video, wall: Wall, served: int, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    recorded_file(video, wall.now, 30)
    (item,) = video.recordings()["list"]

    def delete(name: object) -> int:
        link = http.client.HTTPConnection("127.0.0.1", served, timeout=5)
        link.request("POST", "/admin/recordings/delete", json.dumps({"id": name}))
        status = link.getresponse().status
        link.close()
        return status

    assert delete(item["id"]) == 409  # still being recorded
    video.finish()
    assert delete(5) == 409 and delete(item["id"]) == 200
    assert video.recordings()["list"] == []


def test_the_web_side_says_recorded_and_needs_the_page_to_have_said_so(
    video: v.Video, served: int, tmp_path: Path
) -> None:
    rec.write(tmp_path, True)

    def post(path: str) -> int:
        link = http.client.HTTPConnection("127.0.0.1", served, timeout=5)
        headers = {"X-FTX-Who": "ann", "Sec-Fetch-Site": "same-origin"}
        link.request("POST", path, b"offer", headers)
        status = link.getresponse().status
        link.close()
        return status

    assert post("/video/share") == 409
    assert post("/video/share?recorded=1") == 201
    assert video.stage.turn and video.stage.turn.note


# --- the administrator's pages (ftx_setup.py) ------------------------------------


def test_the_switch_is_on_the_administrators_page_and_root_keeps_it(
    tmp_path: Path, served: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ftx_setup as su
    from test_ftx_setup import _wizard

    monkeypatch.setattr(v, "PORT", served)
    conf = tmp_path / "conf"
    conf.mkdir()
    asked: list[dict] = []
    wiz = _wizard(tmp_path, conf, asked.append)
    page = wiz._radios_html("tok")
    assert "Recordings: off" in page and "See the recordings (0)" in page
    assert "on" in wiz.recordings({"recordings": "on"})
    assert "not changed" in wiz.recordings({"recordings": "maybe"})
    assert asked == [{"recordings": True}]
    staging = tmp_path / "state" / "staging"
    su.request_apply(staging)({"recordings": True})
    where = ["--state", str(tmp_path / "state"), "--conf", str(conf)]
    assert su.main(["apply", *where]) == 0 and rec.is_on(conf)
    su.request_apply(staging)({"recordings": "yes"})
    assert su.main(["apply", *where]) == 1 and rec.is_on(conf)


def test_the_recordings_page_is_behind_the_sign_in_and_plays_and_deletes(
    video: v.Video, wall: Wall, served: int, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    import ftx_setup as su
    from test_ftx_setup import _serve, _wizard

    monkeypatch.setattr(v, "PORT", served)
    rec.write(tmp_path, True)
    share(video, "ALPHA", wall)
    path = recorded_file(video, wall.now, 30)
    path.write_bytes(b"0123456789")
    video.finish()
    conf = tmp_path / "conf"
    conf.mkdir()
    port = _serve(_wizard(tmp_path, conf, lambda _r: None))
    wiz_page = su.SETUP_PREFIX + "recordings"

    def ask(
        method: str, where: str, cookie: str = "", body: str = "", **h: str
    ) -> tuple[int, bytes, dict[str, str]]:
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        link.request(method, where, body or None, {"Cookie": cookie, **h})
        reply = link.getresponse()
        out = reply.status, reply.read(), dict(reply.headers)
        link.close()
        return out

    assert "ALPHA" not in ask("GET", wiz_page)[1].decode()
    # Sign in through the page, as an administrator does.
    status, _, headers = ask(
        "POST", su.SETUP_PREFIX + "login", body="password=right",
        **{"Content-Type": "application/x-www-form-urlencoded"},
    )  # fmt: skip
    cookie = headers["Set-Cookie"].split(";")[0]
    status, body, headers = ask("GET", wiz_page, cookie)
    page = body.decode()
    assert status == 200 and "ALPHA, Sat Jan 23" in page
    assert "media-src 'self'" in headers["Content-Security-Policy"]
    status, body, headers = ask(
        "GET", f"{wiz_page}/{path.name}", cookie, Range="bytes=2-4"
    )
    assert (status, body, headers["Content-Range"]) == (206, b"234", "bytes 2-4/10")
    status, body, headers = ask("GET", f"{wiz_page}/{path.name}?download=1", cookie)
    assert body == b"0123456789" and "attachment" in headers["Content-Disposition"]
    assert ask("GET", f"{wiz_page}/../ots.env", cookie)[0] == 404
    # Signed out, the sign-in page comes instead.
    assert b"0123456789" not in ask("GET", f"{wiz_page}/{path.name}")[1]
    (item,) = video.recordings()["list"]
    status, body, _ = ask("GET", f"{wiz_page}?delete={item['id']}", cookie)
    question = body.decode()
    assert "cannot be brought back" in question
    csrf = question.split("name=csrf value=")[1].split(">")[0]
    form = "application/x-www-form-urlencoded"
    deleting = su.SETUP_PREFIX + "recording-delete"
    # Without the confirmation, or with an old form, nothing goes.
    ask(
        "POST",
        deleting,
        cookie,
        f"csrf={csrf}&id={item['id']}",
        **{"Content-Type": form},
    )
    ask("POST", deleting, cookie, f"csrf=x&id={item['id']}&decision=confirm",
        **{"Content-Type": form})  # fmt: skip
    assert video.recordings()["list"]
    status, body, _ = ask(
        "POST", deleting, cookie, f"csrf={csrf}&id={item['id']}&decision=confirm",
        **{"Content-Type": form},
    )  # fmt: skip
    assert "was deleted" in body.decode() and video.recordings()["list"] == []


def test_the_switch_goes_to_a_replacement_host_and_the_recordings_stay() -> None:
    import ftx_replica

    assert rec.FILE in ftx_replica.CONF_FILES
    copied = [*ftx_replica.STATE_FILES, *ftx_replica.OTS_PATHS]
    assert not any(str(rec.STORE) in p or rec.NOTES in p for p in copied)
