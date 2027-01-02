#!/usr/bin/env python3
"""Set a Meshtastic radio to the exercise's channel, from the setup wizard.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Backlog B-16: radios are
set up when plugged in, so nobody types a channel key into the Meshtastic app.
Runs as root in the LoRa gateway's environment (it needs the ``meshtastic``
package, pinned in tools/requirements-lora.txt).

Usage:
  ftx_radio.py check --dev PATH
      Open and close a local Meshtastic session without changing settings.
  ftx_radio.py power-cycle --yes [--dev PATH]
      By hand, for a radio that stopped answering: cut USB power for 10 s and
      check it answers (ftx_usb_power.py). Raspberry Pi 4 only. Every USB device
      loses power, so a USB mesh link drops too. Settings do not change.
  ftx_radio.py configure --conf /etc/fml-ftx (--dev PATH | --tcp HOST[:PORT])
  ftx_radio.py detect --conf /etc/fml-ftx
      Find this node's own radio among the USB serial devices, set it up, and
      name it as lora_device in node.yml. Prints the device path, or nothing.
  ftx_radio.py ensure --conf /etc/fml-ftx [--link PATH]
      Before the LoRa gateway starts (its unit runs this as root): point the
      link at node.yml's lora_device if it is plugged in; if not, set up the
      first other radio that answers, name it in node.yml and point the link
      there. Exits 1 when no radio is found, so the gateway waits and retries.
  ftx_radio.py url --conf /etc/fml-ftx
      Print the channel as a Meshtastic share link, for a phone app's QR scan.

What it sets, each the value DEPLOYMENT-GUIDE.md section 7 already asks for by
hand: the region, the LongFast preset at the default hop limit, our own
frequency slot, role CLIENT, and channel 0 with the exercise's name, its 32-byte
key and full position precision. A node's own gateway radio also gets channel 1,
the nodes' channel, for the TAK host's heartbeat (B-26); a participant radio never
does. Nothing else on the radio changes.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import logging
import re
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_usb_power
from ftx_durable import directory_lock, publish_record

#: Deployment region profile -> the Meshtastic firmware's RegionCode name.
#: DEPLOYMENT-GUIDE.md section 7 and INITIAL-CAPABILITY.md section 4 set the US
#: region for the us-915 profile (regions/us-915/profile.yml).
MESHTASTIC_REGION = {"us-915": "US"}
#: The firmware's default preset; the airtime figures in DEPLOYMENT-GUIDE.md
#: section 7 (about 1 s per TAK position) assume it.
MODEM_PRESET = "LONG_FAST"
#: The frequency slot, 1 to 104 at US LongFast: 902.125 MHz + 0.25 MHz for each slot
#: after the first (firmware 2.7.26, RadioInterface.cpp). Slot 20, 906.875 MHz, is
#: where the public LongFast mesh is (TBR-RF-02 evidence, 2026-10-16): public radios
#: can relay our packets, which stay encrypted with our own channel key. Slot 4,
#: 902.875 MHz, is the exercise's own. The administrator picks one at setup
#: (ftx_setup.LORA_FREQUENCIES; Program Owner, 2026-12-25). Left at 0 the radio picks
#: a slot from the channel's name, and a slot set before stays, so two radios could
#: be apart without a word. Both are 17 MHz or more below HaLow at 925 MHz; slot 72,
#: 4 MHz below it, cut HaLow off (B-47).
FREQUENCY_SLOT = {"US": {"public": 20, "private": 4}}
#: What a radio relays (Program Owner, 2026-12-25). config.proto of firmware 2.7.26,
#: RebroadcastMode: ALL is "Default behavior. Rebroadcast any observed message, if it
#: was on our private channel or from another mesh with the same lora params."
#: LOCAL_ONLY "Ignores observed messages from foreign meshes that are open or those
#: which it cannot decrypt. Only rebroadcasts message on the nodes local primary /
#: secondary channels." So a node's own radio spends no power or airtime on the public
#: mesh's packets; public radios relay ours all the same.
#: The default is ALL (NodeDB.cpp, installDefaultConfig: "rebroadcast_mode =
#: meshtastic_Config_DeviceConfig_RebroadcastMode_ALL"). Left out, a node's radio would
#: relay the public mesh's packets too. A person's radio must stay on ALL: it does not
#: hold the nodes' channel, and RoutingModule.cpp says for a packet it cannot decrypt
#: "if (!maybePKI) return false;" in LOCAL_ONLY, so it would stop relaying the TAK
#: host's heartbeat. Both are set, so a radio used before is put right.
RELAY_NODE, RELAY_PERSON = "LOCAL_ONLY", "ALL"
#: The firmware's default: two relays between any two radios (section 7).
HOP_LIMIT = 3
#: Full precision. The default 13 puts markers about 3 km off (section 7).
POSITION_PRECISION = 32
#: One interval for every radio and every mule (Program Owner, 2026-12-29): a radio
#: that lies still says where it is this often, as a mule's own pin does, and the
#: gateway keeps its marker for longer than that (fml-lora-gw.py, MULE_PIN_S,
#: NODE_STALE_S; B-70). It is the default of firmware 2.7.26, Default.h:
#: "default_broadcast_interval_secs IF_ROUTER(ONE_DAY / 2, 60 * 60)", but 2.7.15 has
#: 15 minutes. With more than 40 radios heard, the firmware stretches it
#: (congestionScalingCoefficient).
POSITION_EVERY_S = 3600
#: One that moves this far reports sooner, at most this often. Both are the
#: firmware's own defaults (PositionModule.cpp, Default.h), set so that a radio
#: used before is put right.
MOVED_M, MOVED_EVERY_S = 100, 300
#: The most a RAK4631 sends, in dBm. In the US a radio set below it is one that
#: somebody turned down, and it does not reach far (BB-194). 0 is the firmware's
#: own word for the region's limit, which is lower than this in some other regions.
FULL_POWER_DBM = 22
#: The firmware every radio runs (DEPLOYMENT-GUIDE.md section 7). The role,
#: TAK packet and position behaviour this file and the gateway rely on were
#: read from its source; from 2.8.0 the apps send TAK traffic in a format the
#: gateway does not read (B-19). A radio on any other release is still set up,
#: with a warning that it is off the pinned baseline (B-5, Program Owner
#: 2026-12-21).
FIRMWARE = "2.7.26"
#: TAK and TAK_TRACKER send empty TAK packets on 2.7.26 (section 7, owner
#: test O-3), so every radio this sets up is a CLIENT.
DEVICE_ROLE = "CLIENT"
#: Seconds to wait for a radio to answer before it counts as not a radio.
CONNECT_TIMEOUT_S = 20
#: A region change reboots the radio; how long to keep trying to read it back.
READBACK_S = 90
#: Pause between admin messages to one radio (see apply()).
ADMIN_GAP_S = 0.5
#: Where udev lists USB serial devices by a name that survives replugging.
SERIAL_BY_ID = Path("/dev/serial/by-id")
#: The path the LoRa gateway opens (templates/units/ftx-lora-gw.service), so a
#: replacement radio needs no new unit file.
RADIO_LINK = Path("/run/fml-ftx-gw/radio")
#: The nodes' own channel on a gateway radio: the TAK host's heartbeat rides
#: it, so a participant radio, which holds only channel 0, can neither read nor
#: forge it (Program Owner, 2026-12-18). A relay radio in between still
#: repeats it: Meshtastic's default rebroadcast mode relays a packet on a
#: channel it does not hold (test/bench/lora-tx-burst.py). The name is the
#: gateway's --nodes-channel (ftx_render.py).
NODES_CHANNEL = "ftx-nodes"
NODES_CHANNEL_INDEX = 1
#: The secret every node shares, from which the nodes' channel key and the
#: heartbeat's key are derived with separate labels (fml-lora-gw.py
#: heartbeat_key).
NODES_SECRET = "NODES_KEY"  # noqa: S105 (a key name, not a secret)


@dataclass(frozen=True)
class Wanted:
    """The settings every radio of this deployment carries."""

    channel_name: str
    psk: bytes
    region: str
    #: The nodes' channel key, on a node's own gateway radio only.
    nodes_psk: bytes | None = None
    slot: int = FREQUENCY_SLOT["US"]["public"]


def nodes_channel_psk(secret: bytes) -> bytes:
    """Derive the nodes' 32-byte channel key from NODES_KEY."""
    return hmac.new(secret, b"ftx-nodes-channel", hashlib.sha256).digest()


