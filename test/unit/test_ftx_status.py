"""Tests for os/ftx-2027-iec/ftx_status.py, the FTX node status page.

The rule pinned here is AGENTS.md characteristic failure 5: a check that cannot
answer says ``unknown``. It never says ``ok``.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import socket
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_status", ROOT / "os" / "ftx-2027-iec" / "ftx_status.py"
)
assert _spec is not None and _spec.loader is not None
st = importlib.util.module_from_spec(_spec)
sys.modules["ftx_status"] = st
_spec.loader.exec_module(st)


def boom() -> str:
    raise RuntimeError("cannot tell")


def test_configured_mesh_presence_reaches_status(tmp_path: Path) -> None:
    root = tmp_path / "net"
    node = {"mesh_links": ["test0", "test1"]}
    for available, expected in (
        (None, ["unknown", "unknown"]),
        ("test0", ["ok", "bad"]),
        ("test1", ["ok", "ok"]),
    ):
        if available:
            (root / available).mkdir(parents=True)
        readings = st.mesh_presence(node, root)
        path = st.write(node, readings, tmp_path / "www")
        rows = json.loads(path.read_text())["checks"]
        # Legacy manifests still show presence separately from driver status.
        assert [r["state"] for r in rows[::2]] == expected
        assert [r["state"] for r in rows[1::2]] == ["unknown"] * len(expected)
    assert st.mesh_presence({}, root) == []


def test_a_check_that_raises_or_answers_nonsense_is_unknown() -> None:
    out = st.evaluate([("a", boom), ("b", lambda: "fine"), ("c", lambda: "ok")])
    assert [r["state"] for r in out] == ["unknown", "unknown", "ok"]


def test_unit_check_is_unknown_without_systemctl(monkeypatch: object) -> None:
    def no_systemctl(*_a: object, **_k: object) -> None:
        raise FileNotFoundError("/usr/bin/systemctl")

    monkeypatch.setattr(st.subprocess, "run", no_systemctl)
    assert st.unit_active("ftx-martin.service")() == "unknown"


def test_tcp_check_sees_an_open_and_a_closed_port() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    assert st.tcp_open("127.0.0.1", port)() == "ok"
    srv.close()
    assert st.tcp_open("127.0.0.1", port)() == "bad"


def test_clock_before_this_software_existed_is_bad() -> None:
    assert st.clock_plausible(lambda: datetime(2000, 1, 1, tzinfo=UTC))() == "bad"
    assert st.clock_plausible(lambda: datetime(2027, 1, 20, tzinfo=UTC))() == "ok"


def test_checks_follow_the_node_role() -> None:
    labels = [c[0] for c in st.checks_for({"role": "access", "lora": False}, "x")]
    assert "TAK server process" not in labels and "Meshtastic gateway" not in labels
    labels = [c[0] for c in st.checks_for({"role": "authority", "lora": True}, "x")]
    assert "TAK server process" in labels and "Meshtastic gateway" in labels


def test_status_file_is_written_whole(tmp_path: Path) -> None:
    f = st.write(
        {"node": "mule-a", "role": "authority"},
        [{"label": "x", "state": "ok"}],
        tmp_path,
    )
    doc = json.loads(f.read_text())
    assert doc["node"] == "mule-a" and doc["checks"][0]["state"] == "ok"
    assert not (tmp_path / ".status.json.tmp").exists()


def test_a_restart_in_the_last_hour_shows_on_the_status_page(tmp_path: Path) -> None:
    state = tmp_path / "heal.json"
    now = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)
    check = st.no_recent_restarts(state, lambda: now)
    assert check() == "unknown"  # the health check has not run yet
    state.write_text(json.dumps({"restarts": []}))
    assert check() == "ok"
    old = {"unit": "opentakserver.service", "at": "2027-01-20T10:30:00+00:00"}
    state.write_text(json.dumps({"restarts": [old]}))
    assert check() == "ok"
    new = {"unit": "opentakserver.service", "at": "2027-01-20T11:30:00+00:00"}
    state.write_text(json.dumps({"restarts": [old, new]}))
    assert check() == "bad"


def test_access_nodes_watch_the_host_and_the_host_watches_approved_nodes(
    tmp_path: Path,
) -> None:
    access = {"role": "access", "authority": "10.77.0.1", "network": "10.77.0.0/24"}
    assert st.peers(access) == [("TAK host", "10.77.0.1")]
    reg = tmp_path / "nodes.json"
    host = {"role": "authority", "authority": "10.77.0.1", "network": "10.77.0.0/24"}
    assert st.peers(host, reg) == []  # nothing approved yet
    reg.write_text(
        json.dumps(
            {
                "nodes": {
                    "t1": {"code": "1", "asked": 0, "index": 3},
                    "t2": {"code": "2", "asked": 0, "index": None},  # waiting
                    "t3": {"code": "3", "asked": 0, "index": 2},
                }
            }
        )
    )
    assert st.peers(host, reg) == [("mule-2", "10.77.0.2"), ("mule-3", "10.77.0.3")]


def test_a_link_that_goes_down_shows_since_when_until_it_comes_back(
    tmp_path: Path,
) -> None:
    state = tmp_path / "links.json"
    up = {"10.77.0.2": True}
    clock = {"t": 1_800_000_000.0}

    def run() -> list[dict[str, str]]:
        return st.link_checks(
            [("mule-2", "10.77.0.2")],
            state,
            lambda a: lambda: "ok" if up[a] else "bad",
            lambda: clock["t"],
        )

    (r,) = run()
    assert r["state"] == "ok" and "note" not in r
    up["10.77.0.2"] = False
    (r,) = run()
    first = r["note"]
    assert r["state"] == "bad" and first.startswith("down since ")
    clock["t"] += 3600  # an hour later it still says when it went down
    (r,) = run()
    assert r["note"] == first
    up["10.77.0.2"] = True
    (r,) = run()
    assert r["state"] == "ok" and json.loads(state.read_text()) == {}


def test_a_link_check_against_a_real_port(tmp_path: Path) -> None:
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        (r,) = st.link_checks(
            [("mule-2", "127.0.0.1")],
            tmp_path / "l.json",
            lambda a: st.tcp_open(a, port),
        )
    assert r["state"] == "ok"


def test_same_interface_different_mesh_driver(tmp_path: Path) -> None:
    """Replay two USB adapters under the same synthetic interface name."""
    root = tmp_path / "net"
    name = "test1"
    module = root / name / "device" / "driver" / "module"
    module.parent.mkdir(parents=True)
    node = {"mesh_links": [name], "mesh_drivers": {name: "mt76x2u"}}
    for driver, expected in (
        (None, "unknown"),
        ("mt76x2u", "ok"),
        ("rtw88_8812au", "bad"),
        ("morse", "bad"),
    ):
        if driver:
            module.symlink_to(tmp_path / driver)
        rows = st.mesh_presence(node, root)
        assert [row["state"] for row in rows] == ["ok", expected]
        if driver:
            module.unlink()
    assert [row["state"] for row in st.mesh_presence(node, tmp_path / "absent")] == [
        "unknown",
        "unknown",
    ]


def test_malformed_driver_expectation_cannot_pass(tmp_path: Path) -> None:
    name = "test0"
    module = tmp_path / name / "device" / "driver" / "module"
    module.parent.mkdir(parents=True)
    module.symlink_to(tmp_path / "mt76x2u")
    for drivers in (None, {}, [], {name: False}, {name: ""}):
        rows = st.mesh_presence(
            {"mesh_links": [name], "mesh_drivers": drivers}, tmp_path
        )
        assert [row["state"] for row in rows] == ["ok", "unknown"]


def test_the_host_shows_whether_its_clock_was_confirmed(tmp_path: Path) -> None:
    state = tmp_path / "clock.json"
    assert st.clock_confirmed(state)() == "unknown"
    for source, want in (
        ("network", "ok"),
        ("phones", "ok"),
        ("administrator", "ok"),
        ("none", "bad"),
    ):
        state.write_text(json.dumps({"source": source}))
        assert st.clock_confirmed(state)() == want
    names = [n for n, _ in st.checks_for({"role": "authority"}, "10.77.0.1")]
    assert "Clock confirmed" in names
    assert "Clock confirmed" not in [
        n for n, _ in st.checks_for({"role": "access"}, "10.77.0.1")
    ]


def test_a_host_that_took_over_shows_whether_its_blocklist_was_current(
    tmp_path: Path,
) -> None:
    record = tmp_path / "takeover.json"
    assert st.takeover_blocks(record)() == "unknown"
    for value, want in (("current", "ok"), ("older", "bad"), ("unknown", "unknown")):
        record.write_text(json.dumps({"epoch": 2, "blocked_list": value}))
        assert st.takeover_blocks(record)() == want


def test_the_host_shows_a_callsign_two_devices_tried(tmp_path: Path) -> None:
    report = tmp_path / "callsign-conflicts.json"
    now = 1_800_000_000.0
    assert st.callsigns_unique(report, lambda: now)() == "ok"
    report.write_text(json.dumps([{"callsign": "BRAVO-1", "at": now - 60}]))
    assert st.callsigns_unique(report, lambda: now)() == "bad"
    assert st.callsigns_unique(report, lambda: now + 3600)() == "ok"
    report.write_text("not json")
    assert st.callsigns_unique(report, lambda: now)() == "unknown"
    names = [n for n, _ in st.checks_for({"role": "authority"}, "10.77.0.1")]
    assert "No callsign used by two devices" in names


def _systemctl(monkeypatch: object, state: str, sub: str, restarts: int) -> None:
    out = f"ActiveState={state}\nSubState={sub}\nNRestarts={restarts}\n"
    monkeypatch.setattr(
        st.subprocess,
        "run",
        lambda *a, **_k: st.subprocess.CompletedProcess(a, 0, out, ""),
    )


@pytest.mark.parametrize(
    ("state", "sub", "restarts", "expected"),
    [
        ("activating", "start-pre", 0, "unknown"),  # a first start
        ("activating", "start-pre", 1, "unknown"),
        ("activating", "auto-restart", 40, "bad"),  # BB-2: a restart loop
        ("activating", "start-pre", 40, "bad"),
        ("active", "running", 40, "ok"),  # recovered
        ("failed", "failed", 0, "bad"),
        ("inactive", "dead", 0, "bad"),
        ("", "", 0, "unknown"),
    ],
)
def test_a_restart_loop_is_bad(
    monkeypatch: object, state: str, sub: str, restarts: int, expected: str
) -> None:
    _systemctl(monkeypatch, state, sub, restarts)
    assert st.unit_active("ftx-lora-gw.service")() == expected


def test_a_mesh_radio_that_is_fitted_but_down_is_bad() -> None:
    """BB-8: presence and driver both read ok on 2026-12-18 with the mesh down."""
    point = "Interface wmesh0\n\ttype mesh point\n\tchannel 36 (5180 MHz)\n"
    up = {"ifname": "wmesh0", "flags": ["UP", "LOWER_UP"], "master": "bat0"}
    peers = "header\nwmesh0  aa:bb:cc:dd:ee:ff  0.4s\neth0  aa:bb:cc:dd:ee:01  0.1s\n"

    def state(links: object, info: object = point) -> str:
        return st.mesh_joined("wmesh0", links, info, peers)["state"]

    row = st.mesh_joined("wmesh0", [up], point, peers)
    assert (row["state"], row["note"]) == ("ok", "1 neighbour")
    # One node alone is not a fault.
    alone = st.mesh_joined("wmesh0", [up], point, "header\n")
    assert (alone["state"], alone["note"]) == ("ok", "0 neighbours")
    assert state([{**up, "flags": ["UP", "NO-CARRIER"]}]) == "bad"
    assert state([{**up, "master": None}]) == "bad"
    assert state([up], "Interface wmesh0\n\ttype managed\n") == "bad"
    assert state([]) == "bad"
    assert state(None) == "unknown"
    assert state([up], None) == "unknown"
    # Held dormant (lower layer up, not running) has not joined.
    dormant = ["NO-CARRIER", "BROADCAST", "MULTICAST", "UP", "LOWER_UP"]
    assert state([{**up, "flags": dormant}]) == "bad"
    # A radio that is gone: iw cannot read it, and the link list lacks it.
    assert state([], None) == "bad"


def test_the_standby_shows_a_refused_copy(tmp_path: Path) -> None:
    """BB-17: the refusal went to the journal only."""
    path = tmp_path / "replica-pull.json"
    path.write_text('{"refused": true, "result": "refused: older"}')
    check = st.standby_copy_ok(path)
    assert check() == "bad"
    assert st.standby_copy_ok(tmp_path / "never-fetched.json")() == "bad"
    path.write_text('{"refused": false, "result": "unchanged"}')
    assert check() == "ok"


def test_the_clock_row_says_who_set_it_and_fails_when_phones_differ(
    tmp_path: Path,
) -> None:
    """BB-26."""
    path = tmp_path / "clock.json"
    state = {"source": "administrator", "set_at": 1_800_000_000, "phones_offset": 1.2}
    path.write_text(json.dumps(state))
    assert st.clock_confirmed(path)() == "ok"
    assert st.clock_note(path).startswith("set by the administrator at ")
    path.write_text(json.dumps({**state, "phones_offset": 44.1}))
    assert st.clock_confirmed(path)() == "bad"
    assert st.clock_note(path).endswith("the phones are 44 s ahead of it")
    path.write_text(json.dumps({"source": "none"}))
    assert "setup page" in st.clock_note(path)
    path.write_text(json.dumps({"source": "network", "network": True}))
    assert st.clock_note(path) == "follows network time"
    path.write_text(json.dumps({"source": "network", "network": False}))
    assert "gone" in st.clock_note(path)


def test_a_weak_power_supply_is_shown() -> None:
    """BB-28: 20 undervoltage events in 10 minutes, and nothing on the page."""
    (now,) = st.power_row("throttled=0x50005\n")
    (before,) = st.power_row("throttled=0x50000\n")
    assert now["state"] == before["state"] == "bad"
    assert "now" in now["note"] and "since the last start" in before["note"]
    assert st.power_row("throttled=0x0\n") == [{"label": "Power supply", "state": "ok"}]
    assert st.power_row("throttled=?")[0]["state"] == "unknown"
    assert st.power_row(None) == []  # not a Raspberry Pi


@pytest.mark.parametrize(
    ("milli", "bits", "state", "says"),
    [
        ("56000", "0x0", "ok", "56 C"),
        ("76400", "0x0", "ok", "76 C, getting hot: shade it"),
        ("80100", "0x0", "bad", "80 C, too hot: shade it"),
        ("70000", "0x80008", "bad", "70 C, slowed down by heat now"),
        ("60000", "0x80000", "ok", "60 C, slowed down by heat since the last start"),
        # Slowed by weak power, which the power row reports.
        ("64000", "0x50005", "ok", "64 C"),
    ],
)
def test_the_page_shows_how_hot_a_node_is(
    milli: str, bits: str, state: str, says: str
) -> None:
    """Program Owner, 2026-12-22: "scripts to monitor thermal and power"."""
    (row,) = st.temperature_row(milli, f"throttled={bits}")
    assert row["label"] == "Temperature" and row["state"] == state
    assert row["note"].startswith(says)


def test_a_board_without_a_thermometer_has_no_temperature_row() -> None:
    assert st.temperature_row(None, None) == []
    assert st.temperature_row("hot", None)[0]["state"] == "unknown"


def test_a_node_without_maps_is_not_at_fault(tmp_path: Path) -> None:
    """BB-39: every new node showed a red row for maps nobody had installed."""
    row = {"label": st.MAPS_ROW, "state": st.maps_served(tmp_path, lambda: "bad")()}
    assert row["state"] == "unknown"
    assert st.with_notes(row)["note"] == "no maps installed yet"
    (tmp_path / "area.mbtiles").touch()
    assert st.maps_served(tmp_path, lambda: "bad")() == "bad"
    assert st.maps_served(tmp_path, lambda: "ok")() == "ok"


def test_a_standby_without_a_lora_radio_is_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-23: it hears that the host is gone only on LoRa, so it never took over."""
    timer = tmp_path / "pull.timer"
    timer.touch()
    monkeypatch.setattr(st, "PULL_TIMER", timer)
    node = {"role": "access"}
    rows = dict(st.checks_for(node, "10.77.0.1"))
    assert rows[st.STANDBY_LORA]() == "bad"
    note = st.with_notes({"label": st.STANDBY_LORA, "state": "bad"})["note"]
    assert "never takes over" in note
    assert (
        dict(st.checks_for({**node, "lora": True}, "10.77.0.1"))[st.STANDBY_LORA]()
        == "ok"
    )
    # An access node is not a standby: no row.
    timer.unlink()
    assert st.STANDBY_LORA not in dict(st.checks_for(node, "10.77.0.1"))


