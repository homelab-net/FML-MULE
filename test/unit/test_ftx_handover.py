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
        self.missing = 0
        #: A change on the setup page is being made until then.
        self.busy_until = -math.inf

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
        self.steps.append("copy")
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
            changing=lambda: self.now < self.busy_until,
            newest=lambda: (self.newest, "L") if self.newest else None,
            standby=lambda: ho.Standby(
                self.holds, "L", self.missing, self.now - self.asked
            ),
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
    assert w.steps == ["copying", "copy", "matching", "sent", "say"]
    assert w.saying  # until this node has stepped down it does not say "up" again


def test_the_copy_waits_for_changes_that_had_begun() -> None:
    """Accounts made after the copy were shown to people and then lost (review)."""
    w = World()
    w.busy_until = w.now + 40
    copied: list[float] = []
    w.after_copy = lambda: copied.append(w.now)
    ho.hand_over(w.host())
    assert copied == [w.busy_until]
    w = World()
    w.busy_until = math.inf
    with pytest.raises(ho.HandoverError, match="change on the setup page"):
        ho.hand_over(w.host())
    assert w.steps == ["copying", "failed"]


def test_a_file_the_standby_lacks_holds_the_handover_back() -> None:
    """The new host would not have it, and the page said that all was there."""
    w = World()
    w.missing = 2
    with pytest.raises(ho.HandoverError, match=r"2 files .* have not reached"):
        ho.hand_over(w.host())
    assert "say" not in w.steps


def test_a_copy_that_is_still_due_goes_along() -> None:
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
        ({"asked": 1000.0 - ho.STANDBY_S - 1}, "not asked for this MULE's copy"),
        ({"asked": -math.inf}, "not asked for this MULE's copy"),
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
    with pytest.raises(ho.HandoverError, match="No new main MULE answered"):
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
    assert ho.held(manifest, archive) == ho.NOTHING
    manifest.write_text(json.dumps({"sha256": A, "size": 3}))
    assert ho.held(manifest, archive) == ho.NOTHING
    archive.write_bytes(b"ab")
    assert ho.held(manifest, archive) == ho.NOTHING
    archive.write_bytes(b"abc")
    assert ho.held(manifest, archive) == f"{A} none 0"
    manifest.write_text(json.dumps({"sha256": "A" * 64 + "\r\nX: y", "size": 3}))
    assert ho.held(manifest, archive) == ho.NOTHING


def test_the_standby_counts_the_files_it_lacks(tmp_path: Path) -> None:
    manifest, archive = tmp_path / "m.json", tmp_path / "s.tar"
    manifest.write_text(json.dumps({"sha256": A, "size": 3}))
    archive.write_bytes(b"abc")
    entries = [{"path": f"{d}.zip", "sha256": d * 64, "size": 2} for d in "ab"]
    listing = tmp_path / ho.ftx_uploads.LIST
    listing.write_text(json.dumps(entries))
    folder = tmp_path / ho.ftx_uploads.FOLDER
    folder.mkdir()
    digest = ho.list_digest(tmp_path)
    assert ho.held(manifest, archive) == f"{A} {digest} 2"
    (folder / ("a" * 64)).write_bytes(b"xx")
    (folder / ("b" * 64)).write_bytes(b"x")  # cut short
    assert ho.held(manifest, archive) == f"{A} {digest} 1"
    (folder / ("b" * 64)).write_bytes(b"xx")
    assert ho.held(manifest, archive) == f"{A} {digest} 0"