def read_env(path: Path) -> dict[str, str]:
    """Read a KEY=value file."""
    out = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def wanted(conf: Path, gateway: bool = False) -> Wanted:
    """Read the channel the wizard chose from the node's configuration.

    gateway: the node's own radio, which also carries the nodes' channel.
    """
    dep = yaml.safe_load((conf / "deployment.yml").read_text())
    lora = dep.get("meshtastic") or {}
    name = lora.get("channel_name") or ""
    secrets = read_env(conf / "secrets.env")
    psk = base64.b64decode(secrets.get("MESHTASTIC_PSK", ""))
    region = MESHTASTIC_REGION.get(dep.get("region", ""))
    if not name or len(psk) != 32 or region is None:
        raise SystemExit(
            "no Meshtastic channel in this node's configuration: set the node "
            "up on the setup page first"
        )
    choice = lora.get("frequency", "public")
    slot = FREQUENCY_SLOT[region].get(choice)
    if slot is None:
        raise SystemExit(f"meshtastic.frequency {choice!r} is not public or private")
    nodes_psk = None
    if gateway:
        secret = base64.b64decode(secrets.get(NODES_SECRET, ""))
        if len(secret) < 32:
            raise SystemExit(
                f"no {NODES_SECRET} in this node's configuration: set the node up "
                "on the setup page again so the host hands it over"
            )
        nodes_psk = nodes_channel_psk(secret)
    return Wanted(name, psk, region, nodes_psk, slot)