def test_an_access_point_that_stopped_taking_phones_is_red(tmp_path: Path) -> None:
    """Bench, 2026-12-19: hostapd's unit stayed active and the row stayed green."""
    path = tmp_path / "ap.json"
    path.write_text(
        json.dumps({"ok": False, "why": "hostapd does not answer", "checked": 1000.0})
    )
    unit_up = lambda: "ok"  # noqa: E731 - the unit alone said all was well
    assert st.ap_taking_phones(path, unit_up, now=lambda: 1010.0)() == "bad"
    path.write_text(json.dumps({"ok": True, "checked": 1000.0}))
    assert st.ap_taking_phones(path, unit_up, now=lambda: 1010.0)() == "ok"


def test_a_stale_access_point_check_is_unknown_not_green(tmp_path: Path) -> None:
    path = tmp_path / "ap.json"
    path.write_text(json.dumps({"ok": True, "checked": 1000.0}))
    late = 1000.0 + st.AP_STALE_S + 1
    assert st.ap_taking_phones(path, lambda: "ok", now=lambda: late)() == "unknown"


def test_before_the_first_access_point_check_the_unit_decides(tmp_path: Path) -> None:
    missing = tmp_path / "none.json"
    assert st.ap_taking_phones(missing, lambda: "bad")() == "bad"
    assert st.ap_taking_phones(missing, lambda: "ok")() == "ok"


