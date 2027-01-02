"""Tests for the operations summary (os/ftx-2027-iec/ftx_operations*.py, B-116).

Each says what an administrator would be told in one failure. All of it is SIMULATED.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(ROOT))
import ftx_operations as ops  # noqa: E402
import ftx_operations_links as net  # noqa: E402
import ftx_operations_words as words  # noqa: E402
import ftx_radios as radios  # noqa: E402

NOW = datetime(2027, 1, 23, 20, 0, tzinfo=UTC).timestamp()
A, B = "02:00:00:00:00:0a", "02:00:00:00:00:0b"
C, D = "02:00:00:00:00:0c", "02:00:00:00:00:0d"


def said(at: float) -> str:
    """Write a time as a TAK app does."""
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def pos(number: int, uid: str, at: float, place: str = "", more: str = "") -> dict:
    """Build a stored position."""
    place = place or 'lat="1.0" lon="2.0"'
    xml = (
        f'<event time="{said(at)}" uid="{uid}"><point {place}/>'
        f"<detail>{more}</detail></event>"
    )
    return {"id": number, "uid": uid, "sender_uid": uid, "type": "a-f-G", "xml": xml}


def alert(number: int, uid: str, at: float, over: bool = False, who: str = "B") -> dict:
    """Build a stored emergency, or the end of one."""
    kind = 'cancel="true"' if over else 'type="911 Alert"'
    xml = (
        f'<event time="{said(at)}" uid="{uid}"><point lat="1" lon="2"/><detail>'
        f"<emergency {kind}>{who}</emergency></detail></event>"
    )
    typ = ops.ALERT_OVER if over else "b-a-o-tbl"
    return {"id": number, "uid": uid, "sender_uid": "S", "type": typ, "xml": xml}


class Db:
    """A TAK database with a few rows."""

    def __init__(self, *uids: str) -> None:
        """Start with these devices and no messages."""
        self.uids, self.rows = uids, []  # type: ignore[var-annotated]

    def __call__(self, *sql: str) -> list[list[dict[str, Any]]]:
        """Answer each query."""
        return [self.one(x) for x in sql]

    def one(self, sql: str) -> list[dict[str, Any]]:
        """Answer one of the four queries."""
        if sql == ops.DEVICES_SQL:
            return [
                {"uid": u, "callsign": u.upper(), "username": u, "active": True}
                for u in self.uids
            ]
        if sql == ops.TOP_SQL:
            return [{"id": max((r["id"] for r in self.rows), default=0)}]
        if sql == ops.LAST_SQL:
            last = {r["uid"]: r for r in self.rows if r["type"].startswith("a-")}
            return [r for u, r in last.items() if u in self.uids]
        after = int(sql.split("id > ")[1].split()[0])
        return [r for r in self.rows if r["id"] > after]


def one(people: list[dict[str, Any]], uid: str) -> dict[str, Any]:
    """Return one person."""
    return next(p for p in people if p["uid"] == uid)


def test_a_repeated_position_is_not_being_heard_again() -> None:
    """The LoRa gateway repeats the last position with the time it was heard."""
    db = Db("h")
    db.rows = [pos(1, "h", NOW - 2400)]
    people = ops.People(db)
    people.read(NOW)
    db.rows.append(pos(2, "h", NOW - 2280, more=f"<takv {ops.REPEATED}/>"))
    assert one(people.read(NOW), "h")["heard"] == NOW - 2280


def test_a_phone_with_a_wrong_clock_is_timed_by_when_it_arrives() -> None:
    db = Db("h")
    db.rows = [pos(1, "h", NOW + 9000)]
    people = ops.People(db)
    assert one(people.read(NOW), "h")["heard"] is None  # not "just now"
    db.rows.append(pos(2, "h", NOW + 9100))
    got = one(people.read(NOW + 30), "h")
    assert got["heard"] == NOW + 30 and got["placed"] == NOW + 30


def test_a_message_without_a_place_keeps_the_last_place_and_its_age() -> None:
    db = Db("h")
    db.rows = [pos(1, "h", NOW - 900)]
    people = ops.People(db)
    people.read(NOW)
    db.rows.append(pos(2, "h", NOW, place='lat="0" lon="0"'))
    chat = {"id": 3, "uid": "GeoChat.h.x", "sender_uid": "h", "type": "b-t-f"}
    db.rows.append({**chat, "xml": ""})
    got = one(people.read(NOW + 5), "h")
    assert got["heard"] == NOW + 5
    assert got["point"] == [1.0, 2.0] and got["placed"] == NOW - 900


def test_setting_the_clock_changes_nobodys_silence() -> None:
    db = Db("h", "k")
    db.rows = [pos(1, "k", NOW - 60)]
    c = ops.Collector(Path("/nonexistent"))
    c.people = ops.People(db)
    c.follow_clock(NOW, 1000.0)
    c.people.read(NOW)
    db.rows.append(pos(2, "h", NOW))
    c.people.read(NOW)
    # Half an hour later someone sets the clock back by an hour.
    c.follow_clock(NOW - 1800, 2800.0)
    got = c.people.read(NOW - 1800)
    assert (NOW - 1800) - one(got, "h")["heard"] == 1800
    assert one(got, "k")["heard"] == NOW - 60  # the phone's own time


def test_a_restored_copy_makes_no_old_emergency_new() -> None:
    db = Db("h")
    db.rows = [pos(50, "h", NOW)]
    old = alert(7, "x", NOW - 3000)

    def ask(*sql: str) -> list[list[dict[str, Any]]]:
        return [[old] if x == ops.ALERTS_SQL else db.one(x) for x in sql]

    c = ops.Collector(Path("/nonexistent"))
    c.people = ops.People(ask)
    c.alerts.active([], NOW)
    assert c.read_database(NOW, 1.0)
    db.rows = [pos(9, "h", NOW - 700)]
    assert c.read_database(NOW + 10, 11.0)
    assert c.last_alerts is not None
    assert c.last_alerts[0]["raised"] == NOW - 3000


def test_a_device_without_a_message_is_never_heard_not_quiet() -> None:
    db = Db("h")
    assert one(ops.People(db).read(NOW), "h")["never"] is True
    db.rows = [pos(1, "h", NOW + 9000)]  # heard, at a time nobody knows
    assert one(ops.People(db).read(NOW), "h")["never"] is False


def test_another_database_starts_over() -> None:
    db = Db("h")
    db.rows = [pos(50, "h", NOW)]
    people = ops.People(db)
    people.read(NOW)
    db.rows = [pos(3, "h", NOW - 700)]
    assert one(people.read(NOW), "h")["heard"] == NOW - 700


def test_the_nodes_own_clients_are_not_people() -> None:
    db = Db("h", "fml-ftx-gw-mule-1", "fml-mule-abc")
    assert [p["uid"] for p in ops.People(db).read(NOW)] == ["h"]


def test_canceling_one_emergency_leaves_the_other() -> None:
    """OpenTAKServer cancels the sender's newest, and LoRa has one sender for all."""
    rows = [
        alert(1, "x-9-1-1", NOW - 300, who="X"),
        alert(2, "y-9-1-1", NOW - 200, who="Y"),
        alert(3, "x-9-1-1", NOW - 100, over=True, who="X"),
    ]
    assert [a["callsign"] for a in ops.Alerts().active(rows, NOW)] == ["Y"]