def relay_mode(want: Wanted) -> str:
    """Return the rebroadcast mode: only a node's radio holds the nodes' channel."""
    return RELAY_PERSON if want.nodes_psk is None else RELAY_NODE


def apply(node: Any, want: Wanted) -> None:  # noqa: ANN401 - meshtastic is untyped
    """Write the deployment's settings to a connected radio (a meshtastic Node).

    One settings transaction, so the radio reboots once, at the end.
    """
    from meshtastic.protobuf import channel_pb2, config_pb2

    # The firmware wants an admin session key. Sent at once, the transaction's
    # first messages went out before the key's answer and the simulated
    # 2.7.26 radio applied only the channel (lab, 2026-12-14); so ask first,
    # wait, and space the writes.
    node.ensureSessionKey()
    time.sleep(ADMIN_GAP_S * 4)
    node.beginSettingsTransaction()
    time.sleep(ADMIN_GAP_S)
    lora = node.localConfig.lora
    lora.region = config_pb2.Config.LoRaConfig.RegionCode.Value(want.region)
    lora.use_preset = True
    lora.modem_preset = config_pb2.Config.LoRaConfig.ModemPreset.Value(MODEM_PRESET)
    lora.hop_limit = HOP_LIMIT
    lora.channel_num = want.slot
    lora.override_frequency = 0
    lora.frequency_offset = 0
    lora.tx_enabled = True
    lora.tx_power = 0
    node.writeConfig("lora")
    time.sleep(ADMIN_GAP_S)
    node.localConfig.device.role = config_pb2.Config.DeviceConfig.Role.Value(
        DEVICE_ROLE
    )
    node.localConfig.device.rebroadcast_mode = (
        config_pb2.Config.DeviceConfig.RebroadcastMode.Value(relay_mode(want))
    )
    node.writeConfig("device")
    time.sleep(ADMIN_GAP_S)
    where = node.localConfig.position
    where.position_broadcast_secs = POSITION_EVERY_S
    where.position_broadcast_smart_enabled = True
    where.broadcast_smart_minimum_distance = MOVED_M
    where.broadcast_smart_minimum_interval_secs = MOVED_EVERY_S
    node.writeConfig("position")
    time.sleep(ADMIN_GAP_S)
    ch = node.channels[0]
    ch.role = channel_pb2.Channel.Role.PRIMARY
    ch.settings.name = want.channel_name
    ch.settings.psk = want.psk
    ch.settings.module_settings.position_precision = POSITION_PRECISION
    node.writeChannel(0)
    time.sleep(ADMIN_GAP_S)
    if want.nodes_psk is not None:
        nodes = node.channels[NODES_CHANNEL_INDEX]
        nodes.role = channel_pb2.Channel.Role.SECONDARY
        nodes.settings.name = NODES_CHANNEL
        nodes.settings.psk = want.nodes_psk
        node.writeChannel(NODES_CHANNEL_INDEX)
        time.sleep(ADMIN_GAP_S)
    node.commitSettingsTransaction()


