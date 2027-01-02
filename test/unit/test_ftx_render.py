"""Tests for the FTX 2027 experimental node renderer (os/ftx-2027-iec/).

Each refusal is a mistake that would field a broken or non-compliant node, so
each is pinned with the input that triggers it, and the example deployment is
rendered whole so a template change that leaves a placeholder fails here.
"""

from __future__ import annotations

import copy
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / "os" / "ftx-2027-iec" / "examples"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses look the module up while building
    spec.loader.exec_module(mod)
    return mod


r = _load("ftx_render", ROOT / "os" / "ftx-2027-iec" / "ftx_render.py")
cfg = _load("ots_config", ROOT / "os" / "ftx-2027-iec" / "ots_config.py")


def _failover() -> object:
    return _load("ftx_failover", ROOT / "os" / "ftx-2027-iec" / "ftx_failover.py")


def dep() -> dict:
    return yaml.safe_load((EX / "deployment.yml").read_text("utf-8"))


def node(name: str = "mule-a") -> dict:
    return yaml.safe_load((EX / "nodes" / f"{name}.yml").read_text("utf-8"))


def secrets_file(tmp_path: Path, psk: str = "example-only-passphrase") -> Path:
    p = tmp_path / "secrets.env"
    p.write_text(f"WIFI_PSK={psk}\n")
    p.chmod(0o600)
    return p


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_example_nodes_render_with_no_placeholder_left(
    tmp_path: Path, name: str
) -> None:
    out = tmp_path / "root"
    files = r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
    assert files
    for f in files:
        assert "${" not in f.read_text("utf-8"), f
    hostapd = out / "etc/hostapd/ftx.conf"
    assert hostapd.stat().st_mode & 0o077 == 0  # carries the passphrase


def test_only_the_authority_gets_the_tak_server(tmp_path: Path) -> None:
    s = r.read_secrets(secrets_file(tmp_path))
    a = r.render(dep(), node("mule-a"), s, tmp_path / "a")
    b = r.render(dep(), node("mule-b"), s, tmp_path / "b")
    assert any(f.name == "opentakserver.service" for f in a)
    assert not any(f.name == "opentakserver.service" for f in b)


def _gw_unit(tmp_path: Path, name: str) -> str:
    out = tmp_path / name
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
    return (out / "etc/systemd/system/ftx-lora-gw.service").read_text()


def test_the_authority_gateway_relays_through_the_tak_server(tmp_path: Path) -> None:
    unit = _gw_unit(tmp_path, "mule-a")
    assert "--host ots.ftx.lan" in unit
    assert "--cert /etc/fml-ftx/gw/gw.pem" in unit
    assert "--tak multicast" not in unit
    assert "--standby-while-reachable" not in unit
    # The setup wizard's refused radios and heard list (backlog B-18).
    assert "--refused-radios /etc/fml-ftx/refused-radios.txt" in unit
    assert "--heard /var/lib/fml-ftx/gw/heard.json" in unit
    # The phones' clock offsets for ftx_clock.py (Program Owner, 2026-12-18).
    assert "--clock-samples /run/fml-ftx-gw/clock-samples.json" in unit
    # Each heartbeat names the blocklist for the standby (2026-12-18).
    assert "--blocked-map /etc/fml-ftx/blocked-users.map" in unit
    clock = ROOT / "os" / "ftx-2027-iec" / "ftx_clock.py"
    assert "/run/fml-ftx-gw/clock-samples.json" in clock.read_text()


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_the_gateway_finds_its_radio_before_each_start_and_is_watched(
    tmp_path: Path, name: str
) -> None:
    # Resiliency B-22: a radio swapped in the field is taken up by ensure, and
    # a hung gateway stops pinging and is restarted.
    unit = _gw_unit(tmp_path, name)
    fr_src = (ROOT / "os" / "ftx-2027-iec" / "ftx_radio.py").read_text()
    assert f'RADIO_LINK = Path("{r.RADIO_LINK}")' in fr_src
    assert f"--dev {r.RADIO_LINK} " in unit
    (pre,) = [
        x
        for x in unit.splitlines()
        if x.startswith("ExecStartPre=") and "ftx_radio.py" in x
    ]
    assert (
        pre.startswith("ExecStartPre=+")
        and f"ensure --conf /etc/fml-ftx --link {r.RADIO_LINK}" in pre
    )
    assert "\nType=notify\n" in unit and "\nWatchdogSec=" in unit
    assert "\nRestart=always\n" in unit


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_every_node_turns_on_the_hardware_watchdog(tmp_path: Path, name: str) -> None:
    out = tmp_path / name
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
    conf = (out / "etc/systemd/system.conf.d/50-ftx-watchdog.conf").read_text()
    lines = [x for x in conf.splitlines() if x and not x.startswith("#")]
    # The Raspberry Pi watchdog's longest timeout (bcm2835_wdt.c): 15 s.
    assert lines == ["[Manager]", "RuntimeWatchdogSec=15s"]
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert install.index("systemctl daemon-reexec") < install.index(
        "systemctl daemon-reload\nfi\nunits="
    )


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_every_node_keeps_its_log_across_a_restart(tmp_path: Path, name: str) -> None:
    """BB-64: Raspberry Pi OS keeps it in memory, so a takeover left no trace."""
    out = tmp_path / name
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
    conf = (out / "etc/systemd/journald.conf.d/50-ftx-journal.conf").read_text()
    lines = [x for x in conf.splitlines() if x and not x.startswith("#")]
    assert lines == ["[Journal]", "Storage=persistent", "SystemMaxUse=200M"]


def test_a_failed_start_up_check_silences_the_host(tmp_path: Path) -> None:
    """B-37: the gate's unit and the gateway's option name the same path."""
    s = r.read_secrets(secrets_file(tmp_path))
    r.render(dep(), node("mule-a"), s, tmp_path / "a")
    units = tmp_path / "a/etc/systemd/system"
    path = r.GATE_FAILED_FILE
    gate = (units / "ftx-host-gate.service").read_text()
    assert f"\nExecStartPre=/usr/bin/rm -f {path}\n" in gate
    assert (
        "\nExecStopPost=/bin/sh -c "
        f"'[ \"$SERVICE_RESULT\" = success ] || : > {path}'\n" in gate
    )
    gateway = (units / "ftx-lora-gw.service").read_text()
    assert f"--gate-failed-file {path} " in gateway
    assert f"--address-lost-file {r.ADDRESS_LOST_FILE}" in gateway


def test_only_the_tak_host_runs_the_tak_health_check(tmp_path: Path) -> None:
    for name, wanted in (("mule-a", True), ("mule-b", False)):
        out = tmp_path / name
        r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
        timer = out / "etc/systemd/system/ftx-heal.timer"
        assert timer.exists() == wanted
        # So is the Operations page's summary: it reads the TAK database (B-116).
        assert (timer.parent / "ftx-operations.service").exists() == wanted
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert 'install -m 0755 "$HERE/ftx_heal.py"' in install
    host_units = (
        "ftx-heal.timer ftx-clock.timer ftx-replica-export.timer ftx-join-copy.path"
        " ftx-failover.timer ftx-host-gate ftx-peer"
    )
    assert f'ftx-setup ftx-operations {host_units}"' in install


def test_only_the_tak_host_sets_its_clock_from_phones(tmp_path: Path) -> None:
    for name, wanted in (("mule-a", True), ("mule-b", False)):
        out = tmp_path / name
        r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
        assert (out / "etc/systemd/system/ftx-clock.timer").exists() == wanted
        service = out / "etc/systemd/system/ftx-clock.service"
        if wanted:
            assert "/opt/fml-ftx/ftx_clock.py run" in service.read_text()
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert 'install -m 0755 "$HERE/ftx_clock.py"' in install


def test_only_the_standby_fetches_the_hosts_copy(tmp_path: Path) -> None:
    """The host writes its copy; the first client (index 2) fetches it (B-26)."""
    third = dict(node("mule-b"), index=3, address="10.77.0.3", name="mule-c")
    for name, n, export, pull in (
        ("a", node("mule-a"), True, False),
        ("b", node("mule-b"), False, True),
        ("c", third, False, False),
    ):
        out = tmp_path / name
        r.render(dep(), n, r.read_secrets(secrets_file(tmp_path)), out)
        units = out / "etc/systemd/system"
        assert (units / "ftx-replica-export.timer").exists() == export, name
        assert (units / "ftx-join-copy.path").exists() == export, name
        assert (units / "ftx-join-copy.service").exists() == export, name
        assert (units / "ftx-replica-pull.timer").exists() == pull, name
        unit = (units / "ftx-lora-gw.service").read_text()
        assert ("--refused-radios" in unit) == (export or pull)
        recovery = "ftx_replica.py recover"
        assert (recovery in unit) == pull
        if pull:
            assert unit.index(recovery) < unit.index("ftx_radio.py ensure")


def test_a_new_standby_has_a_copy_before_it_may_have_to_take_over(
    tmp_path: Path,
) -> None:
    """BB-103: the host lost soon after a takeover, and the copy was still the old."""
    r.render(dep(), node("mule-b"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    timer = tmp_path / "etc/systemd/system/ftx-replica-pull.timer"
    first = re.search(r"^OnBootSec=(\d+)s$", timer.read_text(), re.MULTILINE)
    # Time left for a slow start of the network and one more try.
    assert first and int(first[1]) <= _failover().SILENCE_S / 3


#: BB-103: until the standby holds the new host's first copy, a second loss leaves
#: nobody serving. The host starts writing it this long after its start at the latest.
FIRST_COPY_BY_S = 120


def test_a_new_host_writes_its_first_copy_within_two_minutes() -> None:
    """BB-103: the standby asked in time, and the new host had nothing to give yet."""
    unit = ROOT / "os/ftx-2027-iec/templates/units/ftx-replica-export.timer"
    text = unit.read_text()
    settings = dict(re.findall(r"^(OnBootSec|AccuracySec)=(\d+)s$", text, re.MULTILINE))
    # Without AccuracySec= systemd may wait a minute more (systemd.timer(5)).
    assert set(settings) == {"OnBootSec", "AccuracySec"}
    assert sum(map(int, settings.values())) <= FIRST_COPY_BY_S


def test_the_gateway_service_can_open_its_certificate_and_its_radio(
    tmp_path: Path,
) -> None:
    """The certificate directory is root:ftx-gw 0750; the radio is dialout's."""
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert 'install -d -m 0750 -o root -g ftx-gw "$CONF/gw"' in install
    for name in ("mule-a", "mule-b"):
        unit = _gw_unit(tmp_path, name).splitlines()
        assert [x for x in unit if x.startswith("Group=")] == ["Group=ftx-gw"]
        assert "SupplementaryGroups=dialout" in unit


def _run(*command: str, env: dict[str, str] | None = None) -> str:
    """Run a fixed command and return what it printed."""
    return subprocess.run(  # noqa: S603 - fixed commands written in this file
        command, env=env, check=True, capture_output=True, text=True
    ).stdout


def test_configuring_from_the_installed_copy_keeps_the_recorded_commit(
    tmp_path: Path,
) -> None:
    """The setup page's configure step has no git history to read (2026-12-18)."""
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    start = install.index('say "node software"')
    step = install[start : install.index('install -m 0755 "$HERE/ftx_status.py"')]
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "COMMIT").write_text("abc123\n")
    env = {"PATH": os.environ["PATH"], "PREFIX": str(tmp_path), "REPO": str(repo)}
    script = "set -eu\nsay() { :; }\n" + step
    _run("bash", "-c", script, env=env)
    assert (repo / "COMMIT").read_text() == "abc123\n"

    source = tmp_path / "source"
    for d in ("mule", "os/ftx-2027-iec", "regions", "test/bench", "tools"):
        (source / d).mkdir(parents=True)
    git = ("git", "-C", str(source), "-c", "user.name=t", "-c", "user.email=t@t")
    _run(*git, "init", "-q")
    _run(*git, "commit", "-q", "--allow-empty", "-m", "x")
    head = _run(*git, "rev-parse", "HEAD")
    env["REPO"] = str(source)
    _run("bash", "-c", script, env=env)
    assert (repo / "COMMIT").read_text() == head


def test_the_installed_copy_holds_what_the_setup_page_configure_reads() -> None:
    # The setup page's root step runs install.sh --configure from the node's
    # installed copy, and the renderer reads the region profile beside it.
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    copied = next(
        x.strip() for x in install.splitlines() if x.strip().startswith("for d in mule")
    )
    assert "regions" in copied.split()
    assert (ROOT / "regions" / "us-915" / "profile.yml").exists()
    # ... and that run must not copy the installed copy onto itself.
    assert '[ "$REPO" != "$(realpath "$PREFIX/repo"' in install


def test_units_survive_a_boot_under_systemd(tmp_path: Path) -> None:
    # Found in the systemd boot test (B-2, 2026-12-14): cot_parser exits 0 when
    # it starts before OpenTAKServer declares its exchange, and Martin exits
    # with no tile sources on a node that has no maps yet.
    out = tmp_path / "mule-a"
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), out)
    units = out / "etc/systemd/system"
    parser = (units / "cot_parser.service").read_text().splitlines()
    assert "Restart=always" in parser and "Restart=on-failure" not in parser
    martin = (units / "ftx-martin.service").read_text().splitlines()
    assert "ConditionPathExistsGlob=/var/lib/fml-ftx/maps/*.mbtiles" in martin
    setup = (ROOT / "os" / "ftx-2027-iec" / "ftx_setup.py").read_text()
    assert '"try-restart", "ftx-martin.service"' not in setup  # it starts it


