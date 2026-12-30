"""Tests for the reused-callsign report (os/ftx-2027-iec/ftx_callsign.py)."""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
import types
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
    def on_channel_open(self, channel):
        self.rabbit_channel = channel
        self.rabbit_channel.add_on_close_callback(self.on_channel_close)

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
HANDLER += (
    """
    def close_connection(self):
        if True:
"""
    + patch.END
    + """
    def on_message(self, unused_channel, basic_deliver, properties, body):
        try:
            if True:
"""
    + patch.WRITTEN
    + """        except BaseException as e:
"""
    + patch.WRITE_FAILED
    + """
    def parse_device_info(self):
        if True:
            if True:
                if True:
                    if True:
"""
    + patch.CONSUME.format(queue="callsign")
    + patch.CONSUME.format(queue="uid")
    + """
    def handle_cot(self, event):
        if event and not self.uid:
            self.parse_device_info(event)
            with self.app.app_context():
"""
    + patch.PUBLISH
)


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


def test_a_failed_write_does_not_end_the_session_on_the_brokers_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope: dict = {}
    exec(  # noqa: S102
        compile(patch.patch_eud_handler(HANDLER), "synthetic-EudHandler.py", "exec"),
        {"sqlalchemy": None},
        scope,
    )
    channel = _load("opentakserver.ftx_channel", ROOT / "ftx_channel.py")
    monkeypatch.setitem(sys.modules, "opentakserver", types.ModuleType("opentakserver"))
    monkeypatch.setitem(sys.modules, "opentakserver.ftx_channel", channel)

    class Dead:
        def send(self, _body: bytes) -> None:
            raise BrokenPipeError(32, "Broken pipe")

        def shutdown(self, _how: int) -> None:
            raise OSError(107, "Transport endpoint is not connected")

    handler = scope["EudHandler"]()
    handler.request, handler.callsign = Dead(), "BRAVO-1"
    handler.logger = logging.getLogger("test")
    handler.close_connection = lambda: pytest.fail("ended on the broker's thread")
    handler.on_message(None, None, None, {"cot": "<event/>"})  # raises nothing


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


def test_the_eud_handler_keeps_its_broker_calls_on_the_loop() -> None:
    """Phones went silent after reconnecting: see ftx_channel.py."""
    out = patch.patch_eud_handler(HANDLER)
    assert out.count("LoopChannel(") == 1
    # After upstream's own assignment, before it adds the close callback.
    assert out.index("self.rabbit_channel = channel") < out.index("LoopChannel(")
    assert out.index("LoopChannel(") < out.index("add_on_close_callback")
    assert patch.patch_eud_handler(out) == out
    scope: dict = {}
    exec(compile(out, "synthetic-EudHandler.py", "exec"), {"sqlalchemy": None}, scope)  # noqa: S102
    handler = scope["EudHandler"]()

    class Connection:
        ioloop = object()

    class Channel:
        def add_on_close_callback(self, _cb: object) -> None:
            pass

    handler.rabbit_connection, handler.iothread = Connection(), object()
    handler.on_channel_close = None
    import sys
    import types

    pkg = types.ModuleType("opentakserver")
    pkg.ftx_channel = _load("ftx_channel", ROOT / "ftx_channel.py")  # type: ignore[attr-defined]
    sys.modules.setdefault("opentakserver", pkg)
    sys.modules["opentakserver.ftx_channel"] = pkg.ftx_channel  # type: ignore[attr-defined]
    try:
        channel = Channel()
        handler.on_channel_open(channel)
    finally:
        sys.modules.pop("opentakserver.ftx_channel", None)
        if sys.modules.get("opentakserver") is pkg:
            del sys.modules["opentakserver"]
    assert type(handler.rabbit_channel).__name__ == "LoopChannel"
    assert handler.rabbit_channel._channel is channel


