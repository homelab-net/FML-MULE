"""Tests for os/ftx-2027-iec/ftx_radio.py: a radio set to the exercise's channel.

Needs the meshtastic package (tools/requirements-lora.txt) and skips without it.
SIMULATED at best: these drive a fake node holding the firmware's real protobuf
messages, and say nothing about a real radio.
"""

from __future__ import annotations

import base64
import importlib.util
import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("meshtastic")

from meshtastic.protobuf import (
    apponly_pb2,
    channel_pb2,
    config_pb2,
    localonly_pb2,
    mesh_pb2,
)

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "os" / "ftx-2027-iec"


def _load(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


fr = _load("ftx_radio", HERE / "ftx_radio.py")
su = _load("ftx_setup_for_radio", HERE / "ftx_setup.py")

#: A fixed key, so the test's expectations are data, not the code's own output.
KEY = bytes(range(32))


class FakeNode:
    """A meshtastic Node's settings surface, with the firmware's messages."""

    def __init__(self) -> None:
        """Start as a radio straight from the factory."""
        self.localConfig = localonly_pb2.LocalConfig()
        # The firmware keeps eight channel slots, all DISABLED from the factory.
        self.channels = [channel_pb2.Channel(index=i) for i in range(8)]
        self.calls: list[str] = []

    def ensureSessionKey(self) -> None:
        """Record the call."""
        self.calls.append("session")

    def beginSettingsTransaction(self) -> None:
        """Record the call."""
        self.calls.append("begin")

    def writeConfig(self, name: str) -> None:
        """Record the call."""
        self.calls.append(f"config:{name}")

    def writeChannel(self, index: int) -> None:
        """Record the call."""
        self.calls.append(f"channel:{index}")

    def commitSettingsTransaction(self) -> None:
        """Record the call."""
        self.calls.append("commit")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fr, "ADMIN_GAP_S", 0)


def want() -> object:
    return fr.Wanted("WINTER", KEY, "US")


def test_a_new_radio_differs_and_is_set_in_one_transaction() -> None:
    node = FakeNode()
    assert fr.mismatches(node, want())
    fr.apply(node, want())
    assert node.calls == [
        "session",
        "begin",
        "config:lora",
        "config:device",
        "config:position",
        "channel:0",
        "commit",
    ]
    assert fr.mismatches(node, want()) == []
    lora = node.localConfig.lora
    assert lora.region == config_pb2.Config.LoRaConfig.RegionCode.US
    assert lora.modem_preset == config_pb2.Config.LoRaConfig.ModemPreset.LONG_FAST
    assert lora.hop_limit == 3 and lora.tx_enabled and lora.use_preset
    assert lora.channel_num == fr.FREQUENCY_SLOT["US"]["public"]
    assert lora.override_frequency == 0
    assert node.localConfig.device.role == config_pb2.Config.DeviceConfig.Role.CLIENT
    ch = node.channels[0]
    assert ch.role == channel_pb2.Channel.Role.PRIMARY
    assert (ch.settings.name, ch.settings.psk) == ("WINTER", KEY)
    assert ch.settings.module_settings.position_precision == 32
    # B-70: one interval for all: hourly when still, sooner on moving.
    where = node.localConfig.position
    assert where.position_broadcast_secs == 3600
    assert where.position_broadcast_smart_enabled
    assert where.broadcast_smart_minimum_distance == 100
    assert where.broadcast_smart_minimum_interval_secs == 300
    assert not where.fixed_position


def test_each_wrong_setting_is_named_and_the_key_is_not_shown() -> None:
    node = FakeNode()
    fr.apply(node, want())
    node.channels[0].settings.psk = b"\x01"
    node.localConfig.device.role = config_pb2.Config.DeviceConfig.Role.TAK
    node.localConfig.position.position_broadcast_secs = 900
    node.channels[0].settings.module_settings.position_precision = 13
    got = fr.mismatches(node, want())
    assert got == [
        "role: 'TAK'",
        "position interval: 900",
        "channel key: (key differs)",
        "position precision: 13",
    ]


@pytest.mark.parametrize(
    ("region", "dbm", "said"),
    [
        ("US", -3, ["transmit power: -3"]),
        ("US", 21, ["transmit power: 21"]),
        ("US", 22, []),
        ("US", 30, []),
        ("US", 0, []),
        ("EU_868", 14, []),
    ],
)
def test_a_radio_turned_down_is_named_and_set_to_full_power_again(
    region: str, dbm: int, said: list[str]
) -> None:
    """BB-194: both nodes' radios, left at -3 dBm, counted as set up."""
    wanted = fr.Wanted("WINTER", KEY, region)
    node = FakeNode()
    fr.apply(node, wanted)
    node.localConfig.lora.tx_power = dbm
    assert fr.mismatches(node, wanted) == said
    fr.apply(node, wanted)
    assert node.localConfig.lora.tx_power == 0
    assert fr.mismatches(node, wanted) == []