def test_an_access_gateway_is_a_multicast_standby(tmp_path: Path) -> None:
    unit = _gw_unit(tmp_path, "mule-b")
    b = r.resolve_node(dep(), node("mule-b"))
    assert "--tak multicast" in unit
    assert f"--multicast-if {b.address}" in unit
    assert f"--standby-while-reachable ots.ftx.lan:{r.TAK_TLS_PORT}" in unit
    assert "--cert" not in unit  # no TAK server session from this node
    # What the status page reads to warn of a radio that hears nothing (B-41).
    assert f"--radio-heard {r.RADIO_HEARD_FILE}" in unit
    assert "--node-name mule-b" in unit  # its answer to an emergency names it
    status = _load("ftx_status_heard", ROOT / "os" / "ftx-2027-iec" / "ftx_status.py")
    assert str(status.RADIO_HEARD) == r.RADIO_HEARD_FILE


def test_gateway_relays_positions_no_faster_than_the_airtime_budget(
    tmp_path: Path,
) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    unit = (tmp_path / "etc/systemd/system/ftx-lora-gw.service").read_text()
    assert f"--pli-interval {r.LORA_PLI_INTERVAL_S}" in unit
    gw = _load("fml_lora_gw_args", ROOT / "test" / "bench" / "fml-lora-gw.py")
    assert f"--pli-spacing {r.LORA_PLI_SPACING_S}" in unit
    # Ten phones still get the 120 s the airtime was worked out for.
    t = gw.Translator("own", frozenset({"All Chat Rooms"}), "tak")
    t.pli_interval_s, t.pli_spacing_s = r.LORA_PLI_INTERVAL_S, r.LORA_PLI_SPACING_S
    t.heard_here = {f"uid-{i}": (0.0, "") for i in range(10)}
    assert t.pli_every(0.0) == 120


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_the_heartbeat_rides_the_nodes_channel_with_a_root_only_key(
    tmp_path: Path, name: str
) -> None:
    """B-26; Program Owner, 2026-12-18: signed heartbeats on a nodes-only channel."""
    s = secrets_file(tmp_path)
    s.write_text(s.read_text() + "NODES_KEY=" + "A" * 43 + "=\n")
    out = tmp_path / "root"
    r.render(dep(), node(name), r.read_secrets(s), out)
    unit = (out / "etc/systemd/system/ftx-lora-gw.service").read_text()
    assert f"LoadCredential=nodes-key:{r.NODES_KEY_FILE}" in unit
    assert "--nodes-channel ftx-nodes --heartbeat-key-file %d/nodes-key" in unit
    assert "--heartbeat-seen /var/lib/fml-ftx/gw/heartbeat-seen.json" in unit
    key = out / r.NODES_KEY_FILE.lstrip("/")
    assert key.read_text().strip() == "A" * 43 + "="
    assert key.stat().st_mode & 0o077 == 0
    # The gateway's own argument names agree with the renderer's.
    gw = _load("fml_lora_gw_hb", ROOT / "test" / "bench" / "fml-lora-gw.py")
    fr = _load("ftx_radio_hb", ROOT / "os/ftx-2027-iec/ftx_radio.py")
    assert r.NODES_CHANNEL == fr.NODES_CHANNEL and r.NODES_SECRET == fr.NODES_SECRET
    assert "--heartbeat-key-file" in Path(gw.__file__).read_text()
    # Every approved node receives the secret; only the standby the replica token.
    assert "NODES_KEY" in r.join_secrets(3, {"NODES_KEY": "x", "REPLICA_TOKEN": "y"})


def test_without_the_nodes_key_no_heartbeat_is_sent_or_accepted(tmp_path: Path) -> None:
    out = tmp_path / "root"
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), out)
    unit = (out / "etc/systemd/system/ftx-lora-gw.service").read_text()
    assert "LoadCredential" not in unit and "--nodes-channel" not in unit
    assert not (out / r.NODES_KEY_FILE.lstrip("/")).exists()


def test_access_point_channel_and_country_come_from_the_region_profile() -> None:
    d = dep()
    region = r.load_region("us-915")
    del d["wifi"]["channel"]
    ap = r.resolve_ap(d, region)
    assert (ap["country"], ap["channel"]) == (
        region["region"]["country_code"],
        region["wifi"]["ap_channel"],
    )
    d["wifi"]["channel"] = 6
    assert r.resolve_ap(d, region)["hw_mode"] == "g"
    d["wifi"]["channel"] = 13  # not a US channel, not in the profile
    with pytest.raises(r.DeploymentError, match="not permitted"):
        r.resolve_ap(d, region)


def test_dhcp_slices_never_overlap_across_nine_nodes() -> None:
    d, seen = dep(), []
    for i in range(1, 10):
        n = node("mule-b") | {"index": i, "address": f"10.77.0.{i + 1}"}
        first, last = r.dhcp_slice(r.resolve_node(d, n))
        seen.append((int(first), int(last)))
    seen.sort()
    for (_, a_last), (b_first, _) in itertools.pairwise(seen):
        assert a_last < b_first


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (lambda d, n: d["wifi"].__setitem__("psk", "x" * 12), "secret-bearing"),
        (lambda d, n: n.__setitem__("address", "10.77.0.9"), "authority node"),
        (lambda d, n: n.__setitem__("role", "gateway"), "role must be"),
        (lambda d, n: d.__setitem__("domain", "ftx.local"), "local DNS suffix"),
        (lambda d, n: d["lan"].__setitem__("prefix", "10.77.0.0/24"), "/22 or larger"),
        (lambda d, n: d["maps"][0].pop("attribution"), "attribution is required"),
        (lambda d, n: d["maps"].append(dict(d["maps"][0])), "unique"),
        (lambda d, n: d["wifi"].__setitem__("ssid", "x" * 33), "1 to 32 bytes"),
        (lambda d, n: d["meshtastic"].pop("channel_name"), "channel_name"),
        (lambda d, n: d["meshtastic"].update(frequency="x"), "public or private"),
        (lambda d, n: n.__setitem__("index", 0), "index must be"),
    ],
)
def test_refusals(mutate: object, match: str) -> None:
    d, n = copy.deepcopy(dep()), copy.deepcopy(node())
    mutate(d, n)
    with pytest.raises(r.DeploymentError, match=match):
        r.check(d, n)


def test_secrets_file_must_be_private_and_hold_a_valid_passphrase(
    tmp_path: Path,
) -> None:
    p = secrets_file(tmp_path)
    p.chmod(0o640)
    with pytest.raises(r.DeploymentError, match="readable by group"):
        r.read_secrets(p)
    with pytest.raises(r.DeploymentError, match="8 to 63"):
        r.read_secrets(secrets_file(tmp_path, psk="short"))


def test_names_resolve_ots_to_the_authority_and_the_rest_locally(
    tmp_path: Path,
) -> None:
    out = tmp_path / "b"
    r.render(dep(), node("mule-b"), r.read_secrets(secrets_file(tmp_path)), out)
    conf = (out / "etc/dnsmasq.d/ftx.conf").read_text()
    assert "address=/ots.ftx.lan/10.77.0.1" in conf
    for name in ("maps", "enroll", "status"):
        assert f"address=/{name}.ftx.lan/10.77.0.2" in conf


def test_map_source_points_at_the_local_tile_route() -> None:
    xml = r.map_source_xml(r.resolve_maps(dep())[0], "ftx.lan")
    assert "http://maps.ftx.lan/tiles/usgs-imagery/{$z}/{$x}/{$y}" in xml


@pytest.mark.parametrize(
    ("stored", "named"), [(10, "15"), (16, "21"), (18, "21"), (22, "22")]
)
def test_a_map_is_drawn_closer_than_it_is_stored(stored: int, named: str) -> None:
    """BB-87: iTAK draws an empty grid past the deepest zoom the source names."""
    m = {**r.resolve_maps(dep())[0], "max_zoom": stored}
    parsed = ET.fromstring(r.map_source_xml(m, "ftx.lan"))  # noqa: S314 (built here)
    assert parsed.findtext("maxZoom") == named


def test_a_tile_past_the_stored_zoom_goes_to_the_close_up_service(
    tmp_path: Path,
) -> None:
    """BB-87: both map ingresses, on every node, with one pair of limits."""
    for name in ("mule-a", "mule-b"):
        out = tmp_path / name
        r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
        tiles = (out / "etc/nginx/snippets/ftx-map-service.conf").read_text()
        far, near = (b.split("\n}")[0] for b in tiles.split("location ~ ")[1:])
        assert "(?:[0-9]|1[0-3])" in far and "127.0.0.1:3000/$1" in far
        # A map that stops at zoom 12 or sooner is drawn closer too.
        assert "error_page 404 = @closer;" in far
        assert "proxy_pass http://127.0.0.1:8093;" in tiles.split("@closer {")[1]
        assert "proxy_pass http://127.0.0.1:8093;" in near
        assert "error_page 502 504 = @stored_only;" in near
        # B-63: made tiles are kept on the card, within limits, not in memory.
        portal = (out / "etc/nginx/sites-available/ftx-portal").read_text()
        zone = re.search(r"^proxy_cache_path (/var/lib/nginx/\S+)[^;]+;", portal, re.M)
        assert zone and "keys_zone=ftx_tiles:4m" in zone[0]
        assert "max_size=512m min_free=2g" in zone[0]
        assert "proxy_cache ftx_tiles;" in near and "proxy_cache_key $tile;" in near
        assert "proxy_cache_background_update on;" in near
        unit = (out / "etc/systemd/system/ftx-closeup.service").read_text()
        assert f"--most {r.CLOSER_ZOOMS} --deepest {r.CLOSEST_ZOOM}\n" in unit
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert " ftx-martin ftx-closeup " in install and " python3-pil " in install


def test_a_map_title_cannot_break_its_map_source() -> None:
    """The source goes to phones, inside their connection files too (B-7)."""
    title = 'Roads & Rivers <draft> "B"'
    m = {**r.resolve_maps(dep())[0], "title": title}
    parsed = ET.fromstring(r.map_source_xml(m, "ftx.lan"))  # noqa: S314 (built here)
    assert parsed.findtext("name") == title
    assert [c.tag for c in parsed] == [c.tag for c in ET.fromstring(  # noqa: S314
        r.map_source_xml(r.resolve_maps(dep())[0], "ftx.lan"))]  # fmt: skip


def test_an_unreadable_node_file_stops_install_before_mesh_files_go(
    tmp_path: Path,
) -> None:
    """Bug hunt: the mesh links were read in a for list, which set -e ignores.

    install.sh then removed every 15-ftx-mesh-*.network and supplicant file.
    """
    install = (ROOT / "os/ftx-2027-iec/install.sh").read_text()
    read = next(x for x in install.splitlines() if x.startswith("mesh_links=$("))
    assert "for m in $mesh_links; do" in install
    node = tmp_path / "node.json"
    script = f'set -eu\nCONF={tmp_path}\n{read}\necho "read [$mesh_links]"\n'
    node.write_text("{not json")
    broken = subprocess.run(["bash", "-c", script], capture_output=True, text=True)  # noqa: S603, S607
    assert broken.returncode != 0 and "read" not in broken.stdout
    node.write_text(json.dumps({"mesh_links": ["wlan1", "wmesh0"]}))
    good = subprocess.run(["bash", "-c", script], capture_output=True, text=True)  # noqa: S603, S607
    assert good.returncode == 0 and "read [wlan1 wmesh0]" in good.stdout


