"""B-24. Exercise the same membership repair on the two FTX roles."""

import json
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec/ftx_mesh.py"
CONFIG = ("first", "second")
UP = ["UP", "LOWER_UP"]


def member(
    name: str, flags: list[str] | None, master: str | None = "bat0"
) -> dict[str, object]:
    return dict(ifname=name, flags=flags, master=master)


@pytest.mark.parametrize(
    "first",
    [
        member("first", UP),
        member("first", ["UP"]),
        member("first", None),
        member("first", [], "br0"),
    ],
)
def test_no_change_on_medium_loss_unknown_or_another_master(
    first: dict[str, object],
) -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    assert repair(CONFIG, [first, member("second", UP)]) == []


def test_do_not_remove_last_link_or_touch_unlisted_interfaces() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    assert repair(CONFIG, [member("first", []), member("other", UP)]) == []
    assert repair(CONFIG, [member("first", UP), member("other", [])]) == []


def anchored(*links: dict[str, object]) -> list[dict[str, object]]:
    anchor = runpy.run_path(str(SCRIPT))["ANCHOR"]
    return [member(anchor, UP), *links]


def test_shutdown_then_return(tmp_path: Path) -> None:
    script = runpy.run_path(str(SCRIPT))
    manifest = tmp_path / "node.json"
    manifest.write_text(json.dumps({"mesh_links": CONFIG}))
    calls = []
    links = anchored(member("first", []), member("second", UP))

    def repair(manifest, read, update):  # noqa: ANN001, ANN202
        script["reconcile"](manifest, read, update, lambda: script["ANCHOR"])

    repair(manifest, lambda: links, calls.append)
    assert calls == [[CONFIG[0], "nomaster"]]
    links[1] = member(CONFIG[0], ["UP"], None)
    calls.clear()
    repair(manifest, lambda: links, calls.append)
    assert not calls
    links[1] = member(CONFIG[0], UP, None)
    repair(manifest, lambda: links, calls.append)
    assert calls == [[CONFIG[0], "master", links[2]["master"]]]


def test_peer_carrier_loss_is_not_packet_loss() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    peer = member(CONFIG[0], ["UP", "NO-CARRIER"])
    assert repair(CONFIG, [peer, member(CONFIG[1], UP)]) == [[CONFIG[0], "nomaster"]]


#: A link the kernel holds dormant, as while its supplicant authenticates:
#: lower layer up, not running, so ip prints both (iproute2 print_link_flags).
DORMANT = ["NO-CARRIER", "BROADCAST", "MULTICAST", "UP", "LOWER_UP"]


def test_a_dormant_link_is_neither_joined_nor_a_survivor() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    # Out of bat0: it is not joined until it runs.
    assert repair(CONFIG, [member(CONFIG[0], DORMANT, None)]) == []
    # In bat0 beside a running link: it leaves, as any link without carrier.
    links = [member(CONFIG[0], DORMANT), member(CONFIG[1], UP)]
    assert repair(CONFIG, links) == [[CONFIG[0], "nomaster"]]
    # In bat0 alone: it is the last link, so it stays, and it does not make
    # itself the survivor that lets it be removed (it left, joined and left
    # again on every run).
    links = [member(CONFIG[0], DORMANT), member(CONFIG[1], ["NO-CARRIER", "UP"])]
    assert repair(CONFIG, links) == []


def test_nothing_joins_bat0_before_the_anchor(tmp_path: Path) -> None:
    """A member added before the anchor would take the originator address."""
    script = runpy.run_path(str(SCRIPT))
    manifest = tmp_path / "node.json"
    manifest.write_text(
        json.dumps({"mesh_links": ["mesh0"], "uplink_interface": "eth0"})
    )
    links = [member("mesh0", UP, None), member("eth0", UP, None)]
    calls: list[list[str]] = []
    script["reconcile"](manifest, lambda: links, calls.append, lambda: None)
    assert calls == []
    links.append(member(script["ANCHOR"], UP))
    script["reconcile"](manifest, lambda: links, calls.append, lambda: script["ANCHOR"])
    # The cable is a configured member too, not only the radios.
    assert calls == [["mesh0", "master", "bat0"], ["eth0", "master", "bat0"]]


def test_a_member_that_took_primary_rejoins_after_the_anchor(tmp_path: Path) -> None:
    script = runpy.run_path(str(SCRIPT))
    manifest = tmp_path / "node.json"
    manifest.write_text(
        json.dumps({"mesh_links": ["mesh0"], "uplink_interface": "eth0"})
    )
    links = anchored(member("mesh0", UP), member("eth0", UP))
    calls: list[list[str]] = []
    script["reconcile"](manifest, lambda: links, calls.append, lambda: "mesh0")
    assert calls == [
        ["mesh0", "nomaster"],
        ["eth0", "nomaster"],
        ["mesh0", "master", "bat0"],
        ["eth0", "master", "bat0"],
    ]
    calls.clear()
    script["reconcile"](manifest, lambda: links, calls.append, lambda: None)
    assert calls == [], "an unknown primary changes nothing"