def test_a_phones_newest_session_reads_and_an_old_one_leaves_its_routes() -> None:
    """BB-50: a phone that reconnected heard 5 of 12, then lost its routes."""
    out = patch.patch_eud_handler(HANDLER)
    compile(out, "synthetic-EudHandler.py", "exec")
    assert out.count("arguments=ftx_newest_first()") == 2
    assert "self.unbind_rabbitmq_queues()" not in out and out.count("end_session(") == 1
    assert patch.patch_eud_handler(out) == out


def test_a_session_hangs_up_before_it_waits_for_the_broker() -> None:
    """BB-112: the broker's thread can be stuck sending to the phone that left."""
    out = patch.patch_eud_handler(HANDLER)
    ending = out[out.index("def close_connection") :]
    assert ending.index("ftx_hang_up(self.request)") < ending.index("end_session(")
    # A node that has the earlier build's part of this gets the rest.
    earlier = out.replace(patch.LET_GO, "", 1)
    assert earlier != out and patch.patch_eud_handler(earlier) == out


def _early_handler(sent: list, warned: list) -> object:
    """Return a patched handler whose phone is known once it sends a position."""
    import contextlib
    import types

    out = patch.patch_eud_handler(HANDLER)
    assert patch.patch_eud_handler(out) == out
    session = types.SimpleNamespace(close=lambda: None)
    db = types.SimpleNamespace(
        session=session, engine=types.SimpleNamespace(dispose=lambda: None)
    )
    scope: dict = {}
    names = {"sqlalchemy": None, "db": db}
    exec(compile(out, "synthetic-EudHandler.py", "exec"), names, scope)  # noqa: S102
    handler = scope["EudHandler"]()
    handler.uid, handler.is_ssl = None, True
    handler.app = types.SimpleNamespace(app_context=contextlib.nullcontext)
    handler.logger = types.SimpleNamespace(warning=warned.append)

    def identify(event: str) -> None:
        if event.startswith("position"):
            handler.uid = "PHONE-1"

    handler.parse_device_info = identify
    handler.ftx_arrived = True  # test_ftx_presence.py covers the arrival
    handler.ftx_fixed = True
    handler.publish_cot = lambda event: sent.append((handler.uid, event))
    return handler


def test_each_event_is_checked_for_a_position_until_one_comes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A phone may say who it is first, and where it is minutes later."""
    import types

    asked: list = []

    def note_fix(_handler: object, event: str) -> bool:
        asked.append(event)
        return event == "position 2"

    fake = types.ModuleType("opentakserver.ftx_presence")
    fake.note_fix = note_fix  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "opentakserver", types.ModuleType("opentakserver"))
    monkeypatch.setitem(sys.modules, "opentakserver.ftx_presence", fake)
    handler = _early_handler([], [])
    handler.ftx_fixed = False  # type: ignore[attr-defined]
    for event in ("chat", "position 1", "position 2", "position 3"):
        handler.handle_cot(event)  # type: ignore[attr-defined]
    assert asked == ["position 1", "position 2"]


def test_a_message_sent_before_the_first_position_is_kept() -> None:
    """BB-57: an iPhone's first chat came 27 s after joining and was lost."""
    sent: list = []
    handler = _early_handler(sent, [])
    handler.handle_cot("chat 1")  # type: ignore[attr-defined]
    handler.handle_cot("chat 2")  # type: ignore[attr-defined]
    assert sent == []
    handler.handle_cot("position")  # type: ignore[attr-defined]
    handler.handle_cot("chat 3")  # type: ignore[attr-defined]
    # The position goes first, so receivers know the sender; each event once.
    assert sent == [("PHONE-1", e) for e in ("position", "chat 1", "chat 2", "chat 3")]


def test_a_phone_that_never_says_who_it_is_cannot_fill_memory() -> None:
    sent: list = []
    warned: list = []
    handler = _early_handler(sent, warned)
    for n in range(patch.EARLY_EVENTS + 2):
        handler.handle_cot(f"chat {n}")  # type: ignore[attr-defined]
    handler.handle_cot("position")  # type: ignore[attr-defined]
    assert len(sent) == patch.EARLY_EVENTS + 1 and len(warned) == 2
    assert sent[1] == ("PHONE-1", "chat 2")