def test_whole_map_files_go_to_people_by_cable_only(tmp_path: Path) -> None:
    """Program Owner, 2026-12-22: "via Ethernet connection only"."""
    for name, cable in (("mule-a", "169.254.77.1"), ("mule-b", "169.254.77.2")):
        out = tmp_path / name
        r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
        conf = (out / "etc/nginx/sites-available/ftx-portal").read_text()
        wifi, wired = conf.split("listen 80;")
        maps = wifi.split("location /maps/ {")[1].split("\n    }")[0]
        # The other nodes still copy maps from here.
        assert "allow 10.77.0.0/24;" in maps and "deny all;" in maps
        assert "autoindex" not in maps
        assert "allow 169.254.0.0/16;\n    deny all;" in wired
        assert wired.count("allow ") == 1
        page = (out / "var/lib/fml-ftx/www/index.html").read_text()
        assert ".mbtiles" not in page
        assert f"http://{cable}/" in page and f"http://{cable}/" in wifi


def test_the_portal_offers_the_live_map_source(tmp_path: Path) -> None:
    # The Program Owner chose the node's live map source as the main ATAK path
    # (2026-12-14).
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    page = (tmp_path / "var/lib/fml-ftx/www/index.html").read_text()
    for m in r.resolve_maps(dep()):
        assert f'href="/sources/{m["id"]}.xml"' in page


def test_the_map_source_is_served_as_a_download(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    conf = (tmp_path / "etc/nginx/sites-available/ftx-portal").read_text()
    block = conf[conf.index("location /sources/ {") :]
    assert "add_header Content-Disposition attachment;" in block[: block.index("}")]


def test_participant_certificates_take_the_host_pages_lifetime(tmp_path: Path) -> None:
    """Program Owner, 2026-12-18: certificate life is the administrator's choice."""
    conf = tmp_path / "config.yml"
    conf.write_text("OTS_CA_EXPIRATION_TIME: 3650\n")
    # Infrastructure phase: the CA, server and gateways keep 10 years.
    assert cfg.apply(conf)["OTS_CA_EXPIRATION_TIME"] == 3650
    for chosen, days in ((3, 3), (7, 7), (30, 30), (90, 90), (180, 180), (365, 365)):
        assert (
            cfg.apply(conf, cfg.certificate_days(chosen))["OTS_CA_EXPIRATION_TIME"]
            == days
        )
    assert cfg.certificate_days("none") == cfg.INFRASTRUCTURE_DAYS
    for bad in (0, 1, 60, "30", 30.0, True, -7):
        with pytest.raises(SystemExit):
            cfg.certificate_days(bad)
    # The installer sets the participants' lifetime only after the CA, the
    # server certificate and the gateway's certificate are issued.
    install = (ROOT / "os/ftx-2027-iec/install.sh").read_text()
    create_ca = install.index("ots_flask ots create-ca")
    gateway = install.index('\n    gateway_cert "$gwname"\n')
    # The standby's is made there too, or it gets the participants' (BB-92).
    assert (
        gateway
        < install.index("\n    standby_gateway\n")
        < install.index('--certificate-days "$days"')
    )
    lifetime = install.index('ots_config.py" "$OTS_HOME/config.yml" --certificate-days')
    assert install.index('ots_config.py" "$OTS_HOME/config.yml"\n') < create_ca
    # Those steps are a function; what counts is where the installer calls it.
    called = install.index("\n  ots_steps\n")
    assert create_ca < called < gateway < lifetime
    # The host page's choices and ots_config.py's agree.
    su = _load("ftx_setup_cert", ROOT / "os/ftx-2027-iec/ftx_setup.py")
    offered = {int(k) for k in su.CERT_LIFETIMES if k != "none"}
    assert offered == cfg.PARTICIPANT_DAYS and "none" in su.CERT_LIFETIMES


def test_ots_config_turns_off_what_needs_the_internet(tmp_path: Path) -> None:
    p = tmp_path / "config.yml"
    p.write_text(
        yaml.safe_dump(
            {"OTS_PROFILE_MAP_SOURCES": True, "OTS_ENABLE_EMAIL": True, "KEEP": 1}
        )
    )
    conf = cfg.apply(p)
    assert conf["OTS_PROFILE_MAP_SOURCES"] is False
    assert conf["OTS_ENABLE_PLUGINS"] is False
    # Offline, the change-notice mail turns every password change into a 500.
    assert conf["SECURITY_SEND_PASSWORD_CHANGE_EMAIL"] is False
    assert conf["KEEP"] == 1
    assert yaml.safe_load(p.read_text())["OTS_ENABLE_EMAIL"] is False
    # B-61: what an iPhone sends, and all that was accepted before.
    types = yaml.safe_load(p.read_text())["ALLOWED_EXTENSIONS"]
    assert {"heic", "mov", "gpx", "docx"} <= set(types)
    assert {"zip", "jpg", "kml", "p12"} <= set(types) and "exe" not in types


def test_no_unauthenticated_cot_handler_is_rendered(tmp_path: Path) -> None:
    files = r.render(
        dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path / "a"
    )
    assert not any(f.name == "eud_handler.service" for f in files)
    unit = (tmp_path / "a/etc/systemd/system/opentakserver.service").read_text()
    assert "eud_handler.service " not in unit.split("Requires=")[1].splitlines()[0]
    boot = (tmp_path / "a/etc/systemd/system/ftx-ots-bootstrap.service").read_text()
    assert "--create-user gw_mule_a" in boot  # the gateway's certificate user


def test_access_nodes_follow_the_authority_clock(tmp_path: Path) -> None:
    s = r.read_secrets(secrets_file(tmp_path))
    r.render(dep(), node("mule-a"), s, tmp_path / "a")
    r.render(dep(), node("mule-b"), s, tmp_path / "b")
    assert "local stratum" in (tmp_path / "a/etc/chrony/conf.d/ftx.conf").read_text()
    assert "server 10.77.0.1" in (tmp_path / "b/etc/chrony/conf.d/ftx.conf").read_text()
    dns = (tmp_path / "b/etc/dnsmasq.d/ftx.conf").read_text()
    assert "dns-server,10.77.0.2,10.77.0.1" in dns


def test_a_store_that_disagrees_with_the_deployment_is_refused(tmp_path: Path) -> None:
    mb_spec = importlib.util.spec_from_file_location(
        "ftx_mbtiles_r", ROOT / "tools" / "ftx-mbtiles.py"
    )
    assert mb_spec is not None and mb_spec.loader is not None
    mb = importlib.util.module_from_spec(mb_spec)
    sys.modules["ftx_mbtiles_r"] = mb
    mb_spec.loader.exec_module(mb)
    mb.synthetic(
        tmp_path / "usgs-imagery.mbtiles", (-98.2, 38.0, -98.1, 38.1), (10, 12)
    )
    maps = r.resolve_maps(dep())[:1]  # jpg, 10-16 in the example
    with pytest.raises(r.DeploymentError, match="disagree"):
        r.check_map_stores(maps, tmp_path)
    maps[0] |= {"format": "png", "max_zoom": 12}
    r.check_map_stores(maps, tmp_path)


def test_bootstrap_creates_missing_users_with_an_unkept_password(
    monkeypatch: object,
) -> None:
    boot = _load("ots_bootstrap", ROOT / "os" / "ftx-2027-iec" / "ots_bootstrap.py")
    calls = []

    class FakeApi:
        def __init__(self, base: str) -> None:
            self.base = base

        def login(self, user: str, password: str) -> bool:
            return password != boot.DEFAULT_PASSWORD  # default already replaced

        def post(self, path: str, body: dict) -> tuple[int, dict]:
            calls.append((path, body))
            return 200, {}

    monkeypatch.setattr(boot, "Api", FakeApi)
    monkeypatch.setattr(boot, "wait_up", lambda api, s: None)
    monkeypatch.setattr(boot, "read_secret", lambda p, k: "configured-pw")
    assert boot.main(["--secrets", "x", "--create-user", "gw_mule_a"]) == 0
    ((path, body),) = calls
    assert path == "/api/user/add" and body["username"] == "gw_mule_a"
    assert body["password"] not in ("configured-pw", boot.DEFAULT_PASSWORD)


def test_the_wizard_runs_on_the_host_and_maps_sync_to_access_nodes(
    tmp_path: Path,
) -> None:
    s = r.read_secrets(secrets_file(tmp_path))
    a = r.render(dep(), node("mule-a"), s, tmp_path / "a")
    b = r.render(dep(), node("mule-b"), s, tmp_path / "b")
    names_a = {p.name for p in a}
    names_b = {p.name for p in b}
    assert "ftx-setup.service" in names_a and "ftx-setup.service" not in names_b
    assert "ftx-map-sync.timer" in names_b and "ftx-map-sync.timer" not in names_a
    for names in (names_a, names_b):
        assert {"ftx-maps-apply.path", "ftx-maps-apply.service"} <= names
    sync = (tmp_path / "b/etc/systemd/system/ftx-map-sync.service").read_text()
    assert f"--from http://{node('mule-a')['address']}" in sync
    ots = (tmp_path / "a/etc/nginx/sites-available/ftx-ots").read_text()
    block = ots.split("location /setup/ {", 1)[1].split("}", 1)[0]
    assert "proxy_pass http://127.0.0.1:8090;" in block
    join = ots.split("location /join/ {")[1].split("}")[0]
    assert "access_log off;" in join and "127.0.0.1:8090" in join
    portal = (tmp_path / "b/var/lib/fml-ftx/www/index.html").read_text()
    assert "/join/" not in portal


def test_usb_internet_is_matched_by_driver_and_never_bridged(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    text = (tmp_path / "etc/systemd/network/20-ftx-wan.network").read_text()
    wan = "\n".join(ln for ln in text.splitlines() if not ln.startswith("#"))
    match = wan[wan.index("[Match]") : wan.index("[Network]")]
    assert "Driver=" in match and "Name=" not in match
    assert "ipheth" in match and "rndis_host" in match
    assert "DHCP=ipv4" in wan and "Bridge=" not in wan


def test_blocked_accounts_are_refused_on_the_marti_api(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    conf = (tmp_path / "etc/nginx/sites-available/ftx-ots").read_text()
    assert "include /etc/fml-ftx/blocked-users.map;" in conf
    marti = conf[conf.index("listen 8443 ssl;") :]
    marti = marti[: marti.index("location /")]
    assert "if ($ftx_blocked) { return 403; }" in marti


# --- the batman-adv mesh and its radio links (backlog B-13) ------------------


def _region_root(tmp: Path, halow: bool = True, mesh_channel: object = "TBD") -> Path:
    """Copy the example's region profile, with HaLow and mesh set for a test."""
    region = dep()["region"]
    prof = yaml.safe_load((ROOT / "regions" / region / "profile.yml").read_text())
    prof["halow"]["permitted"] = halow
    prof["wifi"]["mesh_channel"] = mesh_channel
    d = tmp / "regions" / region
    d.mkdir(parents=True)
    (d / "profile.yml").write_text(yaml.safe_dump(prof))
    return tmp


def _mesh_secrets(tmp: Path) -> dict:
    p = tmp / "s.env"
    p.write_text("WIFI_PSK=example-only-passphrase\nMESH_SAE=example-mesh-pass\n")
    p.chmod(0o600)
    return r.read_secrets(p)


def _halow_dep() -> dict:
    d = dep()
    d["halow"] = {"channel": 27, "op_class": 68}  # example values for the test only
    return d


def test_every_node_joins_the_mesh_by_batman_adv_not_by_bridging_its_port(
    tmp_path: Path,
) -> None:
    out = tmp_path / "root"
    r.render(dep(), node("mule-b"), r.read_secrets(secrets_file(tmp_path)), out)
    net = out / "etc/systemd/network"
    netdev = (net / "13-ftx-bat0.netdev").read_text()
    # Both default the wrong way in systemd-networkd (networkd.conf.template).
    assert "RoutingAlgorithm=batman-iv" in netdev
    assert "BridgeLoopAvoidance=false" in netdev
    # BB-35: a phone takes its address from the node it is on.
    assert "GatewayMode=server" in netdev
    unit = out / "etc/systemd/system/dnsmasq.service.d/ftx-restart.conf"
    assert "Restart=on-failure" in unit.read_text()
    assert "Bridge=br0" in (net / "14-ftx-bat0.network").read_text()
    uplink = (net / "12-ftx-uplink.network").read_text()
    # FML-ADR-056: a wired field link is a hard interface, never a bridge port.
    # ftx_mesh.py adds it to bat0 after the anchor; networkd keeps its hands off.
    assert "KeepMaster=yes" in uplink
    # An empty port must not hold the start for 2 minutes (2026-12-19).
    link = uplink.split("[Link]")[1].split("\n[")[0]
    assert "\nRequiredForOnline=no\n" in link
    assert "\nBatmanAdvanced=" not in uplink and "\nBridge=" not in uplink
    manifest = json.loads((out / "etc/fml-ftx/node.json").read_text())
    assert manifest["uplink_interface"] == "eth0"
    # Only the anchor is a networkd member of bat0, so it is always the first.
    anchor = (net / "13-ftx-anchor.netdev").read_text()
    assert "Kind=dummy" in anchor and "Name=bat0anchor" in anchor
    assert "MTUBytes=1560" in anchor
    members = [
        f.name for f in net.iterdir() if "\nBatmanAdvanced=bat0" in f.read_text()
    ]
    assert members == ["14-ftx-anchor.network"]
    macs = {
        f: [
            x for x in (net / f).read_text().splitlines() if x.startswith("MACAddress=")
        ]
        for f in ("10-ftx-br0.netdev", "13-ftx-bat0.netdev", "13-ftx-anchor.netdev")
    }
    assert len({m[0] for m in macs.values()}) == 3, macs
    # The folder of its resolv-file must exist before it starts.
    conf = (out / "etc/dnsmasq.d/ftx.conf").read_text()
    folder = re.search(r"^resolv-file=(.+)/", conf, re.M)
    assert (
        folder and f"ExecStartPre=/usr/bin/mkdir -p {folder[1]}\n" in unit.read_text()
    )


def test_a_full_packet_on_halow_fits_what_its_card_carries() -> None:
    """It drops more than 1518 bytes after the Ethernet header (2026-12-25)."""
    card_limit = 1518
    assert r.MESH_MTU["halow"] <= card_limit


def test_a_halow_link_renders_its_mesh_profile_and_the_s1g_supplicant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not the real sizes, so a size written anywhere else shows.
    monkeypatch.setattr(r, "MESH_MTU", {"halow": 1401, "wifi": 1402})
    n = {**node("mule-b"), "mesh_links": [{"interface": "wlan1", "bearer": "halow"}]}
    out = tmp_path / "root"
    files = r.render(
        _halow_dep(), n, _mesh_secrets(tmp_path), out, root=_region_root(tmp_path)
    )
    conf = out / "etc/wpa_supplicant/wpa_supplicant-wlan1.conf"
    assert conf in files
    assert conf.stat().st_mode & 0o077 == 0  # carries the mesh passphrase
    text = conf.read_text()
    assert "channel=27" in text and "op_class=68" in text and "mode=5" in text
    # The program's default index is refused at 1 and 2 MHz (O-15, 2026-12-25).
    assert "\ts1g_prim_1mhz_chan_index=0\n" in text
    assert 'sae_password="example-mesh-pass"' in text
    assert r.mesh_id(_halow_dep()) in text
    assert dep()["name"] not in text  # the exercise's name stays off the air
    dropin = out / "etc/systemd/system/wpa_supplicant@wlan1.service.d/ftx-s1g.conf"
    assert "wpa_supplicant_s1g" in dropin.read_text()
    member = (out / "etc/systemd/network/15-ftx-mesh-wlan1.network").read_text()
    assert "KeepMaster=yes" in member and "\nBatmanAdvanced=" not in member
    assert "ConfigureWithoutCarrier" not in member.split("[Match]")[1]
    assert "\nMTUBytes=1401\n" in member
    manifest = (out / "etc/fml-ftx/node.json").read_text()
    assert '"wlan1"' in manifest


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"permitted": False}, "not marked permitted"),
        ({"no_channel": True}, "halow.channel"),
        ({"no_secret": True}, "MESH_SAE"),
    ],
)
def test_a_halow_link_is_refused_until_permitted_and_decided(
    tmp_path: Path, change: dict, why: str
) -> None:
    n = {**node("mule-b"), "mesh_links": [{"interface": "wlan1", "bearer": "halow"}]}
    d = dep() if change.get("no_channel") else _halow_dep()
    root = _region_root(tmp_path, halow=change.get("permitted", True))
    s = (
        r.read_secrets(secrets_file(tmp_path))
        if change.get("no_secret")
        else (_mesh_secrets(tmp_path))
    )
    with pytest.raises(r.DeploymentError, match=why):
        r.render(d, n, s, tmp_path / "out", root=root)