@pytest.mark.parametrize(
    ("stdout", "code", "expected"),
    [
        (
            "[B.A.T.M.A.N. adv 2025.5, MainIF/MAC: bat0anchor/02:00:00:00:01:03 "
            "(bat0/02:00:00:00:01:02 BATMAN_IV)]\n",
            0,
            "bat0anchor",
        ),
        (
            "Error - interface bat0 is not present or not a batman-adv interface\n",
            1,
            None,
        ),
        ("", 0, None),
    ],
)
def test_primary_interface_reads_batctl(
    monkeypatch: pytest.MonkeyPatch, stdout: str, code: int, expected: str | None
) -> None:
    import subprocess

    script = runpy.run_path(str(SCRIPT))
    reply = subprocess.CompletedProcess([], code, stdout, "")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: reply)
    assert script["primary_interface"]() == expected


def test_a_mesh_radio_that_stays_without_carrier_is_restarted() -> None:
    """BB-7: wpa_supplicant can sit on a mesh group it no longer has."""
    stuck = runpy.run_path(str(SCRIPT))["stuck"]
    down = member("wmesh0", ["UP", "NO-CARRIER"], None)
    ages = {"wmesh0": 90.0}
    assert stuck(["wmesh0"], [down], ages.get) == ["wmesh0"]
    # Still starting, stopped on purpose, joined, or not fitted: left alone.
    assert stuck(["wmesh0"], [down], {"wmesh0": 20.0}.get) == []
    assert stuck(["wmesh0"], [down], {}.get) == []
    assert stuck(["wmesh0"], [member("wmesh0", UP)], ages.get) == []
    assert stuck(["wmesh0"], [], ages.get) == []


# --- the route to the host, for the map sync (FML-ADR-092) ----------------------

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/radio"
HOST_ORIGINATOR = "12:50:52:59:c6:bc"  # the one originator in the recording


def test_the_best_route_s_interface_is_read_from_a_recorded_table() -> None:
    script = runpy.run_path(str(SCRIPT))
    table = (FIXTURES / "batctl-originators.txt").read_text()
    assert script["originator_interface"](table, HOST_ORIGINATOR) == "wlan0"
    assert script["originator_interface"](table, "02:00:00:00:00:99") is None
    # Only the best route ("*") counts, whichever line comes first.
    second = " ".join(
        ["  ", HOST_ORIGINATOR, "0.100s", "(200)", "02:00:00:00:00:02", "[    halow0]"]
    )
    worse_first = table.replace("[B.A.T", second + "\n[B.A.T", 1)
    assert script["originator_interface"](worse_first, HOST_ORIGINATOR) == "wlan0"


def test_the_route_interface_needs_the_host_s_originator() -> None:
    script = runpy.run_path(str(SCRIPT))
    table = (FIXTURES / "batctl-originators.txt").read_text()
    asked: list[tuple[str, ...]] = []

    def batctl(*args: str) -> str | None:
        asked.append(args)
        if args[0] == "translate":
            return HOST_ORIGINATOR.upper() + "\n"
        return table

    assert script["route_interface"]("10.77.0.1", batctl) == "wlan0"
    assert asked == [("translate", "10.77.0.1"), ("originators",)]
    # batctl could not resolve the host, or answered nothing a MAC.
    assert script["route_interface"]("10.77.0.1", lambda *a: None) is None
    assert script["route_interface"]("10.77.0.1", lambda *a: "Error\n") is None


def test_only_an_access_node_publishes_its_route_to_the_host(tmp_path: Path) -> None:
    script = runpy.run_path(str(SCRIPT))
    path = tmp_path / "run" / "route-to-host.json"
    access = {"role": "access", "authority": "10.77.0.1"}
    script["publish_route"](access, path, lambda host: "wlan0", lambda: 123.5)
    assert json.loads(path.read_text()) == {"interface": "wlan0", "boottime": 123.5}
    assert path.stat().st_mode & 0o777 == 0o644  # read by user ftx-setup
    # Unknown is written too, so the sync waits now rather than on a stale route.
    script["publish_route"](access, path, lambda host: None, lambda: 130.0)
    assert json.loads(path.read_text())["interface"] is None
    path.unlink()
    host = {"role": "authority", "authority": "10.77.0.1"}
    script["publish_route"](host, path, lambda host: "wlan0", lambda: 1.0)
    assert not path.exists()


# --- a change that fails part-way, and commands that hang (hunt mesh 6, 7) ----