#: configure --pinned-only: the exit code when the radio runs another firmware.
OTHER_FIRMWARE = 3


def firmware(iface: Any) -> str | None:  # noqa: ANN401 - an open meshtastic interface
    """Return the radio's firmware release, as 2.7.26, or None if it did not say.

    The firmware sends its DeviceMetadata while the library connects
    (PhoneAPI STATE_SEND_METADATA); firmware_version is the release and the
    build's commit, as 2.7.26.abc1234 (bin/readprops.py).
    """
    version = getattr(getattr(iface, "metadata", None), "firmware_version", "")
    release = ".".join(str(version).split(".")[:3])
    return release if re.fullmatch(r"\d+\.\d+\.\d+", release) else None


def firmware_warning(iface: Any) -> str | None:  # noqa: ANN401 - as firmware()
    """Return a warning if this radio is off the pinned firmware, else None."""
    have = firmware(iface)
    if have == FIRMWARE:
        return None
    return (
        f"warning: the radio runs firmware "
        f"{have or 'of a version it did not report'}, not the pinned baseline "
        f"{FIRMWARE}; setting it up anyway. TAK traffic from 2.8.0 on does not "
        f"reach the gateway (B-19); flash {FIRMWARE} (DEPLOYMENT-GUIDE.md "
        "section 7) to be on the tested baseline"
    )


def mismatches(node: Any, want: Wanted) -> list[str]:  # noqa: ANN401 - as apply()
    """Return what on the radio differs from the deployment; empty when none."""
    from meshtastic.protobuf import config_pb2

    lora_t = config_pb2.Config.LoRaConfig
    lora, dev = node.localConfig.lora, node.localConfig.device
    where = node.localConfig.position
    ch = node.channels[0].settings if node.channels else None
    weak = want.region == "US" and lora.tx_power < FULL_POWER_DBM
    checks = [
        ("region", lora_t.RegionCode.Name(lora.region), want.region),
        ("modem preset", lora_t.ModemPreset.Name(lora.modem_preset), MODEM_PRESET),
        ("hop limit", lora.hop_limit, HOP_LIMIT),
        ("frequency slot", lora.channel_num, want.slot),
        ("exact frequency", lora.override_frequency, 0),
        ("frequency offset", lora.frequency_offset, 0),
        ("transmit", lora.tx_enabled, True),
        ("transmit power", lora.tx_power, 0 if weak else lora.tx_power),
        (
            "role",
            config_pb2.Config.DeviceConfig.Role.Name(dev.role),
            DEVICE_ROLE,
        ),
        (
            "relaying",
            config_pb2.Config.DeviceConfig.RebroadcastMode.Name(dev.rebroadcast_mode),
            relay_mode(want),
        ),
        ("position interval", where.position_broadcast_secs, POSITION_EVERY_S),
        ("position on moving", where.position_broadcast_smart_enabled, True),
        ("distance moved", where.broadcast_smart_minimum_distance, MOVED_M),
        (
            "interval on moving",
            where.broadcast_smart_minimum_interval_secs,
            MOVED_EVERY_S,
        ),
        ("channel name", ch.name if ch else None, want.channel_name),
        ("channel key", ch.psk if ch else None, want.psk),
        (
            "position precision",
            ch.module_settings.position_precision if ch else None,
            POSITION_PRECISION,
        ),
    ]
    if want.nodes_psk is not None:
        from meshtastic.protobuf import channel_pb2

        slot = (
            node.channels[NODES_CHANNEL_INDEX]
            if len(node.channels) > NODES_CHANNEL_INDEX
            else None
        )
        checks += [
            (
                "nodes channel",
                slot.settings.name if slot else None,
                NODES_CHANNEL,
            ),
            (
                "nodes channel role",
                channel_pb2.Channel.Role.Name(slot.role) if slot else None,
                "SECONDARY",
            ),
            ("nodes channel key", slot.settings.psk if slot else None, want.nodes_psk),
        ]
    out = []
    for label, have, need in checks:
        if have != need:
            shown = "(key differs)" if label.endswith("channel key") else repr(have)
            out.append(f"{label}: {shown}")
    return out