def test_the_owners_ftx_radio_decisions_apply_only_to_this_exercise() -> None:
    """Program Owner: HaLow permitted (2026-12-18), the ALFA mesh on 36 (12-25)."""
    region = r.load_region("us-915")
    assert region["halow"]["permitted"] is True
    assert region["wifi"]["mesh_channel"] == 36
    production = yaml.safe_load((ROOT / "regions/us-915/profile.yml").read_text())
    assert production["halow"]["permitted"] == "TBD"  # TBR-RF-02 stays open
    assert production["wifi"]["mesh_channel"] == "TBD"  # TBR-RF-01 stays open


def test_owner_decisions_never_override_a_decided_profile_value(
    tmp_path: Path,
) -> None:
    root = _region_root(tmp_path, mesh_channel=44)
    (root / "os/ftx-2027-iec").mkdir(parents=True)
    (root / r.OWNER_DECISIONS).write_text("us-915:\n  wifi:\n    mesh_channel: 36\n")
    with pytest.raises(r.DeploymentError, match="already decides"):
        r.load_region("us-915", root)


def test_a_wifi_mesh_link_takes_its_frequency_from_the_region_profile(
    tmp_path: Path,
) -> None:
    n = {**node("mule-b"), "mesh_links": [{"interface": "wlan2", "bearer": "wifi"}]}
    with pytest.raises(r.DeploymentError, match="mesh_channel"):
        r.render(
            dep(),
            n,
            _mesh_secrets(tmp_path),
            tmp_path / "a",
            root=_region_root(tmp_path / "x"),
        )
    out = tmp_path / "b"
    r.render(
        dep(),
        n,
        _mesh_secrets(tmp_path),
        out,
        root=_region_root(tmp_path / "y", mesh_channel=36),
    )
    text = (out / "etc/wpa_supplicant/wpa_supplicant-wlan2.conf").read_text()
    assert "frequency=5180" in text
    assert "scan_freq=5180" in text  # no look round every channel first (BB-94)
    unit = out / "etc/systemd/system/wpa_supplicant@wlan2.service.d"
    assert not (unit / "ftx-s1g.conf").exists()  # the distribution's program


@pytest.mark.parametrize(
    "links",
    [
        [{"interface": "wlan0", "bearer": "halow"}],  # the access point
        [{"interface": "wlan1", "bearer": "lte"}],
        [{"interface": "wlan1", "bearer": "halow"}] * 2,
        [{"interface": "Wlan 1", "bearer": "halow"}],
    ],
)
def test_bad_mesh_links_are_refused(links: list) -> None:
    with pytest.raises(r.DeploymentError):
        r.resolve_node(dep(), {**node("mule-b"), "mesh_links": links})


def test_dual_radio_mesh_and_absent_bearers_render(tmp_path: Path) -> None:
    links = [
        {"interface": "wlan1", "bearer": "halow"},
        {"interface": "wlan2", "bearer": "wifi"},
    ]
    root = _region_root(tmp_path, halow=True, mesh_channel=36)
    for i, configured in enumerate((links, links[:1], links[1:], [])):
        n = {**node("mule-b"), "mesh_links": configured}
        out = tmp_path / f"variant-{i}"
        r.render(_halow_dep(), n, _mesh_secrets(tmp_path), out, root=root)
        manifest = json.loads((out / "etc/fml-ftx/node.json").read_text())
        assert manifest["mesh_links"] == [link["interface"] for link in configured]
        assert manifest["mesh_drivers"] == {
            link["interface"]: r.MESH_DRIVERS[link["bearer"]] for link in configured
        }
        for link in links:
            interface = link["interface"]
            profile = out / "etc/wpa_supplicant" / f"wpa_supplicant-{interface}.conf"
            assert profile.exists() == (link in configured)
        assert (out / "etc/systemd/network/13-ftx-bat0.netdev").is_file()


def test_wifi_channel_frequencies() -> None:
    assert r.wifi_frequency_mhz(1) == 2412
    assert r.wifi_frequency_mhz(149) == 5745
    with pytest.raises(r.DeploymentError):
        r.wifi_frequency_mhz(14)


def test_each_node_has_its_own_bridge_and_mesh_addresses(tmp_path: Path) -> None:
    # Left to networkd they come from /etc/machine-id, which a cloned card
    # repeats; both bridges then share one address (mesh-hwsim.sh, 2026-12-15).
    s = r.read_secrets(secrets_file(tmp_path))
    macs = []
    for name in ("mule-a", "mule-b"):
        out = tmp_path / name
        r.render(dep(), node(name), s, out)
        for f in ("10-ftx-br0.netdev", "13-ftx-bat0.netdev"):
            text = (out / "etc/systemd/network" / f).read_text()
            macs += [
                ln.split("=", 1)[1]
                for ln in text.splitlines()
                if ln.startswith("MACAddress=")
            ]
    assert len(macs) == 4 and len(set(macs)) == 4
    assert all(int(m.split(":")[0], 16) & 0x02 for m in macs)  # locally administered


