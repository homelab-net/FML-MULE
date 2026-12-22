"""Tests for the administrator's starting points (ftx_start_points.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
OS = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(OS))


def _load(name: str, path: Path) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


sp = _load("ftx_start_points", OS / "ftx_start_points.py")
pr = _load("ftx_presence_sp", OS / "ftx_presence.py")

A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
C, D = "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444"
NOW = datetime(2027, 1, 23, 12, 0, tzinfo=UTC)


def point(uid: str = A, label: str = "TEST WATER", **more: object) -> dict[str, Any]:
    return {"uid": uid, "label": label, "note": "n", "lat": 38.0, "lon": -98.0} | more


def off(uid: str, made: int | None = None) -> str:
    tag = f'<ftx_auto made="{made}"/>' if made else ""
    link = f'<link uid="{uid}"/>'
    return f'<event type="t-x-d-d"><detail>{link}{tag}</detail></event>'


# --- the list ----------------------------------------------------------------


def test_only_what_changed_gets_a_new_number(tmp_path: Path) -> None:
    path = tmp_path / "points.json"
    save = lambda points, at: sp.share("Start", points, path, lambda: at)  # noqa: E731
    first = save([point(A), point(B)], 100)
    assert [p["made"] for p in first["points"]] == [100, 100]
    changed = save([point(A), point(B, note="new note")], 200)
    assert [p["made"] for p in changed["points"]] == [100, 200]
    # A clock that went back must not make a number that was used before.
    again = save([point(A), point(B, note="newer")], 50)
    assert [p["made"] for p in again["points"]] == [100, 201]
    # What a team wrote on a point is not lost when the list is shared again.
    assert save([point(A), point(B, note="newer")], 250) == again
    fewer = save([point(A)], 300)
    assert fewer["removed"] == [{"uid": B, "made": 300}]
    back = save([point(A), point(B)], 400)
    assert back["removed"] == [] and back["points"][1]["made"] == 400
    assert sp.read(path) == back


def test_no_list_is_an_empty_one(tmp_path: Path) -> None:
    assert sp.read(tmp_path / "points.json")["points"] == []
    (tmp_path / "points.json").write_text("{")
    with pytest.raises(sp.ListError):
        sp.read(tmp_path / "points.json")


@pytest.mark.parametrize(
    "bad",
    [
        point(label=" "),
        point(label="x" * 61),
        point(note="x" * 501),
        point(uid="../etc"),
        point(lat=91),
        point(lon=float("nan")),
        point(lat="38"),
        point(lat=True),
        point(colour='"/>'),
        "not a point",
    ],
)
def test_a_point_that_is_not_one_is_refused(bad: object) -> None:
    with pytest.raises(sp.ListError):
        sp.updated(sp.EMPTY, "Start", [bad], 1)


def test_the_list_as_a_whole_is_checked() -> None:
    ids = [f"{n:08d}-1111-4111-8111-111111111111" for n in range(sp.MOST + 1)]
    for name, points in (
        ("Start", [point(u) for u in ids]),
        ("Start", [point(A), point(A)]),
        ("", [point(A)]),
    ):
        with pytest.raises(sp.ListError):
            sp.updated(sp.EMPTY, name, points, 1)


def test_text_goes_into_the_message_as_text() -> None:
    (p,) = sp.updated(sp.EMPTY, "S", [point(label="<A&B>", note='"\n<x/>')], 7)[
        "points"
    ]
    xml = sp.message(p, NOW)
    event = ET.fromstring(xml)  # noqa: S314
    assert event.get("uid") == A and event.get("start") == "2027-01-23T12:00:00.000Z"
    assert event.find("detail/contact").get("callsign") == "<A&B>"  # type: ignore[union-attr]
    assert event.findtext("detail/remarks") == '"\n<x/>'
    assert sp.OURS + '7"' in xml and pr.START_TAG == sp.OURS


# --- who gets which -------------------------------------------------------------


def _ours(made: int, uid: str = A) -> str:
    return sp.message(point(uid, colour="-1", made=made), NOW)


@pytest.mark.parametrize(
    ("versions", "gone", "since", "wanted"),
    [
        ([(10, A, _ours(5))], {}, 0, True),  # a new phone
        ([(10, A, _ours(5))], {}, 20, False),  # here since it was shared
        ([(10, A, _ours(5))], {}, 9, True),  # away when it was shared
        ([(3, A, _ours(4)), (10, A, _ours(5))], {}, 6, True),  # changed since
        ([(10, A, _ours(5)), (12, A, "<event/>")], {}, 0, False),  # edited since
        ([(3, A, "<event/>"), (10, A, _ours(5))], {}, 0, True),  # edited before
        ([(10, A, _ours(5))], {A: 11}, 0, False),  # removed since
        ([(10, A, _ours(5))], {A: 4}, 0, True),  # removed, then shared again
        ([], {}, 0, True),  # the history was cleaned
        ([(12, A, "<event/>")], {}, 0, False),  # cleaned up to somebody's edit
        ([], {A: 12}, 0, False),  # cleaned up to its removal
    ],
)
def test_who_is_due_a_point(
    versions: list[tuple[int, str, str]],
    gone: dict[str, int],
    since: int,
    wanted: bool,
) -> None:
    assert bool(sp.due([point(made=5)], versions, gone, since)) is wanted


def test_a_number_is_not_taken_for_a_longer_one() -> None:
    assert not sp._numbered(_ours(55), 5)


def test_each_point_is_shared_once_and_each_removal_told_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listed = sp.updated(sp.EMPTY, "S", [point(A), point(B)], 5)
    listed["removed"] = [{"uid": C, "made": 5}, {"uid": D, "made": 5}]
    monkeypatch.setattr(sp, "_versions", lambda _s, _u: [(1, A, _ours(5))])
    monkeypatch.setattr(sp, "_removals", lambda _s: [(2, off(C, 5)), (3, off(D))])
    out = [ET.fromstring(x) for x in sp.unshared(None, listed)]  # noqa: S314
    assert [e.get("type") for e in out] == ["b-m-p-s-m", "t-x-d-d"]
    assert out[0].get("uid") == B
    link = out[1].find("detail/link")
    assert link is not None and link.get("uid") == D
    # BB-93: without the mark, a phone may keep a point it did not send itself.
    assert (link.get("relation"), link.get("type")) == ("none", "none")
    assert out[1].find("detail/__forcedelete") is not None


def test_an_arriving_phone_is_sent_them_with_fresh_times(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "points.json"
    sp.share("S", [point(A), point(B)], path=path, clock=lambda: 5)
    monkeypatch.setattr(
        sp, "_versions", lambda _s, _u: [(1, A, _ours(5)), (2, B, _ours(5, B))]
    )
    monkeypatch.setattr(sp, "_removals", lambda _s: [(3, off(B))])
    got = sp.waiting(None, 0, pr.removed, path)
    assert list(got) == [A]
    start = ET.fromstring(got[A]).get("start") or ""  # noqa: S314
    age = datetime.now(UTC) - datetime.fromisoformat(start)
    assert abs(age.total_seconds()) < 60


@pytest.mark.parametrize(
    ("since", "newest", "told"),
    [
        (3, 2, True),  # taken off while it was away
        (4, 2, False),  # it was there and heard it
        (0, 2, False),  # a new phone never had it
        (3, 5, False),  # somebody put it back since
    ],
)
def test_a_phone_that_was_away_is_told_a_point_was_taken_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, since: int, newest: int, told: bool
) -> None:
    path = tmp_path / "points.json"
    sp.share("S", [point(B)], path=path, clock=lambda: 5)
    sp.share("", [], path=path, clock=lambda: 6)
    monkeypatch.setattr(sp, "_versions", lambda _s, _u: [(newest, B, _ours(5, B))])
    monkeypatch.setattr(sp, "_removals", lambda _s: [(4, off(B, 6))])
    got = sp.waiting(None, since, pr.removed, path)
    assert (list(got) == [B]) == told
    assert not told or pr.removed([(1, got[B])]) == {B: 1}


# --- around it -------------------------------------------------------------------


def test_the_standby_gets_the_list_and_the_host_shares_it() -> None:
    replica = (OS / "ftx_replica.py").read_text()
    assert f'"{sp.LIST.relative_to("/var/lib/fml-ftx")}"' in replica
    units = OS / "templates/units"
    watch = (units / "ftx-start-points.path").read_text()
    # PathExists= is looked at again when the service ends; PathChanged= is not, and
    # a change made during the 17 s a share takes was never sent (a Pi 4, 2026-12-22).
    marker = sp.LIST.with_name(sp.CHANGED)
    assert f"PathExists={marker}" in watch and "\nPathChanged=" not in watch
    share = (units / "ftx-start-points.service").read_text()
    assert share.index(f"ExecStartPre=+/bin/rm -f {marker}") < share.index("ExecStart=")
    page = (units / "ftx-setup.service").read_text()
    assert str(sp.LIST.parent) in page
    install = (OS / "install.sh").read_text()
    assert install.index("ftx_start_points.py") < install.index(
        'python" "$HERE/patch-ots-position.py"'
    )
    lines = install.splitlines()
    named = [x for x in lines if "ftx-start-points.path ftx-start-points" in x]
    assert len(named) == 2  # on for the host, off for any other node


def test_a_list_that_cannot_be_read_costs_a_phone_nothing_else(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import types

    def broken(*_: object) -> None:
        raise sp.ListError("bad")

    package = types.ModuleType("opentakserver")
    package.ftx_start_points = types.SimpleNamespace(waiting=broken)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "opentakserver", package)
    undone: list[bool] = []
    session = types.SimpleNamespace(rollback=lambda: undone.append(True))
    assert pr._start_points(session, 0) == {} and undone
    assert "starting points" in caplog.text


def test_the_saved_list_is_plain_json(tmp_path: Path) -> None:
    path = tmp_path / "points.json"
    sp.share("S", [point(A)], path=path, clock=lambda: 5)
    assert json.loads(path.read_text("utf-8"))["name"] == "S"
    assert path.with_name(sp.CHANGED).exists()  # ftx-start-points.path waits for it


def test_a_shared_point_is_stored_and_sent_to_connected_phones() -> None:
    """The parser only stores what the server itself sends (virtual host)."""
    sent: list[tuple[str, str]] = []

    class Channel:
        def basic_publish(self, exchange: str, routing_key: str, **_kw: object) -> None:
            sent.append((exchange, routing_key))

    sp.give(Channel(), "server", "<event/>")
    assert sent == [("cot_parser", "cot_parser"), ("groups", "__ANON__.OUT")]
