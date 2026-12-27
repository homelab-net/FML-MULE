"""Tests for handing the TAK host over on purpose (ftx_handover.py, B-26)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))

import ftx_handover as ho  # noqa: E402

A, B = "a" * 64, "b" * 64


class World:
    """A host and its standby, on a clock that only sleeping moves."""

    def __init__(self) -> None:
        """Begin with a standby that holds the last copy."""
        self.now = 1000.0
        self.radio = True
        self.newest: str | None = A
        self.holds = A
        self.asked = self.now
        #: The standby fetches every 30 s until it acts on the handover.
        self.fetches = True
        self.hears = True
        self.takes_s = 130.0
        self.said_at: float | None = None
        self.saying = False
        self.steps: list[str] = []
        self.why = ""
        self.after_copy = lambda: None

    def sleep(self, seconds: float) -> None:
        """Let time pass; the standby asks every 30 s."""
        self.now += seconds
        acting = self.hears and self.said_at is not None
        if self.fetches and not acting and self.now - self.asked >= 30:
            self.asked = self.now
            if self.newest:
                self.holds = self.newest

    def copy(self) -> None:
        """Write a fresh copy."""
        self.newest = B
        self.after_copy()

    def say(self, on: bool) -> None:
        """Say "handover" on LoRa, or stop."""
        self.saying = on
        if on:
            self.said_at = self.now
        self.steps.append("say" if on else "unsay")

    def report(self, phase: str, why: str) -> None:
        """Keep what the setup page is told."""
        self.steps.append(phase)
        self.why = why

    def relieved(self) -> bool:
        """Whether the new host has made this one step down."""
        return (
            self.hears
            and self.said_at is not None
            and self.now >= self.said_at + self.takes_s
        )

    def host(self) -> ho.Host:
        """Return this world as a handover sees it."""
        return ho.Host(
            radio=lambda: self.radio,
            copy=self.copy,
            newest=lambda: self.newest,
            standby=lambda: (self.holds, self.now - self.asked),
            say=self.say,
            stepping_down=self.relieved,
            report=self.report,
            clock=lambda: self.now,
            sleep=self.sleep,
        )


def test_the_standby_is_told_only_once_it_holds_the_fresh_copy() -> None:
    w = World()
    seen: list[tuple[str, str | None]] = []
    say = w.say
    w.say = lambda on: (seen.append((w.holds, w.newest)), say(on))[1]  # type: ignore[method-assign]
    ho.hand_over(w.host())
    assert seen == [(B, B)]  # not A, which it held when the button was pressed
    assert w.steps == ["copying", "matching", "sent", "say"]
    assert w.saying  # until this node has stepped down it does not say "up" again


def test_someone_who_joined_meanwhile_goes_along() -> None:
    """Their account asked for another copy just before joining closed."""
    w = World()
    late = "c" * 64

    def joined() -> None:
        w.newest = None  # due, or being made

    w.after_copy = joined
    sleep = w.sleep

    def then(seconds: float) -> None:
        sleep(seconds)
        if w.now > 1050:
            w.newest = late

    w.sleep = then  # type: ignore[method-assign]
    ho.hand_over(w.host())
    assert w.holds == late and w.steps[-1] == "say"


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"radio": False}, "Meshtastic radio"),
        ({"asked": 1000.0 - ho.STANDBY_S - 1}, "not asked for this host's copy"),
        ({"asked": -math.inf}, "not asked for this host's copy"),
    ],
)
def test_nothing_starts_when_it_cannot_work(change: dict, why: str) -> None:
    w = World()
    vars(w).update(change)
    with pytest.raises(ho.HandoverError, match=why):
        ho.hand_over(w.host())
    assert w.steps == ["failed"] and why in w.why


def test_a_standby_that_never_fetches_the_copy_is_not_told() -> None:
    w = World()
    w.fetches = False
    with pytest.raises(ho.HandoverError, match="did not fetch the newest copy"):
        ho.hand_over(w.host())
    assert "say" not in w.steps and w.steps[-1] == "failed"
    assert w.now <= 1000 + ho.FETCH_S + 2 * ho.SETTLE_S


def test_a_host_the_standby_did_not_hear_goes_on_as_before() -> None:
    """It used to stay silent on LoRa for good, as a dead host does."""
    w = World()
    w.hears = False
    with pytest.raises(ho.HandoverError, match="did not take over"):
        ho.hand_over(w.host())
    assert w.steps[-3:] == ["say", "unsay", "failed"] and not w.saying
    assert w.said_at is not None and w.now - w.said_at < ho.DEAF_S + 35


def test_a_standby_that_vanished_while_taking_over_is_given_up() -> None:
    w = World()
    w.takes_s = math.inf
    with pytest.raises(ho.HandoverError, match="No new host answered"):
        ho.hand_over(w.host())
    assert not w.saying


def test_a_handover_that_is_stopped_lets_the_host_speak_again() -> None:
    w = World()

    def killed() -> bool:
        raise KeyError("x")

    w.relieved = killed  # type: ignore[method-assign]
    with pytest.raises(KeyError):
        ho.hand_over(w.host())
    assert not w.saying and w.steps[-1] == "failed" and "KeyError" in w.why


def test_the_standby_names_only_a_whole_copy(tmp_path: Path) -> None:
    manifest, archive = tmp_path / "m.json", tmp_path / "s.tar"
    assert ho.held_copy(manifest, archive) == ho.NOTHING
    manifest.write_text(json.dumps({"sha256": A, "size": 3}))
    assert ho.held_copy(manifest, archive) == ho.NOTHING
    archive.write_bytes(b"ab")
    assert ho.held_copy(manifest, archive) == ho.NOTHING
    archive.write_bytes(b"abc")
    assert ho.held_copy(manifest, archive) == A
    manifest.write_text(json.dumps({"sha256": "A" * 64 + "\r\nX: y", "size": 3}))
    assert ho.held_copy(manifest, archive) == ho.NOTHING


def test_what_the_standby_says_is_checked_and_ages(tmp_path: Path) -> None:
    path = tmp_path / "standby.json"
    assert ho.standby(path, 10.0) == (ho.NOTHING, math.inf)
    ho.note_standby(A, 10.0, path)
    assert ho.standby(path, 25.0) == (A, 15.0)
    for bad in (None, "", "../x", "A" * 64, A + "0"):
        ho.note_standby(bad, 20.0, path)
    assert ho.standby(path, 25.0) == (A, 15.0)
    ho.note_standby(ho.NOTHING, 20.0, path)
    assert ho.standby(path, 25.0) == (ho.NOTHING, 5.0)
    assert ho.standby(path, 5.0) == (ho.NOTHING, math.inf)  # another start's clock
    for broken in ("[]", "{", '{"sha256": 1, "monotonic": 1}', '{"monotonic": "x"}'):
        path.write_text(broken)
        assert ho.standby(path, 25.0) == (ho.NOTHING, math.inf)
    ho.note_standby(A, 1.0, tmp_path / "no" / "folder.json")  # never raises


def test_joining_is_closed_only_while_a_copy_is_being_handed_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "state.json"
    monkeypatch.setattr(ho.time, "monotonic", lambda: 100.0)
    assert not ho.joining_closed(path)
    for phase, closed in (
        ("copying", False),
        ("matching", True),
        ("sent", True),
        ("failed", False),
    ):
        path.write_text(json.dumps({"phase": phase, "why": "", "monotonic": 90.0}))
        assert ho.joining_closed(path) is closed
    path.write_text(json.dumps({"phase": "sent", "why": "", "monotonic": 90.0}))
    monkeypatch.setattr(ho.time, "monotonic", lambda: 10_000.0)
    assert ho.state(path) == ("failed", "it stopped part-way")
    assert not ho.joining_closed(path)


def test_the_real_node_waits_for_a_copy_that_is_due_or_being_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    active = {ho.GATEWAY_UNIT: "active"}
    monkeypatch.setattr(ho, "_active", lambda unit: active.get(unit, "inactive"))
    manifest, due = tmp_path / "snapshot.json", tmp_path / "copy-due"
    pending = tmp_path / "role.pending"
    h = ho.this_host({"lora_device": "/dev/x"}, manifest, due, pending)
    assert h.radio() and h.newest() is None and not h.stepping_down()
    manifest.write_text(json.dumps({"sha256": A}))
    assert h.newest() == A
    due.write_text("")
    assert h.newest() is None
    due.unlink()
    for unit in ho.COPYING_UNITS:
        active[unit] = "activating"
        assert h.newest() is None
        active[unit] = "inactive"
    assert h.newest() == A
    pending.write_text("{}")
    assert h.stepping_down()
    active[ho.GATEWAY_UNIT] = "activating"
    assert not h.radio()
    assert not ho.this_host({}, manifest, due, pending).radio()
