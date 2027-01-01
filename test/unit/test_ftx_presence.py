"""Tests for who a joining phone sees and who is reported as gone (ftx_presence.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import socket
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"


def _load(name: str, path: Path) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pr = _load("ftx_presence", ROOT / "ftx_presence.py")
patch = _load("patch_ots_position_pr", ROOT / "patch-ots-position.py")

#: OpenTAKServer 1.8.4's own report, as patch_gone expects it.
PARSER = (
    """class CoTController:
    def send_disconnect_cot(self, uid, user_id):
        if uid:
            if user_id:
                with self.context:
                    group_query = user_id
"""
    + patch.GONE_ANCHOR
    + """                    for group in groups:
                        self.told(group)
"""
)


def _handler(sent: list[dict[str, Any]]) -> Any:  # noqa: ANN401
    publish = lambda **kw: sent.append(kw)  # noqa: E731
    return types.SimpleNamespace(
        uid="PHONE-1",
        user=types.SimpleNamespace(id=1),
        rabbit_channel=types.SimpleNamespace(basic_publish=publish),
        app=types.SimpleNamespace(app_context=contextlib.nullcontext),
        request=types.SimpleNamespace(
            setsockopt=lambda *_: None, getpeername=lambda: ("10.77.1.20", 40000)
        ),
    )


@pytest.mark.parametrize(
    ("reader", "sender", "sees"),
    [
        ((), (), True),
        (("Red",), ("Red", "Blue"), True),
        (("Red",), ("Blue",), False),
        ((), ("Blue",), False),
        (("Red",), (), False),
    ],
)
def test_a_phone_sees_only_whom_it_would_hear_live(
    reader: tuple[str, ...], sender: tuple[str, ...], sees: bool
) -> None:
    assert pr.may_see(reader, sender) is sees


def test_an_arriving_phone_is_shown_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []
    others = [("PHONE-2", 2, "<event two/>"), ("PHONE-3", 3, "<event three/>")]
    groups = {(1, "OUT"): set(), (2, "IN"): set(), (3, "IN"): {"Blue"}}
    monkeypatch.setattr(pr, "_last_positions", lambda _s, _reader: others)
    monkeypatch.setattr(pr, "_groups", lambda _s, user, way: groups[(user, way)])
    assert pr.show_others(_handler(sent), None) == 1
    # Its own queue, and not marked as its own event, which it would not be sent.
    assert sent[0]["exchange"] == "" and sent[0]["routing_key"] == "PHONE-1"
    assert json.loads(sent[0]["body"]) == {"uid": "PHONE-2", "cot": "<event two/>"}


def test_a_failure_never_breaks_the_phones_link(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    closed: list[str] = []
    db = types.SimpleNamespace(
        session=types.SimpleNamespace(
            close=lambda: closed.append("session"), rollback=lambda: None
        ),
        engine=types.SimpleNamespace(dispose=lambda: closed.append("engine")),
    )

    def broken(*_: object) -> int:
        raise RuntimeError("no database")

    monkeypatch.setattr(pr, "show_others", broken)
    pr.arrived(_handler([]), db)
    assert closed == ["session", "engine"] and "PHONE-1" in caplog.text


def _points(
    monkeypatch: pytest.MonkeyPatch,
    missed: list[tuple[str, int | None, str]],
    *,
    gateway: bool = False,
    start: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return what an arriving phone, in no group, is sent."""
    sent: list[dict[str, Any]] = []
    groups = {(1, "OUT"): set(), (2, "IN"): set(), (3, "IN"): {"Blue"}}
    monkeypatch.setattr(pr, "_missed_points", lambda _s, _reader, _since: missed)
    monkeypatch.setattr(pr, "_last_seen", lambda _s, _reader: 0)
    monkeypatch.setattr(pr, "_start_points", lambda _s, _since: start or {})
    monkeypatch.setattr(pr, "_is_gateway", lambda _s, _uid: gateway)
    monkeypatch.setattr(pr, "_groups", lambda _s, user, way: groups[(user, way)])
    assert pr.show_points(_handler(sent), None) == len(sent)
    return sent