def channel_url(want: Wanted) -> str:
    """Return the channel as the Meshtastic apps' share link (Node.getURL)."""
    from meshtastic.protobuf import apponly_pb2, channel_pb2, config_pb2

    cs = apponly_pb2.ChannelSet()
    s = channel_pb2.ChannelSettings(name=want.channel_name, psk=want.psk)
    s.module_settings.position_precision = POSITION_PRECISION
    cs.settings.append(s)
    lora_t = config_pb2.Config.LoRaConfig
    cs.lora_config.use_preset = True
    cs.lora_config.modem_preset = lora_t.ModemPreset.Value(MODEM_PRESET)
    cs.lora_config.region = lora_t.RegionCode.Value(want.region)
    cs.lora_config.hop_limit = HOP_LIMIT
    cs.lora_config.channel_num = want.slot
    cs.lora_config.tx_enabled = True
    b = base64.urlsafe_b64encode(cs.SerializeToString()).decode().rstrip("=")
    return f"https://meshtastic.org/e/#{b}"


def connect(dev: str | None = None, tcp: str | None = None) -> Any:  # noqa: ANN401
    """Open a radio over USB serial or TCP (a simulated radio in the lab)."""
    if tcp:
        from meshtastic.tcp_interface import TCPInterface

        host, _, port = tcp.partition(":")
        return TCPInterface(
            host, portNumber=int(port or 4403), timeout=CONNECT_TIMEOUT_S
        )
    from meshtastic.serial_interface import SerialInterface

    return SerialInterface(dev, timeout=CONNECT_TIMEOUT_S)


def try_connect(dev: str | None, tcp: str | None, wait: float) -> Any | None:  # noqa: ANN401
    """Connect, or return None if nothing answers within wait seconds."""
    box: list[Any] = []

    def run() -> None:
        try:
            box.append(connect(dev, tcp))
        except Exception:
            return

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(wait)
    return box[0] if box else None