def test_a_raise_relayed_late_does_not_bring_an_ended_emergency_back() -> None:
    """An iPhone ends an emergency with the time it was raised at."""
    rows = [alert(1, "x", NOW - 300), alert(2, "x", NOW - 300, over=True)]
    late = alert(3, "x", NOW - 300)
    assert ops.Alerts().active([*rows, late], NOW) == []
    again = alert(4, "x", NOW - 10)
    assert len(ops.Alerts().active([*rows, late, again], NOW)) == 1


def test_an_emergency_is_timed_from_when_it_was_first_raised() -> None:
    alerts = ops.Alerts()
    first = [alert(1, "x", NOW - 300)]
    assert alerts.active(first, NOW)[0]["raised"] == NOW - 300
    # Sent again live, from a phone whose clock is two hours ahead.
    got = alerts.active([*first, alert(2, "x", NOW + 7200)], NOW + 20)[0]
    assert got["raised"] == NOW - 300 and got["latest"] == NOW + 20


def test_lora_counts_as_being_heard_and_adds_who_is_only_there() -> None:
    db = Db("h")
    db.rows = [pos(1, "h", NOW - 2400)]
    people = ops.People(db).read(NOW)
    heard = [
        {"uid": "h", "callsign": "H", "last_heard": NOW - 60},
        {"uid": "r", "callsign": "R", "last_heard": NOW - 90},
    ]
    got = ops.with_lora(people, heard)
    assert one(got, "h")["heard"] == NOW - 60
    assert one(got, "r")["callsign"] == "R"