def test_a_change_that_fails_mid_reorder_leaves_every_member_joined(
    tmp_path: Path,
) -> None:
    """One refused `ip link set` used to stop the run with the radios detached."""
    import subprocess

    script = runpy.run_path(str(SCRIPT))
    manifest = tmp_path / "node.json"
    manifest.write_text(json.dumps({"mesh_links": CONFIG, "uplink_interface": "eth0"}))
    masters = {script["ANCHOR"]: "bat0", CONFIG[0]: "bat0", CONFIG[1]: "bat0"}
    masters["eth0"] = "bat0"
    refuse = [[CONFIG[1], "nomaster"], [CONFIG[0], "master", "bat0"]]
    done: list[list[str]] = []

    def read() -> list[dict[str, object]]:
        return [member(n, UP, m) for n, m in masters.items()]

    def update(args: list[str]) -> None:
        if args in refuse:
            refuse.remove(args)  # once each: the next try works
            raise subprocess.CalledProcessError(2, ["ip", "link", "set", *args])
        done.append(args)
        masters[args[0]] = args[2] if args[1] == "master" else None

    failed = script["reconcile"](manifest, read, update, lambda: CONFIG[0])
    assert failed == [[CONFIG[1], "nomaster"], [CONFIG[0], "master", "bat0"]]
    # The pass after the reorder put back the member whose return was refused.
    assert done[-1] == [CONFIG[0], "master", "bat0"]
    assert all(m == "bat0" for m in masters.values())
    # A clean run reports nothing.
    assert script["reconcile"](manifest, read, update, lambda: None) == []


def test_every_command_has_a_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    script = runpy.run_path(str(SCRIPT))
    limits: dict[str, object] = {}

    def run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        limits[" ".join(cmd[:2])] = kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(
        subprocess, "check_output", lambda cmd, **kw: run(cmd, **kw).stdout
    )
    script["apply"](["mesh0", "nomaster"])
    script["inventory"]()
    script["supplicant_age"]("mesh0")
    script["restart"]("mesh0")
    script["primary_interface"]()
    assert limits == {
        f"{script['IP']} link": script["IP_TIMEOUT_S"],
        f"{script['IP']} -j": script["IP_TIMEOUT_S"],
        f"{script['SYSTEMCTL']} show": script["SYSTEMCTL_TIMEOUT_S"],
        f"{script['SYSTEMCTL']} restart": script["SYSTEMCTL_TIMEOUT_S"],
        f"{script['BATCTL']} meshif": script["BATCTL_TIMEOUT_S"],
    }


def test_a_command_that_hangs_reads_as_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    script = runpy.run_path(str(SCRIPT))

    def hang(cmd: list[str], **kw: object) -> None:
        raise subprocess.TimeoutExpired(cmd, float(kw["timeout"]))  # type: ignore[arg-type]

    monkeypatch.setattr(subprocess, "run", hang)
    assert script["supplicant_age"]("mesh0") is None  # so it is not restarted
    assert script["primary_interface"]() is None  # so nothing is reordered
    script["restart"]("mesh0")  # said, not raised: reconcile still runs


def test_the_mesh_unit_cannot_hang_forever() -> None:
    # systemd.service(5), TimeoutStartSec=: "except when Type=oneshot is used,
    # in which case the timeout is disabled by default".
    unit = SCRIPT.parent / "templates/units/ftx-mesh.service"
    lines = unit.read_text().splitlines()
    assert "Type=oneshot" in lines
    limit = [x.split("=", 1)[1] for x in lines if x.startswith("TimeoutStartSec=")]
    assert limit and limit[0] not in ("", "0", "infinity")


def test_a_cable_is_cheapest_then_the_wifi_radio_then_halow() -> None:
    """Cable first (Program Owner, 2026-12-22), and the ALFA link before HaLow.

    BATMAN_IV scores loss, not speed: two clean radio links tie, and HaLow
    carried about 4 Mbit/s beside about 100 on the ALFA link (2026-12-25).
    """
    script = runpy.run_path(str(SCRIPT))
    node = {
        "mesh_links": ["wmesh0", "halow0", "wlan9"],
        "mesh_drivers": {"wmesh0": "mt76x2u", "halow0": "morse", "wlan9": "mt76x2u"},
    }
    penalties = script["radio_penalties"](node)
    assert 0 < penalties["wmesh0"] < penalties["halow0"] < 255
    wifi, halow = str(penalties["wmesh0"]), str(penalties["halow0"])
    held = {"wmesh0": "0", "halow0": halow, "wlan9": "0", "eth0": "0"}
    asked: list[tuple[str, ...]] = []

    def batctl(name: str, *args: str) -> str | None:
        asked.append((name, *args))
        if args:
            held[name] = args[0]
        return held[name]

    links = [member(n, UP) for n in ("wmesh0", "halow0", "eth0")]
    links.append(member("wlan9", UP, None))  # not in bat0: nothing to set
    assert script["prefer_faster"](penalties, links, batctl) == []
    assert held == {"wmesh0": wifi, "halow0": halow, "wlan9": "0", "eth0": "0"}
    assert ("halow0", halow) not in asked  # already right: read, not written
    refused = script["prefer_faster"]({"wmesh0": 30}, links, lambda *_: None)
    assert refused == ["wmesh0"]


def test_the_halow_driver_is_the_one_the_renderer_writes() -> None:
    sys.path.insert(0, str(SCRIPT.parent))
    import ftx_render

    script = runpy.run_path(str(SCRIPT))
    assert script["HALOW_DRIVER"] == ftx_render.MESH_DRIVERS["halow"]
