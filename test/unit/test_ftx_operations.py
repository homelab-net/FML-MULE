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


def far(*found: dict[str, Any], lora: float | None = 20.0) -> dict[str, Any]:
    """Build the other node's file."""
    heard = {"fitted": True, "age": lora}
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
    }
    return {**good, **more}


def raised(age: float, who: str = "BRAVO") -> dict[str, Any]:
    """Build one emergency of the summary."""
    times = {"raised_age": age, "latest_age": age}
    return {"uid": who, "callsign": who, "kind": "911 Alert", "point": None, **times}


def test_all_clear_needs_everything_read_and_good() -> None:
    assert words.headline(words.aged(summary(), 1005.0)) == words.CLEAR
    lost = {"a": "mule-1", "b": "mule-2", "kind": "wifi", "missing": [], "for": 60.0}
    for worse in (
        {"people": [person("HOTEL", 2280.0)]},
        {"people": [person("HOTEL", None)]},
        {"emergencies": [raised(60.0)]},
        {"links": [{**lost, "state": "lost"}]},
        {"links": [{**lost, "state": "unknown"}]},
        {"unknown": ["mule-1: Storage"]},
        {"faults": [{"mule": "mule-1", "label": "Storage", "note": ""}]},
        {"database": False},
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
        "2 people quiet. Longest: KILO, 38 min. Call them by voice radio."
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
    assert words.emergency_line(raised(60.0), "14:32", is_stale=True) == (
        "BRAVO: emergency, not canceled when last seen at 14:32. "
        "Check by voice radio now."
    )


def test_a_node_that_is_away_is_said_once_with_both_reasons() -> None:
    gone = {"a": "mule-1", "b": "mule-2", "missing": [], "for": 60.0, "state": "lost"}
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