def configure(
    want: Wanted,
    dev: str | None = None,
    tcp: str | None = None,
    iface: Any = None,  # noqa: ANN401 - an open meshtastic interface
    pinned_only: bool = False,
) -> None:
    """Set one radio up and read it back after its reboot.

    iface: the radio already open on dev, if the caller has it. Opening a
    serial port twice in a row lost the second connection's configuration in
    the lab, so detect() hands over the one it found the radio with.

    pinned_only: change nothing on a radio with other firmware, and say which it has.
    """
    iface = iface or try_connect(dev, tcp, CONNECT_TIMEOUT_S + 5)
    if iface is None:
        raise SystemExit(f"no Meshtastic radio answered on {dev or tcp}")
    try:
        warning = firmware_warning(iface)
        if warning:
            print(warning, file=sys.stderr)
        # Named for the setup page (ftx_again.RADIO_LINE).
        number = getattr(getattr(iface, "myInfo", None), "my_node_num", None)
        if isinstance(number, int):
            print(f"radio !{number:08x}")
        if pinned_only and warning:
            print(f"firmware {firmware(iface) or 'unknown'}")
            raise SystemExit(OTHER_FIRMWARE)
        if not mismatches(iface.localNode, want):
            print("already set up for this exercise")
            return
        apply(iface.localNode, want)
    finally:
        iface.close()
    deadline = time.monotonic() + READBACK_S
    last: list[str] = ["the radio did not come back after its restart"]
    while time.monotonic() < deadline:
        time.sleep(5)
        iface = try_connect(dev, tcp, CONNECT_TIMEOUT_S + 5)
        if iface is None:
            continue
        try:
            last = mismatches(iface.localNode, want)
        finally:
            iface.close()
        if not last:
            print("set up and checked")
            return
    raise SystemExit("the radio did not take the settings: " + "; ".join(last))


def serial_devices(by_id: Path = SERIAL_BY_ID) -> list[str]:
    """USB serial devices by their stable name, sorted."""
    return sorted(str(p) for p in by_id.iterdir()) if by_id.is_dir() else []


def set_lora_device(conf: Path, dev: str) -> None:
    """Name dev as this node's gateway radio in node.yml."""
    path = conf / "node.yml"
    with directory_lock(conf):
        node = yaml.safe_load(path.read_text())
        node["lora_device"] = dev
        # B-22 / O-11: a cut during replacement also risks the node role.
        # Match install.sh's public node record without widening a private one.
        publish_record(
            path,
            yaml.safe_dump(node, sort_keys=False),
            public=bool(path.stat().st_mode & stat.S_IROTH),
        )


def detect(conf: Path, devices: list[str]) -> str | None:
    """Set up the first device that answers as a radio; return its path."""
    want = wanted(conf, gateway=True)
    for dev in devices:
        iface = try_connect(dev, None, CONNECT_TIMEOUT_S + 5)
        if iface is None:
            continue
        configure(want, dev=dev, iface=iface)
        set_lora_device(conf, dev)
        return dev
    return None


def point_link(link: Path, dev: str) -> None:
    """Point link at dev, replacing any older link in one step."""
    link.parent.mkdir(parents=True, exist_ok=True)
    tmp = link.with_name(link.name + ".new")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(dev)
    tmp.replace(link)


def ensure(conf: Path, link: Path, devices: list[str]) -> str | None:
    """Find the gateway's radio, or a replacement for it; return its path.

    The radio named in node.yml is used as it is when plugged in. Otherwise any
    other USB serial device that answers as a Meshtastic radio is set up to the
    exercise's channel and becomes the node's radio, so swapping a dead radio
    in the field needs only the swap (resiliency fix 2, backlog B-22).
    """
    node = yaml.safe_load((conf / "node.yml").read_text()) or {}
    named = node.get("lora_device") or ""
    if named and Path(named).exists():
        found: str | None = named
        # A radio set up before the nodes' channel existed gets it now; one
        # already set up answers "already set up" and nothing is written.
        # A radio that does not answer is still handed to the gateway, as
        # before, whose own reconnect handles it.
        try:
            configure(wanted(conf, gateway=True), dev=named)
        except SystemExit as e:
            print(f"radio left as it is: {e}", file=sys.stderr)
    else:
        found = detect(conf, [d for d in devices if d != named])
    if found:
        point_link(link, found)
    return found