def test_browser_check_uses_existing_tls_listener(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    www = tmp_path / "var/lib/fml-ftx/www"
    portal = (www / "index.html").read_text()
    page = (www / "browser-check.html").read_text()
    nginx = (tmp_path / "etc/nginx/sites-available/ftx-ots").read_text()
    assert 'href="https://mule.local/browser-check.html"' in portal
    browser_tls = (tmp_path / "etc/nginx/snippets/ftx-browser-tls.conf").read_text()
    assert "include /etc/nginx/snippets/ftx-browser-tls.conf;" in nginx
    assert "opentakserver.pem;" in browser_tls
    assert nginx.count("opentakserver.pem;") == 2
    # BB-55: on both ports that pass on the server's API.
    assert nginx.count("location = /api/certificate { return 403; }") == 2
    assert "/join/portal" not in nginx
    assert "include /etc/nginx/snippets/ftx-map-service.conf;" in nginx
    assert "location = /ftx-map-config.json {" in nginx
    assert "location = /browser-check.html {" in nginx
    socket_block = nginx.split("location /socket.io {", 1)[1].split("}", 1)[0]
    # Derive the expected public scheme from the working API proxy.
    api_block = nginx.split("location /api {", 1)[1].split("}", 1)[0]
    scheme = next(
        line for line in api_block.splitlines() if "X-Forwarded-Proto" in line
    )
    assert scheme in socket_block
    host = next(
        line for line in socket_block.splitlines() if "set_header Host " in line
    )
    assert host.replace("header Host ", "header X-Forwarded-Host ") in socket_block
    assert "root /var/lib/fml-ftx/www;" in nginx
    assert "window.isSecureContext" in page
    assert "getCurrentPosition" in page
    assert 'addEventListener("click"' in page
    assert "<script src=" not in page
    assert "fetch(" not in page
    assert "XMLHttpRequest" not in page
    assert "sendBeacon" not in page


def test_portal_lists_all_participant_paths(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    portal = (tmp_path / "var/lib/fml-ftx/www/index.html").read_text()
    for client in ("atak", "itak", "browser"):
        assert f'id="{client}"' in portal
    assert "/join/" not in portal
    assert 'id="radio"' in portal and 'href="/away.html"' in portal
    # The browser map is https only; this page's own address sends it on.
    assert 'href="/map?participant=1"' in portal
    # B-60: a participant reads this, so no administrator's terms.
    for term in ("CA", "SSL", "8089", "OTS", "WAN", "authority", "standby"):
        assert not re.search(rf"\b{term}\b", portal), term
    assert "there is no app store here" in portal
    assert "/join/?client=radio" not in portal
    assert 'id="wintak"' in portal
    assert portal.index('id="atak"') < portal.index('id="browser"')
    assert portal.index('id="itak"') < portal.index('id="browser"')
    assert portal.index('id="wintak"') < portal.index('id="browser"')
    assert "No TAK app: the browser map" in portal


def test_authority_ingress_requires_bootstrap(tmp_path: Path) -> None:
    s = r.read_secrets(secrets_file(tmp_path))
    r.render(dep(), node("mule-a"), s, tmp_path / "a")
    r.render(dep(), node("mule-b"), s, tmp_path / "b")
    dropin = "etc/systemd/system/nginx.service.d/ftx-bootstrap.conf"
    text = (tmp_path / "a" / dropin).read_text()
    assert "Requires=ftx-ots-bootstrap.service" in text
    assert "After=ftx-ots-bootstrap.service" in text
    assert not (tmp_path / "b" / dropin).exists()


def test_bootstrap_refuses_configured_default(monkeypatch: pytest.MonkeyPatch) -> None:
    boot = _load("ots_bootstrap", ROOT / "os" / "ftx-2027-iec" / "ots_bootstrap.py")
    monkeypatch.setattr(boot, "read_secret", lambda p, k: boot.DEFAULT_PASSWORD)
    assert boot.main(["--secrets", "unused"]) == 1


def test_bootstrap_refuses_when_old_password_still_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boot = _load("ots_bootstrap", ROOT / "os" / "ftx-2027-iec" / "ots_bootstrap.py")

    class FakeApi:
        def __init__(self, base: str) -> None:
            self.base = base

        def login(self, user: str, password: str) -> bool:
            return True

        def post(self, path: str, body: dict) -> tuple[int, dict]:
            return 200, {}

    monkeypatch.setattr(boot, "Api", FakeApi)
    monkeypatch.setattr(boot, "wait_up", lambda api, seconds: None)
    monkeypatch.setattr(boot, "read_secret", lambda p, k: "configured-pw")
    assert boot.main(["--secrets", "unused"]) == 1


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_map_service_has_stable_tile_contract(tmp_path: Path, name: str) -> None:
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    nginx = tmp_path / "etc/nginx"
    snippet = (nginx / "snippets/ftx-map-service.conf").read_text()
    portal = (nginx / "sites-available/ftx-portal").read_text()
    assert "include /etc/nginx/snippets/ftx-map-service.conf;" in portal
    assert "location = /map-manifest.json {" in snippet
    assert "alias /var/lib/fml-ftx/maps/manifest.json;" in snippet
    assert "proxy_pass http://127.0.0.1:3000/$1;" in snippet
    assert '})$" {' in snippet
    # Seven, and two in each map's TileJSON location (B-8).
    maps = yaml.safe_load((tmp_path / "etc/fml-ftx/martin.yaml").read_text())
    assert snippet.count(chr(36)) == 7 + 2 * len(maps["mbtiles"]["sources"])
    assert "location /tiles/ { return 404; }" in snippet
    config = json.loads(
        (tmp_path / "var/lib/fml-ftx/www/ftx-map-config.json").read_text()
    )
    assert config == {"origin": "", "local_origin": "https://maps.ftx.lan"}


def test_map_origin_can_change_without_rebuilding_ui(tmp_path: Path) -> None:
    d = dep()
    d["browser_map_local_https"] = True
    r.render(d, node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    config = json.loads(
        (tmp_path / "var/lib/fml-ftx/www/ftx-map-config.json").read_text()
    )
    assert config["origin"] == "https://maps.ftx.lan"
    d["browser_map_local_https"] = "true"
    with pytest.raises(r.DeploymentError, match="must be a boolean"):
        r.render(d, node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)


def test_manual_install_respects_standby_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "node.yml"
    sec = secrets_file(tmp_path)
    args = [
        "check",
        "--deployment",
        str(EX / "deployment.yml"),
        "--node",
        str(path),
        "--secrets",
        str(sec),
    ]
    access = dict(node("mule-b"), index=3, address="10.77.0.3", name="mule-c")
    path.write_text(yaml.safe_dump(access))
    assert r.main(args) == 0
    marker = "example-standby-only"
    sec.write_text(sec.read_text() + f"REPLICA_TOKEN={marker}\n")
    assert r.main(args) != 0
    with pytest.raises(r.DeploymentError):
        r.render(dep(), access, r.read_secrets(sec), tmp_path / "output")
    assert not (tmp_path / "output").exists()
    path.write_text(yaml.safe_dump(node("mule-b")))
    assert r.main(args) == 0
    sec.write_text(sec.read_text() + "OTS_ADMIN_PASSWORD=example-admin\n")
    assert r.main(args) != 0
    captured = capsys.readouterr()
    assert marker not in captured.out + captured.err


def test_apply_watches_the_private_setup_recovery_file(tmp_path: Path) -> None:
    ftx_setup = _load("setup_watch", EX.parent / "ftx_setup.py")

    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    unit = tmp_path / "etc/systemd/system/ftx-maps-apply.path"
    paths = [
        line.split("=", 1)[1]
        for line in unit.read_text().splitlines()
        if line.startswith("PathExists=")
    ]
    assert "/etc/fml-ftx/" + ftx_setup.CONFIG_PENDING in paths
    assert "/var/lib/fml-ftx/setup/staging/request.json" in paths


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_role_guard_precedes_host_and_takeover(tmp_path: Path, name: str) -> None:
    n = node(name)
    r.render(dep(), n, r.read_secrets(secrets_file(tmp_path)), tmp_path)
    units = tmp_path / "etc/systemd/system"
    guarded = ["ftx-failover", "nginx"]
    gateway = (units / "ftx-lora-gw.service").read_text()
    assert ("ftx_replica.py check-role" in gateway) == (n["role"] == "authority")
    if n["role"] == "authority":
        guarded.extend(
            [
                "opentakserver",
                "cot_parser",
                "eud_handler_ssl",
                "ftx-ots-bootstrap",
                "ftx-setup",
                "ftx-operations",
                "ftx-replica-export",
                "ftx-heal",
            ]
        )
    else:
        guarded.append("ftx-replica-pull")
    for service in guarded:
        guard = units / f"{service}.service.d/ftx-role.conf"
        assert "ftx_replica.py check-role" in guard.read_text()


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_the_takeover_check_starts_during_a_role_change(
    tmp_path: Path, name: str
) -> None:
    """BB-67: held like the rest, it could not run the repair it exists for."""
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), tmp_path / "o")
    units = tmp_path / "o/etc/systemd/system"
    own = (units / "ftx-failover.service.d/ftx-role.conf").read_text()
    assert "\nExecStartPre=-+/usr/bin/python3 " in own
    other = "ftx-setup" if name == "mule-a" else "ftx-replica-pull"
    held = (units / f"{other}.service.d/ftx-role.conf").read_text()
    assert "\nExecStartPre=+/usr/bin/python3 " in held


def test_install_preserves_guards_and_flushes_before_reconciliation() -> None:
    install = (EX.parent / "install.sh").read_text()
    guard = install.index("*.service.d/ftx-role.conf; do")
    assert (
        guard
        < install.index("cmp -s", guard)
        < install.index('\npublish_rendered "$render" /\n', guard)
    )
    completed = install.index("\nunits_on $units")
    assert (
        completed
        < install.index('sync\n    python3 "$HERE/ftx_replica.py" installed-role')
        < install.index("systemctl reboot", completed)
    )
    assert "check-role" in (EX.parent / "templates/units/ftx-role.conf").read_text()


@pytest.mark.parametrize("template", ["13-ftx-bat0.netdev", "14-ftx-bat0.network"])
def test_network_install_preserves_previous_file_on_write_failure(
    tmp_path: Path, template: str
) -> None:
    import subprocess

    # Exercise the installer's own step alone, redirected into a disposable root.
    script = (EX.parent / "install.sh").read_text()
    step = script[script.index("publish_rendered() {") :]
    step = step[: step.index("\n}\n") + 3]
    call = 'publish_rendered "$render" /'
    assert f"\n{call}\n" in script
    step += call.replace(" /", ' "$root"')
    root = tmp_path / "node"
    staged = tmp_path / "staged"
    source = staged / "etc/systemd/network" / template
    source.parent.mkdir(parents=True)
    live = root / source.relative_to(staged)

    def apply(limit: str = "") -> int:
        return subprocess.run(  # noqa: S603 - repository installer step, isolated target
            [
                "/bin/bash",
                "-euc",
                "HERE=$1; render=$2; root=$3\n" + limit + step,
                "test-install",
                EX.parent,
                staged,
                root,
            ],
            check=False,
        ).returncode

    rendered = tmp_path / "rendered"
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), rendered)
    reference = rendered / source.relative_to(staged)
    previous = reference.read_bytes()
    source.write_bytes(previous)
    assert apply() == 0
    assert live.read_bytes() == previous
    mode = live.stat().st_mode
    updated = b"# revised configuration\n" + previous
    source.write_bytes(updated)
    # Reject every nonempty regular-file write in the child only.
    assert apply("ulimit -c 0; ulimit -f 0\n") != 0
    assert live.read_bytes() == previous
    assert apply() == 0
    assert live.read_bytes() == updated
    assert live.stat().st_mode == mode


def test_each_node_broadcasts_on_its_own_24_ghz_channel(tmp_path: Path) -> None:
    # Program Owner, 2026-12-18: host on the deployment's channel (6), node 2
    # on 1, node 3 on 11, then round again.
    d = dep()
    d["wifi"]["channel"] = 6
    s = r.read_secrets(secrets_file(tmp_path))
    seen = {}
    for index in (1, 2, 3, 4):
        n = node("mule-a" if index == 1 else "mule-b")
        n["index"] = index
        if index > 2:
            n["name"] = f"mule-{index}"
            n["address"] = f"10.77.0.{index}"
        out = tmp_path / str(index)
        r.render(d, n, s, out)
        text = (out / "etc/hostapd/ftx.conf").read_text()
        seen[index] = int(text.split("\nchannel=")[1].split("\n")[0])
    assert seen == {1: 6, 2: 1, 3: 11, 4: 6}


def test_node_channels_cover_the_three_and_leave_5_ghz_alone() -> None:
    ap = {"hw_mode": "g", "channel": 6, "country": "US", "ieee80211ac": 0}
    assert [r.node_ap(ap, i)["channel"] for i in range(1, 7)] == [6, 1, 11, 6, 1, 11]
    ap1 = {**ap, "channel": 1}
    assert [r.node_ap(ap1, i)["channel"] for i in (1, 2, 3)] == [1, 6, 11]
    # If the mule-to-mule mesh is ever on 2.4 GHz, on channel 11,
    # no access point takes it, not even one the deployment put there.
    assert [r.node_ap(ap, i, 11)["channel"] for i in (1, 2, 3)] == [6, 1, 6]
    ap11 = {**ap, "channel": 11}
    assert [r.node_ap(ap11, i, 11)["channel"] for i in (1, 2, 3)] == [1, 6, 1]
    assert [r.node_ap(ap, i, 36)["channel"] for i in (1, 2, 3)] == [6, 1, 11]
    five = {"hw_mode": "a", "channel": 149, "country": "US", "ieee80211ac": 1}
    assert r.node_ap(five, 2) == five


MESH_TEST = {"WIFI_PSK": "example-only-passphrase"}


def test_mesh_radios_get_names_that_do_not_depend_on_probe_order(
    tmp_path: Path,
) -> None:
    """BB-27: a HaLow HAT and a USB Wi-Fi radio can each come up as wlan1."""
    out = tmp_path / "out"
    r.render(dep(), node("mule-b"), MESH_TEST, out)
    for bearer, driver in (("halow", "morse_spi"), ("wifi", "mt76x2u")):
        name = r.MESH_NAMES[bearer]
        lines = (out / f"etc/systemd/network/10-ftx-{name}.link").read_text()
        assert f"\nDriver={driver}\n" in lines and f"\nName={name}\n" in lines
    old = {
        "name": "mule-b",
        "mesh_links": [
            {"interface": "wlan2", "bearer": "halow"},
            {"interface": "wlan1", "bearer": "wifi"},
        ],
    }
    pinned = r.pin_mesh_links(old)
    assert [x["interface"] for x in pinned["mesh_links"]] == ["halow0", "wmesh0"]
    assert old["mesh_links"][0]["interface"] == "wlan2"  # a copy, not a change
    assert r.pin_mesh_links(pinned) == pinned
    # Two radios of one kind cannot share a name: leave them for a person.
    two = {"mesh_links": [{"interface": f"wlan{i}", "bearer": "wifi"} for i in (1, 2)]}
    assert r.pin_mesh_links(two) == two
    assert r.pin_mesh_links({"name": "x"}) == {"name": "x"}


def test_another_adapter_gets_the_mesh_name_by_its_address(tmp_path: Path) -> None:
    """B-28 and B-38: by driver, the name could land on the phones' adapter."""
    link = {
        "interface": "wmesh0",
        "bearer": "wifi",
        "driver": "ath9k_htc",
        "address": "00:11:22:33:44:55",
    }
    out = tmp_path / "out"
    secrets = {**MESH_TEST, "MESH_SAE": "example-only-mesh-key"}
    r.render(dep(), {**node("mule-b"), "mesh_links": [link]}, secrets, out)
    text = (out / "etc/systemd/network/10-ftx-wmesh0.link").read_text()
    assert "\nPermanentMACAddress=00:11:22:33:44:55\n" in text
    assert "\nDriver=" not in text
    manifest = json.loads(next(out.rglob("node.json")).read_text())
    assert manifest["mesh_drivers"] == {"wmesh0": "ath9k_htc"}