def test_the_red_access_point_row_says_why_and_what_was_done(tmp_path: Path) -> None:
    path = tmp_path / "ap.json"
    path.write_text(json.dumps({"why": "the Wi-Fi radio is down", "restarts": [1, 2]}))
    assert (
        st.ap_note(path)
        == "the Wi-Fi radio is down; restarted it 2 times in 15 minutes"
    )
    path.write_text(json.dumps({"why": "hostapd does not answer", "gave_up": True}))
    assert "restart the node or replug its radio" in st.ap_note(path)


def test_every_node_shows_whether_its_wi_fi_takes_phones() -> None:
    labels = [label for label, _ in st.checks_for({"role": "access"}, "10.77.0.1")]
    assert st.AP_ROW in labels


def test_the_status_unit_cannot_hang_forever() -> None:
    # systemd.service(5), TimeoutStartSec=: "except when Type=oneshot is used,
    # in which case the timeout is disabled by default". A run that hung left
    # the page on its last answer for good, and its timer started no other.
    unit = ROOT / "os/ftx-2027-iec/templates/units/ftx-status.service"
    lines = unit.read_text().splitlines()
    assert "Type=oneshot" in lines
    limit = [x.split("=", 1)[1] for x in lines if x.startswith("TimeoutStartSec=")]
    assert limit and limit[0] not in ("", "0", "infinity")