def stable_name(dev: str | None, conf: Path, devices: list[str]) -> str:
    """Return the radio's by-id name, which survives unplugging.

    ttyACM0 can come back as ttyACM1 (bench, 2026-12-18). With no --dev, the
    node's own radio, else the only device plugged in.
    """
    if dev:
        same = [d for d in devices if Path(d).resolve() == Path(dev).resolve()]
        if not same and not dev.startswith(str(SERIAL_BY_ID)):
            have = ", ".join(devices) or "no USB serial device"
            raise ftx_usb_power.PowerError(f"{dev} is not plugged in; found {have}")
        return same[0] if same else dev
    path = conf / "node.yml"
    node = yaml.safe_load(path.read_text()) if path.exists() else {}
    if named := (node or {}).get("lora_device"):
        return str(named)
    if len(devices) == 1:
        return devices[0]
    raise ftx_usb_power.PowerError("name the radio with --dev")


def wait_for_answer(dev: str, seconds: float = READBACK_S) -> None:
    """Wait until the radio is back on USB and answers."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if Path(dev).exists():
            iface = try_connect(dev, None, CONNECT_TIMEOUT_S + 5)
            if iface is not None:
                iface.close()
                return
        time.sleep(2)
    raise ftx_usb_power.PowerError(
        f"{dev} still does not answer. A radio with its own battery keeps running "
        "through this: restart it by its button"
    )


def power_cycle(dev: str | None, conf: Path, confirmed: bool) -> int:
    """Cut and restore USB power for a radio that stopped answering."""
    try:
        radio = stable_name(dev, conf, serial_devices())
        ftx_usb_power.check_board(Path("/"))
        if not confirmed:
            print(
                f"would cut power to every USB device on this node to revive {radio}; "
                "a USB mesh link drops for up to a minute. Add --yes to do it."
            )
            return 2
        print(f"cutting USB power for {ftx_usb_power.OFF_S:g} s", flush=True)
        ftx_usb_power.ignore_disconnects()
        ftx_usb_power.power_cycle(Path("/"), lambda: wait_for_answer(radio))
    except (ftx_usb_power.PowerError, OSError, subprocess.SubprocessError) as e:
        print(f"power cycle: {e}", file=sys.stderr)
        return 1
    print(f"{radio} answers")
    return 0


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "command",
        choices=["check", "configure", "detect", "ensure", "power-cycle", "url"],
    )
    p.add_argument("--conf", type=Path, default=Path("/etc/fml-ftx"))
    p.add_argument("--dev")
    p.add_argument("--pinned-only", action="store_true", help="configure: see there")
    p.add_argument("--yes", action="store_true", help="power-cycle: do it")
    p.add_argument("--tcp", help="a simulated radio's HOST[:PORT], for the lab")
    p.add_argument("--link", type=Path, default=RADIO_LINK)
    a = p.parse_args(argv)
    # The library logs a traceback each time a radio drops the link to reboot,
    # which configure() expects; its own message says what went wrong.
    logging.getLogger("meshtastic").setLevel(logging.CRITICAL)
    if a.command == "power-cycle":
        return power_cycle(a.dev, a.conf, a.yes)
    if a.command == "url":
        print(channel_url(wanted(a.conf)))
    elif a.command == "check":
        if not a.dev or a.tcp:
            p.error("check needs a USB device")
        from meshtastic.serial_interface import SerialInterface

        # Meshtastic 2.7.11 mesh_interface.py: "NODELESS_WANT_CONFIG_ID if
        # noNodes else None". By default the client asks for the peer list.
        # StreamInterface.__init__ calls "self.waitForConfig()" on automatic
        # connect, which also waits for "nodes". Connect explicitly instead.
        iface = SerialInterface(a.dev, connectNow=False, noNodes=True)
        try:
            iface.connect()
            return 0 if iface.isConnected.is_set() and iface.myInfo is not None else 1
        except Exception:
            return 1
        finally:
            iface.close()
    elif a.command == "configure":
        if not (a.dev or a.tcp):
            p.error("configure needs --dev or --tcp")
        configure(wanted(a.conf), a.dev, a.tcp, pinned_only=a.pinned_only)
    elif a.command == "ensure":
        dev = ensure(a.conf, a.link, serial_devices())
        print(dev or "no Meshtastic radio plugged in")
        return 0 if dev else 1
    else:
        dev = detect(a.conf, serial_devices())
        if dev:
            print(dev)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