NODES_PSK = bytes(range(32, 64))


def test_a_gateway_radio_also_gets_the_nodes_channel_and_a_participant_never_does() -> (
    None
):
    """Program Owner, 2026-12-18: the heartbeat rides a nodes-only channel."""
    gateway = fr.Wanted("WINTER", KEY, "US", NODES_PSK)
    node = FakeNode()
    fr.apply(node, gateway)
    assert node.calls[-3:] == ["channel:0", "channel:1", "commit"]
    nodes = node.channels[1]
    assert nodes.role == channel_pb2.Channel.Role.SECONDARY
    assert (nodes.settings.name, nodes.settings.psk) == ("ftx-nodes", NODES_PSK)
    assert fr.mismatches(node, gateway) == []
    participant = FakeNode()
    fr.apply(participant, want())
    assert "channel:1" not in participant.calls
    assert participant.channels[1].role == channel_pb2.Channel.Role.DISABLED
    # A gateway radio set up before the nodes' channel existed is told apart.
    assert fr.mismatches(participant, gateway) == [
        "relaying: 'ALL'",
        "nodes channel: ''",
        "nodes channel role: 'DISABLED'",
        "nodes channel key: (key differs)",
    ]


def test_the_nodes_channel_key_comes_from_nodes_key(tmp_path: Path) -> None:
    import hashlib
    import hmac

    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Winter 27", "WINTER", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    secret = base64.b64decode(sec["NODES_KEY"])
    expected = hmac.new(secret, b"ftx-nodes-channel", hashlib.sha256).digest()
    assert fr.wanted(conf, gateway=True).nodes_psk == expected
    assert fr.wanted(conf).nodes_psk is None  # a participant radio
    assert expected not in (secret, base64.b64decode(sec["MESHTASTIC_PSK"]))


