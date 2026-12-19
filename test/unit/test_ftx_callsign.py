"""Tests for the reused-callsign report (os/ftx-2027-iec/ftx_callsign.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cs = _load("ftx_callsign", ROOT / "ftx_callsign.py")
patch = _load("patch_ots_position_cs", ROOT / "patch-ots-position.py")
NOW = 1_800_000_000.0

#: OpenTAKServer 1.8.4's own EUD insert, as patch_eud_handler expects it.
HANDLER = """class EudHandler:
    def setup(self):
        try:
            self.rabbit_channel = None
            self.iothread.start()
            self.is_consuming = False
        except BaseException as e:
            return

    def save(self, db, eud, update, EUD):
        if True:
            if True:
                try:
                    db.session.add(eud)
                    db.session.commit()
                except sqlalchemy.exc.IntegrityError:
                    db.session.rollback()
                    db.session.execute(
                        update(EUD).where(EUD.uid == eud.uid).values(**eud.serialize())
                    )
                    db.session.commit()
"""


def test_the_eud_handler_reports_after_its_failed_insert() -> None:
    out = patch.patch_eud_handler(HANDLER)
    compile(out, "synthetic-EudHandler.py", "exec")
    assert out.count("note_conflict(db.session, EUD, eud.uid, self.callsign)") == 1
    # After the rollback, before OpenTAKServer's own update: nothing else moves.
    assert out.index("db.session.rollback()") < out.index("note_conflict(db")
    assert out.index("note_conflict(db") < out.index("update(EUD)")
    assert patch.patch_eud_handler(out) == out
    with pytest.raises(ValueError):
        patch.patch_eud_handler("class EudHandler: pass\n")


def test_a_new_connection_waits_for_its_broker_channel() -> None:
    out = patch.patch_eud_handler(HANDLER)
    assert out.count("while not (self.rabbit_channel and") == 1
    # After the broker loop starts, still inside setup's try.
    assert out.index("self.is_consuming = False") < out.index("ftx_deadline")
    assert out.index("ftx_deadline") < out.index("except BaseException")
    assert patch.patch_eud_handler(out) == out


def test_the_wait_lets_the_first_event_bind_the_queues() -> None:
    import threading
    import time

    out = patch.patch_eud_handler(HANDLER)
    scope: dict = {}
    exec(compile(out, "synthetic-EudHandler.py", "exec"), {"sqlalchemy": None}, scope)  # noqa: S102

    class Channel:
        is_open = True

    handler = scope["EudHandler"]()

    def broker() -> None:
        time.sleep(0.3)  # the channel opens after the handshake would start
        handler.rabbit_channel = Channel()

    handler.iothread = threading.Thread(target=broker)
    started = time.monotonic()
    handler.setup()
    assert handler.rabbit_channel is not None and handler.rabbit_channel.is_open
    assert time.monotonic() - started >= 0.25


def test_a_clash_is_recorded_newest_first_and_kept_short(tmp_path: Path) -> None:
    report = tmp_path / "callsign-conflicts.json"
    cs.record(report, "BRAVO-1", "ANDROID-b2", "ANDROID-b1", NOW - cs.KEEP_S - 1)
    cs.record(report, "ALPHA-1", "ANDROID-a2", "ANDROID-a1", NOW - 60)
    got = cs.record(report, "ALPHA-1", "ANDROID-a2", "ANDROID-a1", NOW)
    # A day-old entry is gone and the same device's clash is not repeated.
    assert got == [
        {
            "callsign": "ALPHA-1",
            "uid": "ANDROID-a2",
            "held_by": "ANDROID-a1",
            "at": int(NOW),
        }
    ]
    assert json.loads(report.read_text()) == got
    assert report.stat().st_mode & 0o777 == 0o640
    for i in range(cs.KEEP_N + 5):
        cs.record(report, f"C-{i}", f"u{i}", "h", NOW)
    assert len(json.loads(report.read_text())) == cs.KEEP_N


def test_only_a_callsign_another_device_holds_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "callsign-conflicts.json"
    holders = {"BRAVO-1": "ANDROID-b1"}
    monkeypatch.setattr(cs, "holder", lambda _s, _m, _uid, sign: holders.get(sign))
    assert not cs.note_conflict(None, None, "ANDROID-x", "CHARLIE-1", report)
    assert not report.exists()
    assert not cs.note_conflict(None, None, "ANDROID-x", None, report)
    assert cs.note_conflict(None, None, "ANDROID-b2", "BRAVO-1", report, lambda: NOW)
    assert [e["callsign"] for e in cs.recent(report, NOW)] == ["BRAVO-1"]
    assert cs.recent(report, NOW + 3601) == []


def test_a_report_that_cannot_be_written_never_breaks_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cs, "holder", lambda *_a: "ANDROID-b1")
    missing = tmp_path / "no-such-dir" / "callsign-conflicts.json"
    assert cs.note_conflict(None, None, "ANDROID-b2", "BRAVO-1", missing) is False


def test_an_unreadable_report_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """BB-13: the page showed nothing, and so did the journal."""
    path = tmp_path / "report.json"
    assert cs.recent(path, NOW) == []
    assert not caplog.records  # no clash yet is not an error
    path.mkdir()
    assert cs.recent(path, NOW) == []
    assert "cannot read the callsign report" in caplog.text


def test_the_report_folder_gives_its_group_to_the_report() -> None:
    install = (ROOT / "install.sh").read_text()
    assert 'install -d -m 2750 -o ots -g ftx-setup "$STATE/ots-reports"' in install