def test_what_the_standby_says_is_checked_and_ages(tmp_path: Path) -> None:
    path = tmp_path / "standby.json"
    unknown = ho.Standby(ho.NOTHING, ho.NOTHING, 0, math.inf)
    assert ho.standby(path, 10.0) == unknown
    ho.note_standby(f"{A} {B} 3", 10.0, path)
    assert ho.standby(path, 25.0) == ho.Standby(A, B, 3, 15.0)
    for bad in (None, "", A, "../x none 0", f"{'A' * 64} none 0", f"{A} none -1"):
        ho.note_standby(bad, 20.0, path)
    assert ho.standby(path, 25.0) == ho.Standby(A, B, 3, 15.0)
    ho.note_standby(ho.NOTHING, 20.0, path)
    assert ho.standby(path, 25.0) == ho.Standby(ho.NOTHING, ho.NOTHING, 0, 5.0)
    assert ho.standby(path, 5.0) == unknown  # another start's clock
    for broken in ("[]", "{", '{"copy": 1, "monotonic": 1}', '{"monotonic": "x"}'):
        path.write_text(broken)
        assert ho.standby(path, 25.0) == unknown
    ho.note_standby(f"{A} none 0", 1.0, tmp_path / "no" / "folder.json")  # never raises


def test_the_page_is_closed_only_while_the_host_is_handed_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "state.json"
    monkeypatch.setattr(ho.time, "monotonic", lambda: 100.0)
    assert not ho.under_way(path)
    for phase in (*ho.RUNNING, "failed"):
        path.write_text(json.dumps({"phase": phase, "why": "", "monotonic": 90.0}))
        assert ho.under_way(path) is (phase != "failed")
    path.write_text(json.dumps({"phase": "sent", "why": "", "monotonic": 90.0}))
    monkeypatch.setattr(ho.time, "monotonic", lambda: 10_000.0)
    assert ho.state(path) == ("failed", "it stopped part-way")
    assert not ho.under_way(path)


def test_a_change_leaves_its_mark_before_it_looks(tmp_path: Path) -> None:
    mark, state = tmp_path / "changing", tmp_path / "state.json"
    changes = ho.Changes(mark, state)
    with changes.one() as first:
        assert first and mark.exists()
        with changes.one() as second:
            assert second
        assert mark.exists()  # the first is still at work
    assert not mark.exists()
    now = ho.time.monotonic()
    state.write_text(json.dumps({"phase": "copying", "why": "", "monotonic": now}))
    with changes.one() as allowed:
        assert not allowed
    with pytest.raises(KeyError), changes.one():
        raise KeyError
    assert not mark.exists()
    with ho.Changes(tmp_path / "no" / "changing", tmp_path / "none").one() as allowed:
        assert allowed  # no folder to mark it in


def test_the_real_node_waits_for_a_copy_that_is_due_or_being_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting: list[int] = []
    monkeypatch.setattr(ho, "CHANGING_FILE", tmp_path / "changing")
    active = {ho.GATEWAY_UNIT: "active"}
    monkeypatch.setattr(ho, "_active", lambda unit: active.get(unit, "inactive"))
    manifest, due = tmp_path / "snapshot.json", tmp_path / "copy-due"
    pending = tmp_path / "role.pending"
    h = ho.this_host(
        {"lora_device": "/dev/x"}, manifest, due, pending, lambda: bool(waiting)
    )
    assert not h.changing()
    (tmp_path / "changing").touch()
    assert h.changing()  # the page is at work on it
    (tmp_path / "changing").unlink()
    waiting.append(1)
    assert h.changing()  # it waits for the root step
    waiting.clear()
    active[ho.APPLY_UNIT] = "activating"
    assert h.changing()  # the root step is at work on it
    active[ho.APPLY_UNIT] = "inactive"
    assert h.radio() and h.newest() is None and not h.stepping_down()
    manifest.write_text(json.dumps({"sha256": A}))
    assert h.newest() == (A, ho.NOTHING)
    due.write_text("")
    assert h.newest() is None
    due.unlink()
    for unit in ho.COPYING_UNITS:
        active[unit] = "activating"
        assert h.newest() is None
        active[unit] = "inactive"
    assert h.newest() == (A, ho.NOTHING)
    pending.write_text("{}")
    assert h.stepping_down()
    active[ho.GATEWAY_UNIT] = "activating"
    assert not h.radio()
    assert not ho.this_host({}, manifest, due, pending, lambda: False).radio()