def test_a_deleted_account_is_nobody_to_call() -> None:
    """Practice accounts that were deleted were about to be called quiet."""
    row = {"user": None, "lora": None, "heard": NOW - 700}
    gone = {**row, "uid": "gone"}
    kept = [
        {**row, "uid": "account", "user": "hotel"},
        {**row, "uid": "radio", "lora": NOW - 700},
        {**row, "uid": "talks", "heard": NOW - 60},
        {**row, "uid": "alarm"},
    ]
    got = ops.still_here([gone, *kept], [{"sender": "alarm"}], NOW)
    assert got == kept


def test_a_place_set_by_hand_wins_over_the_phones() -> None:
    auto = {"b": {"point": [1, 2, 0], "at": NOW - 5}, "c": {"name": "no place"}}
    hand = {"b": {"point": [3, 4], "at": NOW - 60}}
    got = ops.places(auto, hand, NOW)
    assert got == {"b": {"point": [3.0, 4.0], "placed_age": 60.0, "how": "hand"}}


def test_a_check_that_could_not_run_is_unknown_not_good() -> None:
    rows = [
        {"label": "Storage", "state": "bad", "note": "full"},
        {"label": "Node clock", "state": "unknown"},
        {"label": "Link to mule-2 (x)", "state": "bad"},
        {"label": "Maps", "state": "ok"},
    ]
    bad, unknown = ops.faults({"checks": rows}, "mule-1")
    assert [b["label"] for b in bad] == ["Storage"]
    assert unknown == ["mule-1: Node clock"]
    assert ops.faults(None, "mule-1") == ([], ["mule-1: its own checks"])


# --- links ------------------------------------------------------------------


def radio(kind: str, mac: str, *peers: tuple[str, float], present: bool = True) -> dict:
    """Build one radio's reading."""
    heard = [{"mac": m, "age": a, "dbm": -60} for m, a in peers]
    return {"kind": kind, "present": present, "mac": mac, "read": True, "peers": heard}


def host(*found: dict[str, Any], box: str = "1") -> dict[str, Any]:
    """Build this node's own reading."""
    lora = {"fitted": True, "age": None}
    return {"id": box, "node": "mule-1", "radios": list(found), "lora": lora}


def far(
    *found: dict[str, Any], lora: float | None = 20.0, up: float = 9000.0
) -> dict[str, Any]:
    """Build the other node's file."""
    heard: dict[str, Any] = {"fitted": True, "age": lora}
    heard["up"] = up
    return {"id": "2", "node": "mule-2", "radios": list(found), "lora": heard}


PEER = [("mule-2", "10.0.0.2")]
GOOD = (radio("wifi", A, (B, 1.0)), radio("halow", C, (D, 1.0)))
FAR = (radio("wifi", B, (A, 1.0)), radio("halow", D, (C, 1.0)))


def met() -> net.Links:
    """Return links that have all worked."""
    links = net.Links({})
    links.heard_from(PEER, [far(*FAR)], 0.0)
    links.judge(host(*GOOD), 0.0, NOW)
    return links


def states(got: list[dict[str, Any]]) -> dict[str, str]:
    """Return each link's state by kind."""
    return {x["kind"]: x["state"] for x in got}


def test_working_links_are_ok() -> None:
    got = met().judge(host(*GOOD), 1.0, NOW)
    assert states(got) == {"wifi": "ok", "halow": "ok", "lora": "ok"}
    assert got[0]["dbm"] == -60


def test_two_nodes_joined_by_a_cable_have_a_link() -> None:
    """With no radio for the mesh, the page said no other mule was known (BB-198)."""
    links = net.Links({})
    links.heard_from(PEER, [far(lora=None)], 0.0)
    up = links.judge(host(), 0.0, NOW)
    assert states(up)["cable"] == "ok"
    assert words.link_line(up[0]).startswith("Cable link up.")
    for at in (100.0, 110.0):
        links.heard_from(PEER, [None], at)
        down = links.judge(host(), at, NOW + at)
    assert states(down)["cable"] == "lost"
    there = links.mules(host(), 110.0)[1:]
    got = words.needs(words.aged(summary(mules=there, links=down), 1001.0))
    assert len(got) == 1 and "can't be reached by cable." in got[0]


