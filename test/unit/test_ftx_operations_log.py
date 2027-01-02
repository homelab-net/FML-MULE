"""The exercise log (ftx_operations_log.py)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ftx_operations as ops  # noqa: E402
import ftx_operations_log as log  # noqa: E402
import ftx_operations_page as page  # noqa: E402


@pytest.fixture(autouse=True)
def _no_group(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(log.shutil, "chown", lambda *_a, **_k: None)


def person(name: str, age: float | None, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return one person of a summary."""
    row = {"uid": f"id-{name}", "callsign": name, "age": age, "web": False}
    return {**row, "blocked": False, "never": False, "point": None, **more}


def summary(**more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return a calm summary."""
    s: dict[str, Any] = {"mono": 100.0, "at": time.time(), "node": "mule-1"}
    s |= {"people": [person("ALPHA", 5.0)], "emergencies": [], "links": []}
    mule = {"id": "2", "name": "mule-2", "here": True, "age": 1.0}
    return {**s, "database": True, "database_age": 0.0, "mules": [mule], **more}


def raised(name: str) -> dict[str, Any]:
    """Return an active emergency."""
    ages = {"raised_age": 5.0, "latest_age": 5.0}
    return {"uid": f"e-{name}", "sender": f"id-{name}", "callsign": name, **ages}


def told(path: Path) -> list[str]:
    """Return the log's texts, oldest first."""
    return [e["text"] for e in reversed(log.read(path))]


def test_what_changes_is_logged_once(tmp_path: Path) -> None:
    book = log.Log(tmp_path / "log.jsonl")
    wifi = {"a": "mule-1", "b": "mule-2", "kind": "wifi", "for": 1.0}
    gone = {"id": "2", "name": "mule-2", "here": False, "age": 90.0}
    everyone = [person("ALPHA", 700.0), person("BRAVO", 2.0)]
    steps = (
        summary(links=[{**wifi, "state": "ok"}]),
        summary(links=[{**wifi, "state": "lost"}], people=everyone),
        summary(links=[{**wifi, "state": "lost"}], people=everyone),
        summary(people=everyone, emergencies=[raised("BRAVO")], mules=[gone]),
        summary(people=[person("ALPHA", 3.0), everyone[1]]),
    )
    for s in steps:
        book.follow(s, [])
    assert told(book.path)[1:] == [
        "ALPHA went quiet: not heard for 11 min",
        "BRAVO was heard for the first time",
        "Wi-Fi from mule-1 to mule-2: lost",
        "BRAVO raised an emergency",
        "mule-2 can't be reached by Wi-Fi or HaLow",
        "BRAVO's emergency ended",
        "ALPHA was heard again",
        "mule-2 can be reached again",
    ]


def test_it_says_when_it_began_and_where_it_may_have_a_hole(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log.Log(path).follow(summary(), [])
    log.Log(path).follow(summary(emergencies=[raised("BRAVO")]), [])
    first, second, third = told(path)
    assert "The log on mule-1 begins" in first
    assert "started again" in second and "may be missing" in second
    assert third == "BRAVO's emergency is active"


def test_unreadable_data_is_a_hole_not_everyone_leaving(tmp_path: Path) -> None:
    book = log.Log(tmp_path / "log.jsonl")
    empty = {"people": [], "emergencies": [], "database": False}
    full = {"emergencies": [raised("B")], "people": [person("ALPHA", 900.0)]}
    for s in (summary(**full), summary(**empty), summary(**full)):
        book.follow(s, [])
    got = told(book.path)[2:]
    assert len(got) == 2 and "can't be read" in got[0] and "may be missing" in got[1]


def test_messages_say_who_to_whom_and_never_the_text() -> None:
    names = {"u1": "ALPHA", "u2": "BRAVO"}
    chats = [
        {"id": 1, "sender_uid": "u1", "room": log.EVERYONE, "name": log.EVERYONE},
        {"id": 3, "sender_uid": "u2", "room": "u1", "name": "x"},
    ]
    pins = [{"id": 2, "sender_uid": "u9", "name": "Water"}]
    assert [e["text"] for e in log.sent(chats, pins, names)] == [
        "ALPHA wrote to everyone",
        'Someone not on the list sent a pin "Water"',
        "BRAVO wrote to ALPHA",
    ]
    assert "remarks" not in log.CHAT_SQL + log.PINS_SQL


def test_only_what_is_sent_after_the_start_is_asked_for() -> None:
    asked: list[str] = []

    def ask(*sql: str) -> list[list[dict[str, Any]]]:
        asked.extend(sql)
        row = {"id": 8, "sender_uid": "u1", "room": log.EVERYONE, "name": None}
        return [[row, {**row, "sender_uid": "fml-mule-1"}], []]

    c = ops.Collector(Path("/nonexistent"))
    c.people.ask, c.people.top = ask, 7
    assert c.sent() == [] and not asked
    c.people.top = 8
    assert [e["text"] for e in c.sent()] == [
        "Someone not on the list wrote to everyone"
    ]
    assert "cot_id > 7" in asked[0]
    c.people.top = 3  # a restored copy
    assert c.sent() == [] and c.logged == 3


def test_it_stays_small_and_survives_a_torn_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(log, "MOST_BYTES", 2000)
    book = log.Log(tmp_path / "log.jsonl")
    for n in range(200):
        book.add(n, [{"kind": "people", "text": f"event {n}"}])
    assert book.path.stat().st_size < 2200
    with book.path.open("a") as f:
        f.write('{"at": 5, "te')
    assert log.read(book.path, 1)[0]["text"] == "event 199"
    assert log.read(book.path, kind="sent") == []


def test_the_page_escapes_what_phones_sent(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    event = {"at": 5, "kind": "sent", "text": "<img src=x> sent a pin"}
    path.write_text(json.dumps(event) + "\n")
    got = page.log_body(log.read(path), "sent")
    assert "<img" not in got and "&lt;img" in got
    assert "<option value=sent selected>" in got