@pytest.mark.parametrize(
    "bad",
    [
        {"driver": "x\nName=eth0", "address": "00:11:22:33:44:55"},
        {"driver": "ath9k_htc", "address": "any\nName=eth0"},
        {"driver": "ath9k_htc"},
        {"bearer": "halow", "driver": "ath9k_htc", "address": "00:11:22:33:44:55"},
    ],
)
def test_an_adapter_that_is_not_plain_is_refused(bad: dict[str, str]) -> None:
    link = {"interface": "wmesh0", "bearer": "wifi", **bad}
    with pytest.raises(r.DeploymentError):
        r.check(dep(), {**node("mule-b"), "mesh_links": [link]})


def test_networkmanager_leaves_every_mesh_radio_alone(tmp_path: Path) -> None:
    """BB-7: it took the mesh radio 10 s after it joined, on 2026-12-18."""
    n = {**node("mule-b"), "mesh_links": [{"interface": "wlan2", "bearer": "wifi"}]}
    text = r.unmanaged_devices(n)
    listed = text.split("=", 1)[1].strip().split(";")
    for name in ("br0", "wlan0", "eth0", "wlan2", "halow0", "wmesh0"):
        assert f"interface-name:{name}" in listed
    install = (EX.parent / "install.sh").read_text()
    assert "unmanaged_devices" in install


def test_only_networkd_asks_a_usb_phone_for_an_address() -> None:
    """BB-136: NetworkManager and networkd both asked an iPhone, on the bench."""
    listed = r.unmanaged_devices(node()).split("=", 1)[1].split(";")
    for driver in ("ipheth", "rndis_host", "cdc_ncm", "r8152"):
        assert f"driver:{driver}" in listed
    wan = (EX.parent / "templates" / "wan.network").read_text()
    assert {f"driver:{d}" for d in r.wan_drivers()} <= set(listed)
    assert "ipheth" in wan and "DHCP=ipv4" in wan  # networkd is the one that asks


def test_the_update_brings_the_helper_for_iphones() -> None:
    """BB-135: a node installed before it had no usbmuxd, and an iPhone gave nothing.

    The standard install, run again, is the update (DEPLOYMENT-GUIDE.md, quick
    start), and the offline kit carries every package install.sh names.
    """
    freeze = _load("ftx_freeze", EX.parent / "ftx_freeze.py")
    install = (EX.parent / "install.sh").read_text()
    assert "usbmuxd" in freeze.apt_packages(install)  # type: ignore[attr-defined]
    line = install[install.index("apt-get install -y -q hostapd") :]
    assert "usbmuxd" in line[: line.index("\n", line.index("nftables"))]


def test_a_mesh_supplicant_is_restarted_when_it_fails(tmp_path: Path) -> None:
    """BB-7: the distribution's unit has no Restart=, so one failure was final."""
    n = {**node("mule-b"), "mesh_links": [{"interface": "wmesh0", "bearer": "wifi"}]}
    out = tmp_path / "out"
    r.render(dep(), n, {**MESH_TEST, "MESH_SAE": "x" * 20}, out)
    unit = "etc/systemd/system/wpa_supplicant@wmesh0.service.d/ftx-restart.conf"
    lines = (out / unit).read_text().splitlines()
    assert "Restart=always" in lines and "StartLimitIntervalSec=0" in lines


def test_a_mesh_supplicant_stops_with_its_radio_and_starts_when_it_returns(
    tmp_path: Path,
) -> None:
    """PR #296: a supplicant outlived its radio; BindsTo= alone never restarted it.

    The container test is test/ftx-2027-iec/mesh-device-bind.sh.
    """
    links = [
        {"interface": r.MESH_NAMES["wifi"], "bearer": "wifi"},
        {"interface": r.MESH_NAMES["halow"], "bearer": "halow"},
    ]
    n = {**node("mule-b"), "mesh_links": links}
    out = tmp_path / "out"
    r.render(_halow_dep(), n, _mesh_secrets(tmp_path), out)
    device = "sys-subsystem-net-devices-%i.device"
    for link in links:
        d = out / f"etc/systemd/system/wpa_supplicant@{link['interface']}.service.d"
        lines = (d / "ftx-device.conf").read_text().splitlines()
        assert f"BindsTo={device}" in lines and f"After={device}" in lines
        assert "Restart=always" in (d / "ftx-restart.conf").read_text()  # kept
    install = (EX.parent / "install.sh").read_text()
    loop = install.split("for m in $mesh_links; do")[1].split("\ndone\n")[0]
    wants = "/etc/systemd/system/sys-subsystem-net-devices-$m.device.wants"
    assert f'install -d "{wants}"' in loop
    assert f'"{wants}/wpa_supplicant@$m.service"' in loop
    assert "/usr/lib/systemd/system/wpa_supplicant@.service" in loop
    cleanup = install.split("for old in /etc/systemd/network/15-ftx-mesh-*")[1]
    assert f'rm -f "{wants}/wpa_supplicant@$m.service"' in cleanup.split("done")[0]


def test_typed_names_are_escaped_on_the_participant_page(tmp_path: Path) -> None:
    """BB-22."""
    out = tmp_path / "out"
    d = {**dep(), "deployment": "<b>Winter</b> & co"}
    key = next(k for k in ("name", "exercise", "deployment") if k in dep())
    r.render({**d, key: "<b>Winter</b> & co"}, node(), MESH_TEST, out)
    page = (out / "var/lib/fml-ftx/www/index.html").read_text()
    assert "<b>Winter</b>" not in page
    assert "&lt;b&gt;Winter&lt;/b&gt; &amp; co" in page


def test_a_mistyped_address_goes_to_setup_only_in_setup_mode(tmp_path: Path) -> None:
    """BB-5: it opened an OpenTAKServer login nobody has yet."""
    out = tmp_path / "out"
    r.render(dep(), node(), MESH_TEST, out)
    conf = (out / "etc/nginx/sites-available/ftx-ots").read_text()
    web = conf.split("listen 8443")[0]
    root = web.split("    location / {")[1].split("\n    }")[0]
    assert "if (-f /etc/fml-ftx/setup-mode) { return 302 /setup/; }" in root
    assert "try_files $uri /index.html;" in root
    # That page, the join page and OpenTAKServer's own pages (BB-133, which
    # test_ftx_nginx_pages.py runs). The API, /setup/ and maps are untouched.
    assert conf.count("setup-mode") == 6
    setup = (EX.parent / "ftx_setup.py").read_text()
    assert 'SETUP_MARKER = "setup-mode"' in setup


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_every_node_saves_the_time_it_starts_from(tmp_path: Path, name: str) -> None:
    """BB-1."""
    out = tmp_path / name
    r.render(dep(), node(name), MESH_TEST, out)
    unit = (out / "etc/systemd/system/ftx-clock-save.service").read_text()
    assert "/opt/fml-ftx/ftx_clock.py save" in unit
    install = (EX.parent / "install.sh").read_text()
    assert "ftx-clock-save.timer" in install.split('units="systemd-networkd')[1][:300]


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_every_node_keeps_a_heat_and_power_history(tmp_path: Path, name: str) -> None:
    out = tmp_path / name
    r.render(dep(), node(name), MESH_TEST, out)
    units = out / "etc/systemd/system"
    assert "/opt/fml-ftx/ftx_heat.py log" in (units / "ftx-heat.service").read_text()
    assert "OnUnitActiveSec=60s" in (units / "ftx-heat.timer").read_text()
    install = (EX.parent / "install.sh").read_text()
    assert "ftx-heat.timer" in install.split('units="systemd-networkd')[1][:300]
    assert '"$HERE/ftx_heat.py" "$PREFIX/ftx_heat.py"' in install


def test_the_participant_page_matches_the_approved_record_wording(
    tmp_path: Path,
) -> None:
    """BB-21: it said "deleted after the exercise"; the record stays 30 days."""
    out = tmp_path / "out"
    r.render(dep(), node(), MESH_TEST, out)
    page = " ".join((out / "var/lib/fml-ftx/www/index.html").read_text().split())
    assert "for 30 days after the exercise ends" in page
    assert "printed card" not in page
    away = (EX.parent / "templates/away.html").read_text("utf-8")
    assert "position precision" in " ".join(away.split())


def test_a_node_finds_its_own_service_names() -> None:
    """BB-32: the node asked the internet's resolver for ots.<domain>."""
    domain = dep()["domain"]
    n = r.resolve_node(dep(), node("mule-b"))
    names = r.service_names(domain, n)
    assert names[f"ots.{domain}"] == str(n.authority)
    assert names[f"maps.{domain}"] == str(n.address)
    once = r.hosts_file("127.0.0.1 localhost\n", names)
    assert once.startswith("127.0.0.1 localhost\n")
    assert r.hosts_file(once, names) == once  # installing again adds nothing
    moved = {**names, f"ots.{domain}": "10.9.9.9"}
    assert str(n.authority) not in r.hosts_file(once, moved)


def test_each_node_takes_an_administrator_address_on_its_ethernet_port(
    tmp_path: Path,
) -> None:
    """Program Owner, 2026-12-19: SSH with the device login over any means."""
    s = r.read_secrets(secrets_file(tmp_path))
    seen = []
    for name in ("mule-a", "mule-b"):
        out = tmp_path / name
        r.render(dep(), node(name), s, out)
        text = (out / "etc/systemd/network/12-ftx-uplink.network").read_text()
        lines = [x for x in text.splitlines() if x.startswith("Address=")]
        assert len(lines) == 1, text
        seen.append(lines[0])
        assert "KeepMaster=yes" in text  # still the mesh's port
    assert seen == ["Address=169.254.77.1/16", "Address=169.254.77.2/16"]


def test_a_host_and_the_standby_that_took_over_have_their_own_addresses(
    tmp_path: Path,
) -> None:
    """BB-37: by index, the new host (index 1) had the old host's three MACs."""
    s = r.read_secrets(secrets_file(tmp_path))
    old = {**node("mule-a"), "identity": "0a0b0c"}
    # ftx_replica.host_node keeps the standby's own file but takes index 1.
    new = {**node("mule-a"), "name": "mule-b", "identity": "1d2e3f"}
    macs = []
    for n in (old, new):
        out = tmp_path / n["name"]
        r.render(dep(), n, s, out)
        net = out / "etc/systemd/network"
        for f in ("10-ftx-br0.netdev", "13-ftx-bat0.netdev", "13-ftx-anchor.netdev"):
            text = (net / f).read_text()
            macs += [x for x in text.splitlines() if x.startswith("MACAddress=")]
    assert len(macs) == 6 and len(set(macs)) == 6


def test_a_node_keeps_its_addresses_when_its_index_changes() -> None:
    """A standby that becomes host, or a host that steps down, keeps them."""
    for device in (1, 2, 3):
        assert r.node_mac(dep(), 1, device, "a1b2c3") == r.node_mac(
            dep(), 2, device, "a1b2c3"
        )
    assert r.node_mac(dep(), 1, 1, "a1b2c3").endswith(":a1:b2:c3:01")


@pytest.mark.parametrize("bad", ["ABCDEF", "0a0b0", "0a0b0c0", 123456, "zzzzzz"])
def test_a_malformed_identity_is_refused(bad: object) -> None:
    with pytest.raises(r.DeploymentError, match="identity"):
        r.resolve_node(dep(), {**node("mule-a"), "identity": bad})


def test_the_host_address_comes_only_from_the_start_up_gate(tmp_path: Path) -> None:
    """BB-37: written in br0.network, networkd took it before the mesh was up."""
    s = r.read_secrets(secrets_file(tmp_path))
    host, access = tmp_path / "a", tmp_path / "b"
    r.render(dep(), node("mule-a"), s, host)
    r.render(dep(), node("mule-b"), s, access)
    net = "etc/systemd/network/11-ftx-br0.network"
    assert "Address=" not in (host / net).read_text()
    text = (access / net).read_text()
    assert "\n[Address]\nAddress=10.77.0.2/16\n" in text
    assert "\nDuplicateAddressDetection=ipv4\n" in text
    unit = (host / "etc/systemd/system/ftx-host-gate.service").read_text()
    assert "ftx_failover.py gate" in unit and "RemainAfterExit=yes" in unit
    for service in r.GATED_SERVICES:
        held = host / f"etc/systemd/system/{service}.service.d/ftx-host-gate.conf"
        assert "Requires=ftx-host-gate.service" in held.read_text()
        assert f"{service}.service" in unit  # ordered before the gate's end
        assert not (
            access / f"etc/systemd/system/{service}.service.d/ftx-host-gate.conf"
        ).exists()
    assert not (access / "etc/systemd/system/ftx-host-gate.service").exists()
    # A handover is asked for on the host's setup page, and a killed one must not
    # leave the gateway silent.
    over = (host / "etc/systemd/system/ftx-handover.service").read_text()
    assert "ftx_failover.py handover\n" in over
    assert f"\nExecStopPost=/usr/bin/rm -f {r.HANDOVER_FILE}\n" in over
    assert "[Install]" not in over
    assert not (access / "etc/systemd/system/ftx-handover.service").exists()
    # What the standby says it holds is kept in memory, not on the card.
    page = (host / "etc/systemd/system/ftx-setup.service").read_text()
    import ftx_handover

    assert str(ftx_handover.HANDOVER_FILE) == r.HANDOVER_FILE
    folder = ftx_handover.HOLDS_FILE.parent
    assert folder == Path("/run") / page.split("\nRuntimeDirectory=")[1].split()[0]
    # BB-68: the numbers are said before the gate asks, on the host only.
    peer = (host / "etc/systemd/system/ftx-peer.service").read_text()
    assert "ftx_peer.py" in peer and "\nBefore=ftx-host-gate.service\n" in peer
    assert not (access / "etc/systemd/system/ftx-peer.service").exists()
    wait = int(unit.split("\nTimeoutStartSec=")[1].split()[0])
    fo = _failover()
    longest = fo.LINK_WAIT_S + fo.GATE_WAIT_S + fo.YIELD_WAIT_S
    assert wait > longest + fo.ADDRESS_TRIES * fo.ADDRESS_WAIT_S