def test_a_node_with_a_mesh_radio_is_not_called_cabled() -> None:
    links = net.Links({})
    links.heard_from(PEER, [far(*FAR)], 0.0)
    assert "cable" not in states(links.judge(host(), 0.0, NOW))
    assert "cable" not in states(met().judge(host(*GOOD), 1.0, NOW))


def test_a_link_is_lost_at_the_second_fresh_reading_without_the_other() -> None:
    links = met()
    gone = host(radio("wifi", A), GOOD[1])
    assert states(links.judge(gone, 10.0, NOW + 10))["wifi"] == "ok"
    assert states(links.judge(gone, 10.0, NOW + 11))["wifi"] == "ok"  # the same one
    got = links.judge(gone, 20.0, NOW + 20)
    assert states(got) == {"wifi": "lost", "halow": "ok", "lora": "ok"}
    assert words.link_line(got[0]).endswith("Check both mules.")
    back = links.judge(host(*GOOD), 30.0, NOW + 30)
    assert states(back)["wifi"] == "ok"


def test_a_link_is_lost_since_it_was_last_heard() -> None:
    """Review D's rig: cut for 100 s, it said "lost for less than 1 min"."""
    links = met()
    links.judge(host(radio("wifi", A, (B, 4.0)), GOOD[1]), 5.0, NOW + 5)
    gone = host(radio("wifi", A), GOOD[1])
    links.judge(gone, 60.0, NOW + 60)
    got = links.judge(gone, 101.0, NOW + 101)
    assert got[0]["state"] == "lost" and got[0]["for"] == 100.0
    assert links.judge(gone, 111.0, NOW + 111)[0]["for"] == 110.0


def test_a_missing_radio_is_named() -> None:
    links = met()
    links.heard_from(PEER, [far(radio("wifi", "", present=False), FAR[1])], 10.0)
    links.judge(host(radio("wifi", A), GOOD[1]), 10.0, NOW + 10)
    got = links.judge(host(radio("wifi", A), GOOD[1]), 20.0, NOW + 20)
    assert "The Wi-Fi radio on mule-2 is missing." in words.link_line(got[0])


def test_a_radio_that_could_not_be_read_is_unknown_not_lost() -> None:
    links = met()
    blind = host(*({**r, "read": False, "peers": []} for r in GOOD))
    for at in (100.0, 110.0, 120.0):  # the other node's file is old by now
        got = links.judge(blind, at, NOW + at)
    assert states(got) == {"wifi": "unknown", "halow": "unknown", "lora": "unknown"}


def test_lora_is_unknown_when_the_other_node_cannot_be_asked() -> None:
    """With both mesh links gone, its LoRa reading cannot reach this node."""
    links = met()
    gone = host(radio("wifi", A), radio("halow", C))
    links.heard_from(PEER, [None], 80.0)
    links.judge(gone, 80.0, NOW + 80)
    got = links.judge(gone, 90.0, NOW + 90)
    assert states(got) == {"wifi": "lost", "halow": "lost", "lora": "unknown"}
    there = links.mules(gone, 90.0)[1]
    assert there["here"] is False and there["age"] == 90.0


def test_lora_not_heard_is_lost_and_says_only_one_way_is_known() -> None:
    links = met()
    assert "other way is not known" in words.link_line(
        links.judge(host(*GOOD), 1.0, NOW)[2]
    )
    for at in (30.0, 60.0):
        links.heard_from(PEER, [far(*FAR, lora=400.0)], at)
        got = links.judge(host(*GOOD), at, NOW + at)
    assert got[2]["state"] == "lost"