def test_the_share_link_carries_the_channel_and_region() -> None:
    url = fr.channel_url(want())
    assert url.startswith("https://meshtastic.org/e/#")
    b = url.split("#", 1)[1]
    cs = apponly_pb2.ChannelSet()
    cs.ParseFromString(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
    assert len(cs.settings) == 1
    s = cs.settings[0]
    assert (s.name, s.psk, s.module_settings.position_precision) == (
        "WINTER",
        KEY,
        32,
    )
    assert cs.lora_config.region == config_pb2.Config.LoRaConfig.RegionCode.US
    assert cs.lora_config.use_preset and cs.lora_config.tx_enabled
    assert cs.lora_config.channel_num == fr.FREQUENCY_SLOT["US"]["public"]


def test_a_radio_on_another_frequency_is_found_and_moved() -> None:
    node = FakeNode()
    fr.apply(node, want())
    node.localConfig.lora.channel_num = 72  # ours until 2026-12-25
    assert fr.mismatches(node, want()) == ["frequency slot: 72"]
    node.localConfig.lora.channel_num = 0  # a slot from the channel's name
    node.localConfig.lora.override_frequency = 906.875
    assert len(fr.mismatches(node, want())) == 2
    fr.apply(node, want())
    assert fr.mismatches(node, want()) == []


def test_a_nodes_radio_relays_only_our_packets_and_a_persons_relays_all() -> None:
    mode = config_pb2.Config.DeviceConfig.RebroadcastMode
    person, gateway = want(), replace(want(), nodes_psk=b"n" * 32)
    node = FakeNode()
    fr.apply(node, gateway)
    assert node.localConfig.device.rebroadcast_mode == mode.LOCAL_ONLY
    # A person's radio cannot read the nodes' heartbeat, so it must relay all.
    assert "relaying: 'LOCAL_ONLY'" in fr.mismatches(node, person)
    fr.apply(node, person)
    assert node.localConfig.device.rebroadcast_mode == mode.ALL
    assert "relaying: 'ALL'" in fr.mismatches(node, gateway)


def test_both_slots_are_far_from_halow_and_public_is_the_public_meshs() -> None:
    slots = fr.FREQUENCY_SLOT["US"]
    middle = {k: 902.125 + (slot - 1) * 0.25 for k, slot in slots.items()}
    assert middle == {"public": 906.875, "private": 902.875}
    # LoRa 5 MHz below HaLow's 925 MHz cut it off on the bench (B-47).
    assert all(925 - m >= 15 for m in middle.values())


def test_the_frequency_chosen_at_setup_reaches_the_radio_and_the_link(
    tmp_path: Path,
) -> None:
    slots = {}
    for choice in ("public", "private"):
        conf = tmp_path / choice
        su.write_conf(conf, *su.host_config("Ex", "EX", "a-long-admin-pw", lora=choice))
        node = FakeNode()
        fr.apply(node, fr.wanted(conf, gateway=True))
        slots[choice] = node.localConfig.lora.channel_num
        url = fr.channel_url(fr.wanted(conf))
        raw = url.split("#")[1]
        link = apponly_pb2.ChannelSet.FromString(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        )
        assert link.lora_config.channel_num == slots[choice]
    assert slots == fr.FREQUENCY_SLOT["US"]


def test_a_deployment_that_names_no_frequency_is_public(tmp_path: Path) -> None:
    dep, node, sec = su.host_config("Ex", "EX", "a-long-admin-pw")
    del dep["meshtastic"]["frequency"]  # made before the choice existed
    su.write_conf(tmp_path / "conf", dep, node, sec)
    assert fr.wanted(tmp_path / "conf").slot == fr.FREQUENCY_SLOT["US"]["public"]


def test_the_channel_comes_from_the_setup_page_configuration(tmp_path: Path) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Winter 27", "WINTER", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)
    w = fr.wanted(conf)
    assert w.channel_name == "WINTER27"
    assert w.psk == base64.b64decode(sec["MESHTASTIC_PSK"]) and len(w.psk) == 32
    assert w.region == "US"
    (conf / "secrets.env").write_text("WIFI_PSK=x\n")
    with pytest.raises(SystemExit, match="set the node up"):
        fr.wanted(conf)


@pytest.mark.parametrize("response", ["complete", "missing info", "timeout"])
def test_usb_check_closes_without_configuring(
    monkeypatch: pytest.MonkeyPatch, response: str
) -> None:
    import meshtastic.serial_interface as serial

    dev = "/dev/serial/by-id/synthetic"
    closed = []

    def connect() -> None:
        if response == "timeout":
            raise TimeoutError

    def interface(device: str, **options: bool) -> types.SimpleNamespace:
        assert device == dev and options["noNodes"] and not options["connectNow"]
        return types.SimpleNamespace(
            connect=connect,
            close=lambda: closed.append(device),
            isConnected=types.SimpleNamespace(is_set=lambda: True),
            myInfo=object() if response == "complete" else None,
        )

    monkeypatch.setattr(serial, "SerialInterface", interface)
    monkeypatch.setattr(fr, "configure", lambda *a, **kw: pytest.fail("radio write"))
    assert (fr.main(["check", "--dev", dev]) == 0) == (response == "complete")
    assert closed == [dev]


class FakeIface:
    """An open radio: its settings and the metadata it sent on connecting."""

    def __init__(self, version: str | None) -> None:
        """Hold a factory radio that reported this firmware_version, or none."""
        self.localNode = FakeNode()
        self.metadata = (
            None
            if version is None
            else mesh_pb2.DeviceMetadata(firmware_version=version)
        )
        self.closed = False

    def close(self) -> None:
        """Record the close."""
        self.closed = True


@pytest.mark.parametrize("version", ["2.8.4.e2075ee", "2.6.11.60ec05e", "", None])
def test_a_radio_on_other_firmware_is_set_up_with_a_warning(
    version: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    iface = FakeIface(version)
    applied: list[object] = []
    monkeypatch.setattr(fr, "apply", lambda node, _w: applied.append(node))
    monkeypatch.setattr(fr, "try_connect", lambda *_a: None)  # no readback radio
    monkeypatch.setattr(fr, "READBACK_S", 0)
    with pytest.raises(SystemExit, match="did not come back"):
        fr.configure(want(), dev="/dev/serial/by-id/x", iface=iface)
    assert applied == [iface.localNode] and iface.closed  # written all the same
    said = capsys.readouterr().err
    assert "warning" in said and fr.FIRMWARE in said
    assert not version or version[:5] in said


@pytest.mark.parametrize("version", ["2.8.4.e2075ee", None])
def test_pinned_only_changes_nothing_on_other_firmware(
    version: str | None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """B-60: the setup page asks before it sets up such a radio."""
    iface = FakeIface(version)
    applied: list[object] = []
    monkeypatch.setattr(fr, "apply", lambda node, _w: applied.append(node))
    with pytest.raises(SystemExit) as stop:
        fr.configure(want(), dev="/dev/x", iface=iface, pinned_only=True)
    assert stop.value.code == fr.OTHER_FIRMWARE and applied == [] and iface.closed
    said = "firmware 2.8.4" if version else "firmware unknown"
    assert said in capsys.readouterr().out.splitlines()


def test_a_radio_on_the_exercise_firmware_is_set_up(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    iface = FakeIface(f"{fr.FIRMWARE}.54e0d8d")
    assert fr.firmware(iface) == fr.FIRMWARE
    applied: list[object] = []
    monkeypatch.setattr(fr, "apply", lambda node, _w: applied.append(node))
    monkeypatch.setattr(fr, "try_connect", lambda *_a: None)  # no readback radio
    monkeypatch.setattr(fr, "READBACK_S", 0)
    with pytest.raises(SystemExit, match="did not come back"):
        fr.configure(want(), dev="/dev/serial/by-id/x", iface=iface)
    assert applied == [iface.localNode]  # it got past the check and was written
    assert "warning" not in capsys.readouterr().err  # the baseline: no warning


def test_detect_takes_the_first_radio_and_names_it_the_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    su.write_conf(conf, dep, node, sec)

    class Iface:
        def close(self) -> None:
            """Nothing to close."""

    answers = {"/dev/serial/by-id/b": Iface(), "/dev/serial/by-id/c": Iface()}
    monkeypatch.setattr(fr, "try_connect", lambda dev, _tcp, _w: answers.get(dev))
    configured: list[str] = []

    def fake_configure(_w: object, dev: str, iface: object) -> None:
        assert iface is answers[dev]  # the open radio, not a second opening
        configured.append(dev)

    monkeypatch.setattr(fr, "configure", fake_configure)
    devs = ["/dev/serial/by-id/a", "/dev/serial/by-id/b", "/dev/serial/by-id/c"]
    assert fr.detect(conf, devs) == "/dev/serial/by-id/b"
    assert configured == ["/dev/serial/by-id/b"]
    import yaml

    saved = yaml.safe_load((conf / "node.yml").read_text())
    assert saved["lora_device"] == "/dev/serial/by-id/b"
    assert saved["role"] == "authority"
    assert fr.detect(conf, ["/dev/serial/by-id/a"]) is None


def test_ensure_keeps_a_plugged_in_radio_and_takes_up_a_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    conf = tmp_path / "conf"
    dep, node, sec = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    old, new = tmp_path / "old-radio", tmp_path / "new-radio"
    node["lora_device"] = str(old)
    su.write_conf(conf, dep, node, sec)
    link = tmp_path / "run" / "radio"
    old.touch()
    tried: list[list[str]] = []

    def fake_detect(_conf: Path, devs: list[str]) -> str | None:
        tried.append(devs)
        return str(new) if str(new) in devs else None

    monkeypatch.setattr(fr, "detect", fake_detect)
    # The named radio is plugged in: used as it is, nothing else is touched.
    assert fr.ensure(conf, link, [str(old), str(new)]) == str(old)
    assert link.readlink() == old and tried == []
    # It is gone: another radio is set up and the link moves to it.
    old.unlink()
    assert fr.ensure(conf, link, [str(new)]) == str(new)
    assert link.readlink() == new and tried == [[str(new)]]
    # No radio at all: no link change, and the gateway does not start.
    assert fr.ensure(conf, link, []) is None
    assert link.readlink() == new
    assert yaml.safe_load((conf / "node.yml").read_text())["lora_device"] == str(old)
    with pytest.raises(SystemExit) as e:
        monkeypatch.setattr(fr, "serial_devices", list)
        sys.exit(fr.main(["ensure", "--conf", str(conf), "--link", str(link)]))
    assert e.value.code == 1


def test_power_cycle_finds_the_radio_by_the_name_that_survives(tmp_path: Path) -> None:
    tty = tmp_path / "ttyACM0"
    tty.touch()
    by_id = tmp_path / "usb-RAK"
    by_id.symlink_to(tty)
    devices = [str(by_id)]
    assert fr.stable_name(str(tty), tmp_path, devices) == str(by_id)
    assert fr.stable_name(None, tmp_path, devices) == str(by_id)
    # A number the radio no longer has; a by-id name may be gone while it hangs.
    with pytest.raises(fr.ftx_usb_power.PowerError, match="usb-RAK"):
        fr.stable_name("/dev/ttyACM9", tmp_path, devices)
    gone = "/dev/serial/by-id/usb-gone"
    assert fr.stable_name(gone, tmp_path, devices) == gone
    with pytest.raises(fr.ftx_usb_power.PowerError, match="--dev"):
        fr.stable_name(None, tmp_path, [*devices, "/dev/other"])
    (tmp_path / "node.yml").write_text("lora_device: /dev/serial/by-id/mine\n")
    assert fr.stable_name(None, tmp_path, devices) == "/dev/serial/by-id/mine"


def test_power_cycle_needs_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(fr, "serial_devices", lambda: ["/dev/ttyACM0"])
    monkeypatch.setattr(fr.ftx_usb_power, "check_board", lambda _r: None)
    monkeypatch.setattr(
        fr.ftx_usb_power, "power_cycle", lambda *_a: pytest.fail("cut the power")
    )
    args = ["power-cycle", "--dev", "/dev/ttyACM0", "--conf", str(tmp_path)]
    assert fr.main(args) == 2
    assert "--yes" in capsys.readouterr().out