def test_a_node_installed_before_identities_gets_one_from_the_installer() -> None:
    """BB-37: without one, an upgraded node kept the addresses of its index."""
    old = node("mule-a")
    assert "identity" not in old
    given = r.with_identity(old, lambda k: bytes(range(1, k + 1)))
    assert given["identity"] == "010203"
    assert r.with_identity(given, lambda _k: b"\xff\xff\xff") == given  # kept
    bad = r.with_identity({**old, "identity": "XYZ"}, lambda _k: b"\x0a\x0b\x0c")
    assert bad["identity"] == "0a0b0c"
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert "ftx_render.with_identity(ftx_render.pin_mesh_links(node))" in install


def test_the_join_page_passes_the_code_on_only_over_https(tmp_path: Path) -> None:
    s = r.read_secrets(secrets_file(tmp_path))
    r.render(dep(), node("mule-a"), s, tmp_path / "a")
    page = next((tmp_path / "a").rglob("join.html")).read_text()
    assert "/[#&]code=([A-Z0-9]{8})$/.exec(location.hash)" in page
    links = re.findall(r'href="([^"]*/join/)"', page)
    # Relative, so they stay on the address the person came by: the page itself is
    # served over https alone, and plain http sends /join.html there.
    assert links and set(links) == {"/join/"}
    plain = next((tmp_path / "a").rglob("ftx-portal")).read_text()
    assert "/join/" not in plain
    sent = plain.split("location = /join.html {")[1].split("\n    }")[0]
    assert "return 302 https://mule.local/join.html;" in sent


def test_the_first_page_is_https_and_not_the_web_ui(tmp_path: Path) -> None:
    """The web UI answers any address it does not know with its own page and 200."""
    s = r.read_secrets(secrets_file(tmp_path))
    r.render(dep(), node("mule-a"), s, tmp_path / "a")
    sites = tmp_path / "a/etc/nginx/sites-available"
    secure = next(
        t
        for p in sorted(sites.iterdir())
        if "listen 443" in (t := p.read_text()) or ":443 ssl" in t
    )
    join = secure.split("location = /join.html {")[1].split("\n    }")[0]
    assert join.index("setup-mode") < join.index("root /var/lib/fml-ftx/www;")
    maps = secure.split("location /sources/ {")[1].split("\n    }")[0]
    assert "try_files $uri =404;" in maps and "attachment" in maps
    stay = secure.split("location = /stay {")[1].split("\n    }")[0]
    assert "8092/stay/join" in stay
    assert "error_page 502 504 https://$host/join.html;" in stay  # still a page
    portal = (sites / "ftx-portal").read_text()
    old = portal.split("location = /join.html {")[1].split("\n    }")[0]
    assert "error_page 502 504 https://ots.ftx.lan/join.html;" in old
    # On the host's own address, a bare /index.html is not this node's status page.
    page = next((tmp_path / "a").rglob("join.html")).read_text()
    assert "mule-a" not in page  # the reader may be on another node
    assert 'href="/index.html' not in page and "http://status.ftx.lan/" in page


def test_a_phone_keeps_its_address_when_it_walks_to_another_node(
    tmp_path: Path,
) -> None:
    """BB-75. The order counts: new phones get the node's own range, the first."""
    s = r.read_secrets(secrets_file(tmp_path))
    for name, own in (("mule-a", 1), ("mule-b", 2)):
        r.render(dep(), node(name), s, tmp_path / name)
        text = (tmp_path / name / "etc/dnsmasq.d/ftx.conf").read_text()
        ranges = re.findall(
            r"^dhcp-range=10\.77\.(\d)\.10,10\.77\.\1\.250,", text, re.M
        )
        assert ranges[0] == str(own)
        assert sorted(ranges) == [str(i) for i in range(1, 10)]
        assert "\ndhcp-authoritative\n" in text
        # The node a phone left hears no more of it. An address it gives away again
        # during the exercise would be in use twice.
        leases = re.findall(r"^dhcp-range=.*,(\w+)$", text, re.M)
        assert set(leases) == {r.DHCP_LEASE} and int(r.DHCP_LEASE.rstrip("d")) >= 30


def test_every_node_measures_which_phone_is_nearest(tmp_path: Path) -> None:
    """Program Owner, 2026-12-21: a node is shown at its strongest phone."""
    s = r.read_secrets(secrets_file(tmp_path))
    for name in ("mule-a", "mule-b"):
        out = tmp_path / name
        r.render(dep(), node(name), s, out)
        units = out / "etc/systemd/system"
        assert "ftx_where.py --node" in (units / "ftx-where.service").read_text()
        assert "OnUnitActiveSec=30s" in (units / "ftx-where.timer").read_text()
        portal = (out / "etc/nginx/sites-available/ftx-portal").read_text()
        rule = portal[portal.index("location = /nearest.json") :]
        assert rule.index("allow 10.77.0.0/24;") < rule.index("deny all;")
        gateway = (units / "ftx-lora-gw.service").read_text()
        assert ("--phones-near /run/fml-ftx/phones.json" in gateway) == (
            name == "mule-a"
        )
    handler = tmp_path / "mule-a/etc/systemd/system/eud_handler_ssl.service"
    assert "RuntimeDirectory=fml-ftx-phones" in handler.read_text()
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert " ftx-where.timer " in install


def test_every_node_runs_the_access_point_check(tmp_path: Path) -> None:
    """Program Owner, 2026-12-19: restart the Wi-Fi when it stops taking phones."""
    s = r.read_secrets(secrets_file(tmp_path))
    for name in ("mule-a", "mule-b"):
        out = tmp_path / name
        r.render(dep(), node(name), s, out)
        unit = (out / "etc/systemd/system/ftx-ap-health.service").read_text()
        assert "ftx_ap_health.py --node /etc/fml-ftx/node.json" in unit
        assert (
            "OnUnitActiveSec=30s"
            in (out / "etc/systemd/system/ftx-ap-health.timer").read_text()
        )
        manifest = json.loads((out / "etc/fml-ftx/node.json").read_text())
        assert manifest["ap_interface"] == node(name).get("ap_interface", "wlan0")
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert 'units="systemd-networkd ftx-hostapd ftx-ap-health.timer ftx-go ' in install
    assert " dnsmasq ftx-leases ftx-web-name nginx " in install


def test_a_phone_s_internet_check_reaches_the_common_page(tmp_path: Path) -> None:
    """B-34: the join page opens by itself, on every node, from its own address."""
    s = r.read_secrets(secrets_file(tmp_path))
    for name, address in (("mule-a", "10.77.0.1"), ("mule-b", "10.77.0.2")):
        out = tmp_path / name
        r.render(dep(), node(name), s, out)
        dns = (out / "etc/dnsmasq.d/ftx.conf").read_text()
        portal = (out / "etc/nginx/sites-available/ftx-portal").read_text()
        # An iPhone also asks for an HTTPS record. Without local= for the name
        # itself the answer was "no such name", for a name that exists.
        assert f"address=/go.ftx.lan/{address}\nlocal=/go.ftx.lan/" in dns
        assert "address=/ots.ftx.lan/10.77.0.1\nlocal=/ots.ftx.lan/" in dns
        for host in r.PROBE_HOSTS:
            assert f"address=/{host}/{address}\nlocal=/{host}/" in dns
            assert host in portal.split("server_name")[1].split(";")[0]
        root = portal.split("location = / {")[1].split("\n    }")[0]
        # Setup mode first, and a page even while the service is down.
        assert root.index("setup-mode") < root.index("proxy_pass")
        assert "error_page 502 504 =200 /index.html;" in root
        assert "ftx_go.py" in (out / "etc/systemd/system/ftx-go.service").read_text()
        unit = (out / "etc/systemd/system/ftx-leases.service").read_text()
        assert "ftx_leases.py" in unit
        join = (out / "var/lib/fml-ftx/www/join.html").read_text()
        assert 'href="/setup/">Setup, for the administrator</a>' in join
        assert "<code>mule.local</code>" in join and "<form" not in join


def test_the_finished_join_page_has_map_buttons_not_their_code(tmp_path: Path) -> None:
    """BB-88: the buttons were right alone, and escaped once in the page."""
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    page = (tmp_path / "var/lib/fml-ftx/www/join.html").read_text()
    assert "&lt;" not in page
    for m in r.resolve_maps(dep()):
        # Once for an iPhone and once for an Android phone.
        assert page.count(f'class="button" href="/sources/{m["id"]}.xml"') == 2


def test_the_join_page_ends_with_the_map_once_there_is_one() -> None:
    maps = [
        {"id": "aor-topo", "title": "Topographic"},
        {"id": "aor-imagery", "title": "Satellite <1>"},
    ]
    page = r.map_steps(maps, "iphone")
    assert 'class="button" href="/sources/aor-imagery.xml"' in page
    assert 'class="button" href="/sources/aor-topo.xml">Get Topographic' in page
    assert page.index("aor-imagery") < page.index("aor-topo")
    assert "Satellite &lt;1&gt;" in page and "Add Map Source" in page
    assert "once for each map" in page
    assert "once for each map" not in r.map_steps(maps[:1], "iphone")
    assert "<b>Share</b>, then <b>ATAK</b>" in r.map_steps(maps, "android")
    assert r.map_steps([], "iphone") == ""


# Hunt 2 (render): values that reach a configuration line, and what check() and
# render() each refuse.

#: Text that ends a configuration line, or that a reader may take as one.
LINE_BREAKS = ("\n", "\r", "\x00", "\x0b", "\u2028")


@pytest.mark.parametrize("brk", LINE_BREAKS)
def test_a_wifi_name_cannot_add_lines_to_the_access_point(
    tmp_path: Path, brk: str
) -> None:
    """Finding 1: the setup page's Wi-Fi name went into hostapd.conf as is."""
    d = dep()
    d["wifi"]["ssid"] = f"Net{brk}ignore_broadcast_ssid=1"
    assert len(d["wifi"]["ssid"].encode()) <= r.SSID_MAX_BYTES  # only the break
    with pytest.raises(r.DeploymentError, match=r"wifi\.ssid"):
        r.check(d, node())
    out = tmp_path / "root"
    with pytest.raises(r.DeploymentError, match=r"wifi\.ssid"):
        r.render(d, node(), r.read_secrets(secrets_file(tmp_path)), out)
    assert not out.exists()


def test_a_wifi_name_of_32_bytes_in_any_script_is_kept(tmp_path: Path) -> None:
    d = dep()
    d["wifi"]["ssid"] = "é" * (r.SSID_MAX_BYTES // 2)
    out = tmp_path / "root"
    r.render(d, node(), r.read_secrets(secrets_file(tmp_path)), out)
    lines = (out / "etc/hostapd/ftx.conf").read_text().splitlines()
    assert f"ssid={d['wifi']['ssid']}" in lines
    d["wifi"]["ssid"] += "x"
    with pytest.raises(r.DeploymentError, match=r"wifi\.ssid"):
        r.check(d, node())


@pytest.mark.parametrize("key", ["WIFI_PSK", r.MESH_SECRET])
def test_a_secret_cannot_add_lines_to_a_radio_config(tmp_path: Path, key: str) -> None:
    """Finding 1: render() takes its secrets as a mapping, not only from the file."""
    n = {**node("mule-b"), "mesh_links": [{"interface": "wmesh0", "bearer": "wifi"}]}
    s = _mesh_secrets(tmp_path)
    s[key] = s[key] + "\nwpa=0"
    out = tmp_path / "root"
    with pytest.raises(r.DeploymentError, match=key):
        r.render(dep(), n, s, out)
    assert not out.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ap_interface", "wl-ap0"),  # systemd escapes "-" in a device unit's name
        ("ap_interface", "wlan%h"),  # a unit specifier
        ("ap_interface", "wlan0\nExecStartPre=/bin/true"),
        ("uplink_interface", "-eth0"),
        ("uplink_interface", "eth 0"),
    ],
)
def test_interface_names_are_checked_before_they_reach_a_unit(
    field: str, value: str
) -> None:
    """Finding 10."""
    with pytest.raises(r.DeploymentError, match=field):
        r.check(dep(), {**node(), field: value})