def test_an_arriving_phone_gets_the_points_it_may_see(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missed = [("PHONE-2", 2, "<event two/>"), ("PHONE-3", 3, "<event three/>")]
    (sent,) = _points(monkeypatch, missed)
    assert sent["exchange"] == "" and sent["routing_key"] == "PHONE-1"
    assert json.loads(sent["body"]) == {"uid": "PHONE-2", "cot": "<event two/>"}


def test_a_starting_point_is_sent_once_and_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    as_shared = f'<event>{pr.START_TAG}5"/></event>'
    missed = [("", None, as_shared), ("PHONE-2", 2, "<event two/>")]
    sent = _points(monkeypatch, missed, start={"A": "<event fresh/>"})
    got = [json.loads(s["body"])["cot"] for s in sent]
    assert got == ["<event fresh/>", "<event two/>"]
    assert _points(monkeypatch, missed, gateway=True, start={"A": "<event/>"}) == []


def test_the_lora_gateway_is_not_sent_missed_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _points(monkeypatch, [("PHONE-2", 2, "<event/>")], gateway=True) == []
    # The name the gateway gives itself, or the rule never applies.
    gateway = ROOT.parents[1] / "test/bench/fml-lora-gw.py"
    assert f'GW_PLATFORM = "{pr.GATEWAY}"' in gateway.read_text()


def test_the_newest_points_are_kept_when_there_are_too_many(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    missed = [("PHONE-2", 2, f"<event n='{n}'/>") for n in range(pr.MOST_POINTS + 5)]
    sent = [json.loads(s["body"])["cot"] for s in _points(monkeypatch, missed)]
    assert sent == [xml for _, _, xml in missed[-pr.MOST_POINTS :]]
    assert "PHONE-1" in caplog.text


def test_the_last_removal_of_each_point_counts() -> None:
    def off(uid: str) -> str:
        return f'<event type="t-x-d-d"><detail><link uid="{uid}"/></detail></event>'

    events = [(9, off("A")), (4, off("A")), (6, off("B")), (7, "not xml")]
    assert pr.removed(events) == {"A": 9, "B": 6}


def test_an_arrival_shows_people_then_points_then_chats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    done: list[str] = []

    def away(*_: object) -> None:
        done.append("away")
        raise RuntimeError("the rest must still come")

    monkeypatch.setattr(pr, "show_away", away)
    monkeypatch.setattr(pr, "show_others", lambda *_: done.append("people"))
    monkeypatch.setattr(pr, "show_points", lambda *_: done.append("points"))
    monkeypatch.setattr(pr, "show_chats", lambda *_: done.append("chats"))
    db = types.SimpleNamespace(
        session=types.SimpleNamespace(close=lambda: None, rollback=lambda: None),
        engine=types.SimpleNamespace(dispose=lambda: None),
    )
    pr.arrived(_handler([]), db)
    assert done == ["away", "people", "points", "chats"]


@pytest.mark.skipif(not hasattr(socket, "TCP_USER_TIMEOUT"), reason="Linux only")
def test_a_silent_phone_is_given_up_after_a_minute() -> None:
    with socket.socket() as link:
        pr.notice_drop(link)
        tcp = socket.IPPROTO_TCP
        assert link.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) == 1
        idle, gap, tries = (
            link.getsockopt(tcp, o)
            for o in (socket.TCP_KEEPIDLE, socket.TCP_KEEPINTVL, socket.TCP_KEEPCNT)
        )
        assert idle + gap * tries == pr.GONE_S
        assert link.getsockopt(tcp, socket.TCP_USER_TIMEOUT) == pr.GONE_S * 1000


@pytest.mark.parametrize("groups", [[], ["Blue"]])
def test_everyone_is_told_when_a_person_without_a_group_leaves(
    groups: list[str],
) -> None:
    out = patch.patch_gone(PARSER)
    assert patch.patch_gone(out) == out
    with pytest.raises(ValueError):
        patch.patch_gone("class CoTController: pass\n")
    sent: list[dict[str, Any]] = []
    told: list[str] = []
    query = types.SimpleNamespace(all=lambda: groups)
    names = {
        "db": types.SimpleNamespace(
            session=types.SimpleNamespace(execute=lambda _q: query)
        ),
        "Group": types.SimpleNamespace(OUT="OUT"),
        "pika": types.SimpleNamespace(BasicProperties=lambda **kw: kw),
        "app": types.SimpleNamespace(config={}),
        "message": "gone",
    }
    exec(compile(out, "synthetic-cot_parser.py", "exec"), names)  # noqa: S102
    controller = names["CoTController"]()  # type: ignore[operator]
    controller.context, controller.told = contextlib.nullcontext(), told.append
    controller.rabbit_channel = types.SimpleNamespace(
        basic_publish=lambda **kw: sent.append(kw)
    )
    controller.send_disconnect_cot("PHONE-1", 1)
    assert told == groups
    assert [s["routing_key"] for s in sent] == ([] if groups else ["__ANON__.OUT"])


def test_the_installer_puts_the_module_beside_the_server() -> None:
    install = (ROOT / "install.sh").read_text()
    assert install.index("ftx_presence.py") < install.index("\n  ots_patch\n")


def test_the_address_of_each_tak_client_is_recorded(tmp_path: Path) -> None:
    """For placing a node at its nearest phone (Program Owner, 2026-12-21)."""
    first, second = _handler([]), _handler([])
    second.uid = "PHONE-2"
    pr.note_address(first, tmp_path)
    pr.note_address(second, tmp_path)
    assert {f.name: f.read_text() for f in tmp_path.iterdir()} == {
        "10.77.1.20": "PHONE-2"
    }


def _event(uid: str, lat: str, lon: str) -> Any:  # noqa: ANN401
    """Return an event as OpenTAKServer's parser holds it: tags with attrs."""
    point = types.SimpleNamespace(attrs={"lat": lat, "lon": lon})
    return types.SimpleNamespace(
        attrs={"uid": uid}, find=lambda name: point if name == "point" else None
    )


def test_a_phone_that_does_not_know_where_it_is_has_sent_no_position(
    tmp_path: Path,
) -> None:
    """It says who it is with 0, 0, and was told "Your position has arrived"."""
    phone, fix = _handler([]), tmp_path / f"10.77.1.20{pr.FIX}"
    pr.note_address(phone, tmp_path)
    for uid, lat, lon in (
        ("PHONE-1", "0", "0.0"),
        ("PHONE-1", "nan", "1"),
        ("PHONE-1", "91", "1"),
        ("PHONE-1", "north", "1"),
        ("A-PIN", "1.5", "2.5"),  # a marker it shared, not itself
    ):
        assert pr.note_fix(phone, _event(uid, lat, lon), tmp_path) is False
    assert not fix.exists()
    assert pr.note_fix(phone, _event("PHONE-1", "1.5", "2.5"), tmp_path) is True
    assert fix.exists()
    # A new connection has sent nothing yet.
    pr.note_address(phone, tmp_path)
    assert not fix.exists()
    # Never at the cost of the phone's link.
    assert pr.note_fix(phone, _event("PHONE-1", "1", "2"), tmp_path / "gone") is False


SEEN = (
    '<event uid="PHONE-2" type="a-f-G-U-C" how="m-g" time="{0}" start="{0}" '
    'stale="2027-01-09T18:10:00Z"><point lat="{1}" lon="-98.4" hae="0" ce="9" le="9"/>'
    '<detail><contact callsign="BRAVO" endpoint="*:-1:stcp"/><remarks>hi</remarks>'
    "</detail></event>"
)


def test_someone_away_is_old_at_once_and_says_since_when() -> None:
    at = datetime(2027, 1, 9, 18, 5, tzinfo=UTC)
    seen = SEEN.format("2027-01-09T18:05:00.000Z", "39.2")
    event = ET.fromstring(pr.as_away(seen, at) or "")  # noqa: S314
    assert event.get("start") == "2027-01-09T18:05:00.000Z"
    assert event.get("stale") == "2027-01-09T18:05:01.000000Z"
    # What a message to them needs, and one remark: ours.
    assert event.find("detail/contact").attrib["endpoint"] == "*:-1:stcp"  # type: ignore[union-attr]
    here = at.astimezone()
    says = [r.text for r in event.iter("remarks")]
    assert says == [f"Away. Last here {here:%H:%M}."]
    later = pr.as_away(seen, at + timedelta(days=2)) or ""
    assert f"Last here {here:%b} {here.day}, {here:%H:%M}." in later


def test_nobody_is_shown_at_zero_zero_or_from_a_broken_event() -> None:
    nowhere = SEEN.format("2027-01-09T18:05:00Z", "0.0").replace("-98.4", "0.0")
    assert pr.as_away(nowhere) is None
    assert pr.as_away("<event") is None and pr.as_away("<event/>") is None


@pytest.mark.parametrize("gateway", [False, True])
def test_away_people_are_shown_to_whom_they_may_be(
    monkeypatch: pytest.MonkeyPatch, gateway: bool
) -> None:
    sent: list[dict[str, Any]] = []
    asked: list[list[str]] = []
    seen = SEEN.format("2027-01-09T18:05:00Z", "39.2")
    groups = {(1, "OUT"): set(), (2, "IN"): set(), (3, "IN"): {"Blue"}}

    def away(_s: object, _reader: str, here: list[str]) -> list[tuple[str, int, str]]:
        asked.append(here)
        return [("PHONE-2", 2, seen), ("PHONE-3", 3, seen), ("PHONE-4", 2, "<x")]

    monkeypatch.setattr(pr, "_away", away)
    monkeypatch.setattr(pr, "_last_positions", lambda _s, _r: [("PHONE-5", 2, "")])
    monkeypatch.setattr(pr, "_is_gateway", lambda _s, _uid: gateway)
    monkeypatch.setattr(pr, "_groups", lambda _s, user, way: groups[(user, way)])
    assert pr.show_away(_handler(sent), None) == len(sent) == (0 if gateway else 1)
    if not gateway:
        assert asked == [["PHONE-5"]]
        assert json.loads(sent[0]["body"])["uid"] == "PHONE-2"


#: A direct message from iTAK (to a uid) and from ATAK (to a callsign), made up.
TO_UID = (
    '<event version="2.0" uid="GeoChat.PHONE-1.PHONE-2.1" type="b-t-f" how="h-g-i-g-o">'
    '<point lat="39.2" lon="-98.4" hae="0" ce="9" le="9"/><detail>'
    '<__chat chatroom="bravo" id="PHONE-2" senderCallsign="alpha"/>'
    '<dest uid="PHONE-2"/><remarks>Where are you?</remarks></detail></event>'
)
TO_CALLSIGN = TO_UID.replace('<dest uid="PHONE-2"/>', '<dest callsign="bravo"/>')
EVERYONE = TO_UID.replace('<dest uid="PHONE-2"/>', "")


class People:
    """The EUD table and groups, as answer_away asks them."""

    def __init__(self) -> None:
        """ALPHA writes; BRAVO left at 18:05."""
        self.rows = {
            "PHONE-1": ["PHONE-1", "alpha", 1, "iTAK", "Connected", "18:10"],
            "PHONE-2": ["PHONE-2", "bravo", 2, "ATAK-CIV", "Disconnected", "18:05"],
        }
        self.groups: dict[tuple[int | None, str], set[str]] = {}

    def recipients(self, _session: object, to: list[tuple[str, str]]) -> list[tuple]:
        """Return the rows a uid or a callsign names, as the query does."""
        uids, names = {u for u, _ in to if u}, {c for _, c in to if c}
        return [tuple(r) for r in self.rows.values() if r[0] in uids or r[1] in names]


def _answers(
    monkeypatch: pytest.MonkeyPatch, people: People, xml: str = TO_UID
) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(
        pr, "_recipients", lambda s, to: list(dict.fromkeys(people.recipients(s, to)))
    )
    monkeypatch.setattr(
        pr, "_groups", lambda _s, user, way: people.groups.get((user, way), set())
    )
    channel = types.SimpleNamespace(basic_publish=lambda **kw: sent.append(kw))
    build = _load(
        "ftx_browser_position", ROOT / "ftx_browser_position.py"
    ).group_chat_xml
    pr.answer_away(
        channel, None, xml, "PHONE-1", build, datetime(2027, 1, 23, tzinfo=UTC)
    )
    return sent


def test_a_message_to_someone_away_is_answered_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Part 2: "BRAVO is away. They get your message when they return.", once."""
    monkeypatch.setattr(pr, "_answered", {})
    people = People()
    sent = _answers(monkeypatch, people)
    assert len(sent) == 1 and sent[0]["routing_key"] == "PHONE-1"
    answer = ET.fromstring(json.loads(sent[0]["body"])["cot"])  # noqa: S314 (ours)
    said = answer.findtext("detail/remarks")
    assert said == "bravo is away. They get your message when they return."
    assert answer.find("detail/dest").get("uid") == "PHONE-1"
    assert answer.find("detail/__chat").get("senderCallsign") == pr.ANSWER_CALLSIGN
    # Not on every message, from iTAK or ATAK.
    assert _answers(monkeypatch, people) == []
    assert _answers(monkeypatch, people, TO_CALLSIGN) == []
    # Back, then away again: a new absence is told once more.
    people.rows["PHONE-2"][4] = "Connected"
    assert _answers(monkeypatch, people) == []
    people.rows["PHONE-2"][4:] = ["Disconnected", "19:40"]
    assert len(_answers(monkeypatch, people, TO_CALLSIGN)) == 1


@pytest.mark.parametrize(
    "change",
    ["everyone", "writer by LoRa", "away by LoRa", "other group", "unknown"],
)
def test_no_answer_where_it_would_be_wrong(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.setattr(pr, "_answered", {})
    people, xml = People(), TO_UID
    if change == "everyone":
        xml = EVERYONE
    elif change == "writer by LoRa":
        people.rows["PHONE-1"][3] = pr.GATEWAY  # its answer would take radio time
    elif change == "away by LoRa":
        people.rows["PHONE-2"][3:5] = [pr.GATEWAY, "Disconnected"]
    elif change == "other group":
        people.groups = {(1, "OUT"): {"Red"}, (2, "IN"): {"Blue"}}
    else:
        del people.rows["PHONE-2"]
    assert _answers(monkeypatch, people, xml) == []


def test_the_parser_answers_after_the_message_is_routed() -> None:
    source = (
        "class CoTController:\n"
        "    def route_cot(self, event, uid: str, user_id: int):\n"
        + "        self.rabbit_channel.basic_publish(exchange='groups')\n"
        * 5
        + "    def on_message(self):\n"
        '                self.route_cot(event, uid, body.get("user_id"))\n'
    )
    result = patch.patch_parser(source)
    compile(result, "synthetic-parser.py", "exec")
    route = result[: result.index("    def on_message")]
    assert route.rindex("answer_away") > route.rindex("publish(exchange='groups')")


def test_the_answer_stands_where_the_writer_is_never_at_0_0(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """iTAK moves the map to a contact's point when it is opened (BB-138).

    The answer's sender is a contact in iTAK too, so it carries the point of the
    message it answers. A writer whose app does not know where it is gets none.
    """
    monkeypatch.setattr(pr, "_answered", {})
    (sent,) = _answers(monkeypatch, People())
    answer = ET.fromstring(json.loads(sent["body"])["cot"])  # noqa: S314 (ours)
    point = answer.find("point")
    assert (point.get("lat"), point.get("lon")) == ("39.2", "-98.4")
    for nowhere in ('lat="0" lon="0"', 'lat="0.0" lon="-0.0"', 'lat="91" lon="0"'):
        monkeypatch.setattr(pr, "_answered", {})
        xml = TO_UID.replace('lat="39.2" lon="-98.4"', nowhere)
        assert _answers(monkeypatch, People(), xml) == []