def two_readings(own: dict[str, Any], file: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the links after two more readings of both nodes, a minute apart."""
    links = met()
    for at in (100.0, 130.0):
        links.heard_from(PEER, [file], at)
        got = links.judge(own, at, NOW + at)
    return got


def test_a_link_that_works_one_way_is_a_fault_and_says_which() -> None:
    """Review B, 2027-01-01: it was called working, and nothing needed anyone."""
    got = two_readings(host(*GOOD), far(radio("wifi", B), FAR[1]))
    assert states(got)["wifi"] == "one-way" and states(got)["halow"] == "ok"
    assert "mule-2 does not hear mule-1" in words.link_line(got[0])
    got = two_readings(host(radio("wifi", A), GOOD[1]), far(*FAR))
    assert "mule-1 does not hear mule-2" in words.link_line(got[0])


def test_a_link_just_lost_is_not_called_one_way() -> None:
    """The far node's file still says it heard this one, before the loss."""
    links = met()
    gone = host(radio("wifi", A), GOOD[1])
    links.heard_from(PEER, [far(radio("wifi", B, (A, 25.0)), FAR[1])], 20.0)
    for at in (20.0, 30.0, 40.0):
        got = links.judge(gone, at, NOW + at)
    assert states(got)["wifi"] == "lost"


def test_without_the_far_reading_only_one_way_is_claimed() -> None:
    got = met().judge(host(*GOOD), 200.0, NOW)
    assert "other way is not known" in words.link_line(got[0])


def test_three_in_a_row_have_no_direct_link_and_no_alarm() -> None:
    """Review B: 1 and 3 of a chain read "lost" for ever, as the top line."""
    links = net.Links({})
    third = {**far(radio("wifi", "02:00:00:00:00:03", (B, 1.0))), "id": "3"}
    peers = [*PEER, ("mule-3", "10.0.0.3")]
    for at in (0.0, 30.0, 60.0):
        files = [far(FAR[0]), {**third, "node": "mule-3"}]
        links.heard_from(peers, files, at)
        got = links.judge(host(GOOD[0]), at, NOW + at)
    direct = next(x for x in got if x["b"] == "mule-3" and x["kind"] == "wifi")
    assert direct["state"] == "none"
    assert "since mule-1 started" in words.link_line(direct)
    links.judge(host(radio("wifi", A)), 70.0, NOW)
    got = links.judge(host(radio("wifi", A)), 80.0, NOW)
    assert got[0]["b"] == "mule-2" and got[0]["state"] == "lost"  # that one worked


def test_a_node_that_just_started_has_not_lost_lora() -> None:
    links = met()
    for at, up, wanted in ((100.0, 30.0, "unknown"), (130.0, 60.0, "unknown")):
        links.heard_from(PEER, [far(*FAR, lora=None, up=up)], at)
        got = links.judge(host(*GOOD), at, NOW + at)
        assert got[2]["state"] == wanted and "waiting" in words.link_line(got[2])
    for at in (300.0, 330.0):
        links.heard_from(PEER, [far(*FAR, lora=None, up=at)], at)
        got = links.judge(host(*GOOD), at, NOW + at)
    assert "since mule-2 started" in words.link_line(got[2])


def test_a_node_never_heard_from_is_listed() -> None:
    links = net.Links({})
    links.heard_from(PEER, [None], 0.0)
    got = links.mules(host(*GOOD), 5.0)
    assert got[1] == {"id": "10.0.0.2", "name": "mule-2", "here": False, "age": None}


def test_after_a_takeover_the_missing_node_does_not_get_this_ones_name() -> None:
    links = net.Links({})
    links.heard_from([("mule-1", "10.0.0.2")], [None], 0.0)
    assert links.mules(host(*GOOD), 5.0)[1]["name"] == "The other mule"


def test_the_database_is_asked_without_a_login_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Runuser wrote three lines to the log each time: virtual node, 2027-01-01."""
    asked = []

    def run(cmd: list[str], **_k: object) -> Any:  # noqa: ANN401
        asked.append(cmd)
        out = f'{{"id": 1}}\n{ops.NEXT}\n{ops.NEXT}\n'
        return ops.subprocess.CompletedProcess(cmd, 0, stdout=out)

    monkeypatch.setattr(ops.subprocess, "run", run)
    assert ops.query(ops.TOP_SQL, ops.DEVICES_SQL) == [[{"id": 1}], []]
    assert len(asked) == 1 and not any("runuser" in x for x in asked[0])
    assert "SET default_transaction_read_only = on" in asked[0]


def test_a_restart_remembers_the_other_node() -> None:
    links = net.Links(json.loads(json.dumps({"known": met().memory()})))
    links.heard_from(PEER, [None], 100.0)
    gone = host(radio("wifi", A), radio("halow", C))
    links.judge(gone, 100.0, NOW)
    assert states(links.judge(gone, 110.0, NOW))["wifi"] == "lost"


# --- words ------------------------------------------------------------------


def person(name: str, age: float | None, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build one person of the summary."""
    base = {"callsign": name, "age": age, "web": False, "blocked": False}
    base["never"] = False
    return {"uid": name, "point": None, "point_age": None, **base, **more}


def summary(**more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Build a summary in which all is well."""
    here = {"id": "1", "name": "mule-1", "here": True, "age": 0.0}
    good = {
        "mono": 1000.0,
        "people": [person("ALPHA", 30.0)],
        "emergencies": [],
        "mules": [here],
        "links": [],
        "faults": [],
        "unknown": [],
        "database": True,
        "database_age": 0.0,
        "listed": True,
        "recording": True,
        "takeover_age": None,
        "node": "mule-1",
        "at": NOW,
    }
    return {**good, **more}


def raised(age: float, who: str = "BRAVO") -> dict[str, Any]:
    """Build one emergency of the summary."""
    times = {"raised_age": age, "latest_age": age}
    row = {"uid": who, "sender": who, "callsign": who, "kind": "911 Alert"}
    return {**row, "point": None, **times}


def test_all_clear_needs_everything_read_and_good() -> None:
    assert words.headline(words.aged(summary(), 1005.0)) == words.CLEAR
    lost = {"a": "mule-1", "b": "mule-2", "kind": "wifi", "missing": [], "for": 60.0}
    lost |= {"ever": True, "both": True, "dbm": None, "age": None}
    for worse in (
        {"people": [person("HOTEL", 2280.0)]},
        {"people": [person("HOTEL", None)]},
        {"emergencies": [raised(60.0)]},
        {"links": [{**lost, "state": "lost"}]},
        {"links": [{**lost, "state": "unknown"}]},
        {"unknown": ["mule-1: Storage"]},
        {"faults": [{"mule": "mule-1", "label": "Storage", "note": ""}]},
        {"database": False},
        {"listed": False},
        {"takeover_age": 600.0},
        {"people": [person("GONE", 90000.0)]},
        {"people": [person("NEW", None, never=True)]},
        {"people": [person("WEB", 1.0, web=True)]},
        {"mules": [{"name": "mule-2", "here": False, "age": 90.0}]},
    ):
        assert words.headline(words.aged(summary(**worse), 1005.0)) != words.CLEAR
    assert words.headline(words.aged(summary(), 1060.0)) != words.CLEAR  # too old
    assert words.headline(words.aged(summary(), 5.0)) != words.CLEAR  # before a restart


def test_quiet_grows_while_nobody_writes_a_new_summary() -> None:
    s = summary(people=[person("HOTEL", 590.0), person("KILO", 2270.0)])
    assert [p["callsign"] for p in words.quiet(words.aged(s, 1005.0))] == ["KILO"]
    got = words.quiet(words.aged(s, 1020.0))
    assert words.quiet_line(got) == (
        "2 people quiet: KILO 38 min, HOTEL 10 min. Call them by voice radio."
    )


def test_a_closed_browser_or_a_blocked_person_is_not_quiet() -> None:
    people = [person("WEB", 9000.0, web=True), person("OUT", 9000.0, blocked=True)]
    assert words.quiet(words.aged(summary(people=people), 1001.0)) == []


def test_no_emergency_is_said_only_when_that_was_read() -> None:
    assert words.no_emergency_line(words.aged(summary(), 1001.0)) == words.NO_EMERGENCY
    for s in (
        words.aged(summary(database=False), 1001.0),
        words.aged(summary(), 1100.0),
    ):
        assert "unknown" in words.no_emergency_line(s)


def test_an_old_page_still_shouts_the_emergency() -> None:
    s = words.aged(summary(emergencies=[raised(60.0)]), 1100.0)
    got = words.emergency_line(s["emergencies"][0], s)
    clock = time.strftime("%H:%M", time.localtime(NOW))
    assert f"BRAVO: emergency, not canceled when last seen at {clock}." in got
    assert "Call BRAVO by voice radio now." in got and "since" in got
    assert words.headline(s).startswith("Emergency: BRAVO, when last seen.")
    unread = words.aged(summary(emergencies=[raised(60.0)], database=False), 1001.0)
    assert "unknown since" in words.headline(unread)


def test_someone_silent_all_night_is_still_quiet() -> None:
    """Review B: after 12 hours off Wi-Fi they left the list, and all was clear."""
    s = words.aged(summary(people=[person("HOTEL", 13 * 3600.0)]), 1001.0)
    assert words.headline(s).startswith("1 person quiet: HOTEL 13 h.")
    gone = words.aged(summary(people=[person("HOTEL", 90000.0)]), 1001.0)
    assert "1 not heard for over a day" in words.headline(gone)


def test_nobody_is_called_quiet_because_the_data_cannot_be_read() -> None:
    people = [person(f"P{i}", 900.0) for i in range(20)]
    s = words.aged(summary(people=people, database=False), 1001.0)
    assert words.needs(s) == []
    assert words.headline(s).startswith("People and emergencies: unknown since")


def test_a_recorder_that_stopped_is_not_no_emergency() -> None:
    fault = {"mule": "mule-1", "label": "TAK messages being recorded", "note": ""}
    s = words.aged(summary(recording=False, faults=[fault]), 1001.0)
    assert words.no_emergency_line(s) == (
        "New emergencies may not be recorded. Use voice radio."
    )
    assert fault["label"] == ops.ftx_status.PARSER_ROW in words.RECORDING
    assert words.headline(s) != words.CLEAR


def test_when_nothing_is_recorded_that_comes_before_who_is_quiet() -> None:
    """Review B: after ten minutes the top line was "20 people quiet. Call them"."""
    fault = {"mule": "mule-1", "label": "Storage", "note": ""}
    people = [person(f"P{i}", 900.0) for i in range(20)]
    bad: dict[str, Any] = {"recording": False, "faults": [fault]}
    s = words.aged(summary(people=people, **bad), 1001.0)
    assert words.headline(s).startswith("mule-1: its storage")
    assert words.needs(s)[1].endswith("Last-heard times may be wrong.")
    s = words.aged(summary(emergencies=[raised(60.0)], **bad), 1001.0)
    assert "New messages may not be kept" in words.headline(s)
    assert "No cancel recorded" in words.emergency_line(s["emergencies"][0], s)


def test_an_old_emergency_hides_no_other_warning() -> None:
    there = {"id": "2", "name": "mule-2", "here": False, "age": 90.0}
    left = [raised(2e5, "OLD")]
    got = words.no_emergency_line(
        words.aged(summary(emergencies=left, mules=[there], takeover_age=60.0), 1001.0)
    )
    for part in ("No new emergency", "near mule-2", "Never canceled: OLD", "took over"):
        assert part in got


def test_a_link_known_from_one_end_only_is_not_all_clear() -> None:
    """This node cannot read its own radios; the other still hears it."""
    blind = host(*({**r, "read": False, "peers": []} for r in GOOD))
    links = met().judge(blind, 5.0, NOW)
    assert states(links)["wifi"] == "ok"
    assert words.headline(words.aged(summary(links=links), 1001.0)).startswith("Some")


def test_after_a_restart_a_dead_link_is_not_said_to_have_never_worked() -> None:
    links = net.Links({})
    links.heard_from(PEER, [far(radio("wifi", B))], 0.0)
    for at in (0.0, 10.0):
        got = links.judge(host(radio("wifi", A)), at, NOW + at)
    assert words.link_line(got[0]) == (
        "Wi-Fi link down. Not heard since mule-1 started. Check both mules."
    )


def test_after_a_takeover_it_says_what_may_be_missing() -> None:
    s = words.aged(summary(takeover_age=600.0), 1001.0)
    assert "may be missing" in words.no_emergency_line(s)
    assert words.headline(s).startswith("No alerts. mule-1 took over at")
    late = words.aged(summary(takeover_age=50000.0), 1001.0)
    assert words.headline(late) == words.CLEAR


def test_an_emergency_says_that_911_was_not_called() -> None:
    s = words.aged(summary(emergencies=[raised(240.0)]), 1001.0)
    assert "This did not call 911." in words.emergency_line(s["emergencies"][0], s)


def test_no_emergency_warns_about_a_node_that_is_cut_off() -> None:
    there = {"id": "2", "name": "mule-2", "here": False, "age": 90.0}
    s = words.aged(summary(mules=[there]), 1001.0)
    assert "near mule-2 may not arrive" in words.no_emergency_line(s)


def test_a_node_still_heard_by_radio_is_not_called_off() -> None:
    there = {"id": "2", "name": "mule-2", "here": False, "age": 90.0}
    link = {"a": "mule-1", "b": "mule-2", "kind": "wifi", "state": "ok", "for": 1.0}
    link |= {"missing": [], "both": False, "dbm": -60, "age": 1.0, "ever": True}
    got = words.needs(words.aged(summary(mules=[there], links=[link]), 1001.0))
    assert "is heard on Wi-Fi, but its readings stopped" in got[0]


def test_who_is_not_checked_for_silence_is_said() -> None:
    people = [person("W", 1.0, web=True), person("X", 1.0, blocked=True)]
    got = words.headline(words.aged(summary(people=people), 1001.0))
    assert got == (
        "No alerts. Not checked for silence: 1 blocked, 1 in the browser only."
    )


def test_a_node_that_is_away_is_said_once_with_both_reasons() -> None:
    gone = {"a": "mule-1", "b": "mule-2", "missing": [], "for": 60.0, "state": "lost"}
    gone |= {"ever": True}
    there = {"id": "2", "name": "mule-2", "here": False, "age": 90.0}
    links = [{**gone, "kind": "wifi"}, {**gone, "kind": "halow"}]
    got = words.needs(words.aged(summary(mules=[there], links=links), 1001.0))
    assert len(got) == 1 and "off, or out of range" in got[0]


def test_an_old_page_calls_no_link_working_and_nobody_quiet() -> None:
    link = {"a": "m", "b": "n", "kind": "wifi", "state": "ok", "missing": []}
    s = words.aged(summary(people=[person("H", 9000.0)]), 1100.0)
    assert words.needs(s) == [] and words.unsure(s)
    assert words.link_line(link, words.stale(s)) == "Wi-Fi link: unknown."


def test_an_emergency_from_days_ago_is_listed_apart() -> None:
    s = words.aged(summary(emergencies=[raised(60.0), raised(2e5, "OLD")]), 1001.0)
    new, old = words.emergencies(s)
    assert [e["callsign"] for e in new] == ["BRAVO"]
    assert [e["callsign"] for e in old] == ["OLD"]
    only_old = words.aged(summary(emergencies=[raised(2e5, "OLD")]), 1001.0)
    assert words.headline(only_old) != words.CLEAR
    assert "Never canceled: OLD" in words.no_emergency_line(only_old)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(5, "less than 1 min"), (2280, "38 min"), (7500, "2 h 5 min"), (None, "unknown")],
)
def test_ages_read_as_a_person_says_them(seconds: float | None, text: str) -> None:
    assert words.ago(seconds) == text


# --- radios -----------------------------------------------------------------


def test_the_radios_are_read_as_the_real_ones_answer() -> None:
    """The two nodes' own output, 2027-01-01, with the addresses replaced."""
    answers = {
        "-j": json.dumps([{"ifname": "wmesh0", "address": A}]),
        "meshif": f"       wmesh0\t  {B}    0.012s\n",
        "dev": f"Station {B} (on wmesh0)\n\tsignal:  \t-65 [-67, -68] dBm\n",
    }
    node = {"mesh_links": ["wmesh0", "halow0"]}
    got = radios.measure(node, lambda cmd: answers[cmd[1]])
    wifi, halow = got
    assert wifi["peers"] == [{"mac": B, "age": 0.012, "dbm": -65}]
    assert wifi["present"] is True and halow["present"] is False
    silent = radios.measure(node, lambda _cmd: None)[0]
    assert silent["present"] is None and silent["read"] is False


def test_what_another_node_sends_is_checked_and_grows_older() -> None:
    good = [radio("wifi", A, (B, 1.0))]
    got = radios.read_radios([*good, {"kind": "x"}, 3])
    assert got == good
    assert radios.older(got, 20.0)[0]["peers"][0]["age"] == 21.0
    assert radios.read_radios(None) is None
    bad = [{**good[0], "peers": [{"mac": "<b>", "age": 1, "dbm": 1}]}]
    assert radios.read_radios(bad)[0]["peers"] == []  # type: ignore[index]
    assert radios.read_lora({"fitted": True, "age": "x"}) == {
        "fitted": True,
        "age": None,
        "up": None,
    }


def test_the_summary_is_for_the_setup_pages_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    given = []
    monkeypatch.setattr(shutil, "chown", lambda p, group: given.append(group))
    ops.write({"mono": time.monotonic()}, tmp_path / "operations.json")
    assert given == ["ftx-setup"]
    assert (tmp_path / "operations.json").stat().st_mode & 0o007 == 0