@pytest.mark.parametrize(
    "value",
    ["FTX %h x", "-FTX", "FTX X", "FTX\nY", "A" * (r.CHANNEL_NAME_MAX_BYTES + 1)],
)
def test_the_meshtastic_channel_name_is_checked_before_it_reaches_a_unit(
    value: str,
) -> None:
    """Finding 10: it goes into the gateway's ExecStart= as one argument."""
    d = dep()
    d["meshtastic"]["channel_name"] = value
    with pytest.raises(r.DeploymentError, match="channel_name"):
        r.check(d, node())


def test_the_example_and_setup_page_channel_names_pass() -> None:
    d = dep()
    for name in ("FTXEXAMPLE", "A" * r.CHANNEL_NAME_MAX_BYTES, "FTX"):
        d["meshtastic"]["channel_name"] = name
        r.check(d, node())


def test_domain_local_itself_is_refused() -> None:
    """Finding 8: .local was refused, and local itself was not."""
    d = dep()
    d["domain"] = "local"
    with pytest.raises(r.DeploymentError, match="local DNS suffix"):
        r.check(d, node())


def _slice(index: int) -> tuple:
    n = {**node("mule-b"), "index": index}
    return r.dhcp_slice(r.resolve_node(dep(), n))


@pytest.mark.parametrize("index", [1, 2, 9])
def test_a_fixed_address_inside_a_dhcp_range_is_refused(index: int) -> None:
    """Finding 6: a node could hand a phone the host's or a node's address."""
    first, last = _slice(index)
    for inside in (first, last):
        d = dep()
        d["lan"]["authority_address"] = str(inside)
        with pytest.raises(r.DeploymentError, match="DHCP range"):
            r.check(d, {**node(), "address": str(inside)})
        with pytest.raises(r.DeploymentError, match="DHCP range"):
            r.check(dep(), {**node("mule-b"), "address": str(inside)})


def test_fixed_addresses_just_outside_the_ranges_pass() -> None:
    first, last = _slice(2)
    for outside in (first - 1, last + 1):
        r.check(dep(), {**node("mule-b"), "address": str(outside)})


def test_check_refuses_an_index_with_no_dhcp_range() -> None:
    """Finding 7: render() refused it, check() let it through."""
    d = dep()
    d["lan"] = {"prefix": "10.77.0.0/22", "authority_address": "10.77.0.1"}
    n = {**node("mule-b"), "index": 4, "address": "10.77.0.4"}
    with pytest.raises(r.DeploymentError, match="DHCP"):
        r.check(d, n)


def test_check_refuses_a_browser_map_setting_that_is_not_a_boolean() -> None:
    """Finding 7."""
    d = dep()
    d["browser_map_local_https"] = "yes"
    with pytest.raises(r.DeploymentError, match="must be a boolean"):
        r.check(d, node())


def test_check_with_secrets_refuses_a_mesh_link_without_its_passphrase(
    tmp_path: Path,
) -> None:
    """Finding 7: only render() said MESH_SAE was missing, after writing files."""
    path = tmp_path / "node.yml"
    links = [{"interface": "wmesh0", "bearer": "wifi"}]
    path.write_text(yaml.safe_dump({**node("mule-b"), "mesh_links": links}))
    args = ["check", "--deployment", str(EX / "deployment.yml"), "--node", str(path)]
    assert r.main([*args, "--secrets", str(secrets_file(tmp_path))]) != 0
    sae = tmp_path / "with-sae.env"
    sae.write_text("WIFI_PSK=example-only-passphrase\nMESH_SAE=example-mesh-pass\n")
    sae.chmod(0o600)
    assert r.main([*args, "--secrets", str(sae)]) == 0


def test_the_gateway_knows_every_option_its_unit_gives_it() -> None:
    """One it does not know stops LoRa on every node (review of PR 376)."""
    root = Path(__file__).resolve().parents[2]
    render = (root / "os/ftx-2027-iec/ftx_render.py").read_text("utf-8")
    start = render.index('gw_args = ""')
    given = set(re.findall(r"--[a-z][a-z-]+", render[start : start + 4000]))
    gateway = (root / "test/bench/fml-lora-gw.py").read_text("utf-8")
    assert "--pins-iphone-only" in given
    assert [o for o in sorted(given) if f'"{o}"' not in gateway] == []


def test_the_check_and_the_radio_page_are_on_the_join_site(tmp_path: Path) -> None:
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), tmp_path)
    www = tmp_path / "var/lib/fml-ftx/www"
    site = next(
        t
        for p in (tmp_path / "etc/nginx/sites-available").iterdir()
        if "8092/phone;" in (t := p.read_text())
    )
    assert "listen 443" in site or ":443 ssl" in site
    told = site.split("location = /phone.json {")[1].split("\n    }")[0]
    assert "X-Real-IP $remote_addr" in told
    assert r"location ~ ^/(away\.html|phone-check\.js|map-menu\.js)$ {" in site
    assert (www / "phone-check.js").exists()
    away = (www / "away.html").read_text()
    radio = (ROOT / "os" / "ftx-2027-iec" / "ftx_radio.py").read_text()
    firmware = re.search(r'^FIRMWARE = "([\d.]+)"', radio, re.M)
    assert firmware and firmware[1] in away
    # The iPhone session of 2026-12-30 (BB-134): Read-Only Mode on sent nothing, the
    # converter made strangers' radios contacts, location Never sent an old position.
    said = " ".join(away.split())
    assert "Turn Read-Only Mode off" in said
    assert "Turn Mesh to CoT Converter off" in said
    assert "While Using the App" in said and "Never tap Fix Channel" in said
    assert "on" not in re.findall(r"Read-Only Mode (on|off)", said)
    assert "no photo button" in said and "Save the photo to Files first" in said
    assert "Drawings need <b>Broadcast</b>" in said
    assert "Tried on one iPhone, close by." in away
    assert 'href="/away.html"' in (www / "join.html").read_text()


def _setup_module() -> object:
    return _load("ftx_setup", ROOT / "os" / "ftx-2027-iec" / "ftx_setup.py")


@pytest.mark.parametrize("name", ["mule-a", "mule-b"])
def test_every_node_answers_mule_local_on_its_phones_side_only(
    tmp_path: Path, name: str
) -> None:
    """mule.local: one name for everything, on the host, and kept off the mesh.

    Program Owner, 2026-12-30 (the name) and 2027-01-01 (everything is behind it).
    """
    out = tmp_path / name
    r.render(dep(), node(name), r.read_secrets(secrets_file(tmp_path)), out)
    conf = (out / "etc/fml-ftx/avahi-daemon.conf").read_text().splitlines()
    assert f"host-name={r.MDNS_NAME}" in conf
    assert "allow-interfaces=br0" in conf
    # Only the static name is published, and it is the TAK host's address on both
    # nodes. Were the daemon's own name mule.local too, it would have two owners.
    assert "publish-addresses=no" in conf and r.MDNS_NAME != "mule"
    hosts = (out / "etc/fml-ftx/avahi-hosts").read_text().splitlines()
    assert [h for h in hosts if not h.startswith("#")] == ["10.77.0.1 mule.local"]
    # The pages listen on IPv4 only, so an IPv6 answer would lead nowhere.
    assert "use-ipv6=no" in conf and "publish-aaaa-on-ipv4=no" in conf
    assert "enable-reflector=no" in conf
    unit = (out / "etc/systemd/system/avahi-daemon.service.d/ftx.conf").read_text()
    assert "ExecStart=\n" in unit
    assert "-f /etc/fml-ftx/avahi-daemon.conf" in unit
    assert "BindReadOnlyPaths=/etc/fml-ftx/avahi-hosts:/etc/avahi/hosts" in unit
    # Multicast DNS never crosses bat0, either way: the two nodes never meet.
    nft = (out / "etc/fml-ftx/bridge-filter.nft").read_text()
    pre, post = nft.split("chain postrouting")
    for port in ("dport", "sport"):
        assert f'iifname "bat0" meta l4proto udp th {port} 5353 drop' in pre
        assert f'oifname "bat0" meta l4proto udp th {port} 5353 drop' in post
    filt = (out / "etc/systemd/system/ftx-bridge-filter.service").read_text()
    assert "ExecStart=/usr/sbin/nft -f /etc/fml-ftx/bridge-filter.nft" in filt
    assert "Before=network-pre.target avahi-daemon.service" in filt
    # And a phone that asks the node's name server is answered too.
    dns = (out / "etc/dnsmasq.d/ftx.conf").read_text()
    assert "addn-hosts=/etc/fml-ftx/avahi-hosts\nlocal=/mule.local/" in dns
    # A fixed answer too would stay the host's while it is away (ftx_web_name.py).
    assert "address=/mule.local/" not in dns
    service = (out / "etc/systemd/system/ftx-web-name.service").read_text()
    assert "ftx_web_name.py" in service
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    assert " ftx-web-name " in install


def test_the_bridge_rule_keeps_phones_out_of_the_node_join_range(
    tmp_path: Path,
) -> None:
    """B-25: the range the host takes node join requests from (ftx_setup)."""
    out = tmp_path / "b"
    r.render(dep(), node("mule-b"), r.read_secrets(secrets_file(tmp_path)), out)
    nft = (out / "etc/fml-ftx/bridge-filter.nft").read_text()
    join = str(_setup_module().join_network())
    ap = r.resolve_node(dep(), node("mule-b")).ap_interface
    pre = nft.split("chain postrouting")[0]
    assert f'iifname "{ap}" ip saddr {join} drop' in pre
    assert f'iifname "{ap}" arp saddr ip {join} drop' in pre
    # Only the access point's port: a joining node comes in on bat0.
    assert 'iifname "bat0" ip saddr' not in nft
    # B-39: nor the administration cable's addresses, which no lockout holds.
    cable = str(_setup_module().ADMIN_CABLE)
    assert f'iifname "{ap}" ip saddr {cable} drop' in pre
    assert f'iifname "{ap}" arp saddr ip {cable} drop' in pre
    assert r.ADMIN_PREFIX.startswith(cable.split(".0.0/")[0] + ".")


def test_install_runs_the_bridge_rules_and_mule_local() -> None:
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    packages = install.split("apt-get install -y -q hostapd dnsmasq")[1][:200]
    assert "avahi-daemon" in packages and "nftables" in packages
    assert 'units="$units ftx-bridge-filter"' in install
    assert 'units="$units avahi-daemon"' in install


def test_a_maps_tilejson_names_the_address_phones_use(tmp_path: Path) -> None:
    """B-8: Martin's TileJSON said 127.0.0.1; it says the node's own address now."""
    out = tmp_path / "a"
    r.render(dep(), node("mule-a"), r.read_secrets(secrets_file(tmp_path)), out)
    martin = yaml.safe_load((out / "etc/fml-ftx/martin.yaml").read_text())
    snippet = (out / "etc/nginx/snippets/ftx-map-service.conf").read_text()
    # The path Martin puts before each map is the path nginx serves tiles under.
    assert martin["base_path"] == "/tiles"
    assert '"^/tiles/([a-z0-9][a-z0-9-]{0,40}/' in snippet
    for mid in martin["mbtiles"]["sources"]:
        block = snippet.split(f"location = /tiles/{mid} {{")[1].split("}")[0]
        assert f"proxy_pass http://127.0.0.1:3000/{mid};" in block
        assert "proxy_set_header Host $host;" in block
        assert "proxy_set_header X-Forwarded-Proto $scheme;" in block
    # Only each map by its name: Martin's catalog and health stay internal.
    assert "location = /tiles/catalog" not in snippet
    assert not re.search(
        r"location ~ \"\^/tiles/\(\[a-z0-9\]\[a-z0-9-\]\{0,40\}\)\$", snippet
    )


def test_names_are_answered_on_an_address_that_comes_late() -> None:
    """BB-200: with bind-interfaces a phone got an address and no names."""
    text = (ROOT / "os/ftx-2027-iec/templates/dnsmasq.conf").read_text()
    set_ = [x for x in text.splitlines() if x.startswith("bind-")]
    assert set_ == ["bind-dynamic"]