def test_a_cut_off_node_says_to_move(tmp_path: Path) -> None:
    """The host is alive on LoRa only: this node must not take over."""
    node = {"role": "access", "authority": "10.77.0.1"}
    beat, down = tmp_path / "heartbeat.json", [{"label": "Link", "state": "bad"}]
    assert st.cut_off(node, down, beat) == []  # never heard: nothing to say
    beat.write_text('{"heard_monotonic": 100.0}')
    (row,) = st.cut_off(node, down, beat, now=lambda: 160.0)
    assert row["label"] == "Cut off from the host, LoRa only"
    assert "move to the host's Wi-Fi" in row["note"]
    assert st.cut_off(node, down, beat, now=lambda: 300.0) == []  # may be dead
    up = [{"label": "Link", "state": "ok"}]
    assert st.cut_off(node, up, beat, now=lambda: 160.0) == []
    host = {"role": "authority"}
    assert st.cut_off(host, down, beat, now=lambda: 160.0) == []


def test_the_page_says_when_the_lora_gateway_last_stood_still(tmp_path: Path) -> None:
    """BB-121: it stood for three minutes twice in a day, and no page said so."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_fml_lora_gw import gw

    path = tmp_path / "stopped.json"
    assert st.gateway_stops(path) == []  # it never stopped
    env = {"SERVICE_RESULT": "exit-code", "EXIT_CODE": "exited"}
    at = datetime(2027, 1, 23, 14, 32, tzinfo=UTC).timestamp()
    gw.note_stop(str(path), {**env, "EXIT_STATUS": str(gw.RADIO_STUCK_EXIT)}, at)
    (row,) = st.gateway_stops(path, now=lambda: at + 60)
    assert row["state"] == "bad" and row["label"] == st.GW_STOPPED_ROW
    assert "radio stopped answering" in row["note"] and "once" in row["note"]
    gw.note_stop(str(path), {"SERVICE_RESULT": "watchdog"}, at)
    (row,) = st.gateway_stops(path, now=lambda: at + st.RESTART_WINDOW_S)
    assert row["state"] == "ok"  # an hour on, it is history
    assert "stood still" in row["note"] and "2 times" in row["note"]
    path.write_text("not json")
    assert st.gateway_stops(path) == []


def test_a_node_whose_radio_hears_nothing_is_warned(tmp_path: Path) -> None:
    """B-41: a standby with a lost antenna hears no heartbeat and could take over."""
    path = tmp_path / "radio-heard.json"
    standby = {"role": "access", "lora": True}
    assert st.radio_hears(standby, path) == []  # no gateway running
    path.write_text(json.dumps({"opened_monotonic": 100.0, "heard_monotonic": None}))
    (row,) = st.radio_hears(standby, path, now=lambda: 100.0 + st.RADIO_DEAF_S - 1)
    assert row["state"] == "ok"
    (row,) = st.radio_hears(standby, path, now=lambda: 100.0 + 14 * 60)
    assert row["state"] == "bad" and row["label"] == st.RADIO_HEARD_ROW
    assert "since the gateway started, for 14 minutes" in row["note"]
    assert "antenna" in row["note"] and "take over" in row["note"]
    path.write_text(json.dumps({"opened_monotonic": 100.0, "heard_monotonic": 800.0}))
    (row,) = st.radio_hears(standby, path, now=lambda: 900.0)
    assert row["state"] == "ok"
    # The host takes over from nobody, and may hear nobody on LoRa.
    assert st.radio_hears({"role": "authority", "lora": True}, path) == []
    assert st.radio_hears({"role": "access", "lora": False}, path) == []


def test_the_host_says_which_extras_are_on_and_an_access_node_does_not(
    tmp_path: Path,
) -> None:
    """templates/do.html tells a person that a feature is off, not their phone."""
    (tmp_path / "video.json").write_text('{"on": true}')
    assert st.extras(tmp_path)["voice"] is False
    for role, said in (("authority", True), ("access", False)):
        out = st.write({"node": "x", "role": role}, [], tmp_path / role)
        assert ("extras" in json.loads(out.read_text())) is said


@pytest.mark.parametrize("role", ["authority", "access"])
def test_it_runs_where_install_sh_puts_it(tmp_path: Path, role: str) -> None:
    """Found on a virtual node, 2027-01-01: alone there, it could not import."""
    (tmp_path / "repo").symlink_to(ROOT)
    shutil.copy(ROOT / "os/ftx-2027-iec/ftx_status.py", tmp_path)
    code = (
        "import ftx_status as s; from pathlib import Path; s.PULL_TIMER = Path('/');"
        f"node = {{'node': 'x', 'role': '{role}', 'lora': True}};"
        "s.write(node, s.standby_rows(node, []), Path('out'))"
    )
    command = [sys.executable, "-c", code]
    subprocess.run(command, cwd=tmp_path, check=True)  # noqa: S603 - our own code
    found = json.loads((tmp_path / "out/status.json").read_text())
    assert ("extras" in found) is (role == "authority")
    assert bool(found["checks"]) is (role == "access")


def test_names_need_an_answer_on_the_nodes_own_address() -> None:
    """Dnsmasq ran, but not on the node's address: phones got no names (BB-200)."""
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
        assert st.names_answered("127.0.0.1", lambda: "ok", port)() == "ok"
        assert st.names_answered("127.0.0.1", lambda: "bad", port)() == "bad"
    assert st.names_answered("127.0.0.1", lambda: "ok", port)() == "bad"
