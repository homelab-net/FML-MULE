#!/usr/bin/env python3
"""Render one FTX 2027 experimental node's configuration from deployment data.

EXPERIMENTAL TRACK. This file belongs to the January 2027 initial experimental
capability (``docs/experiments/ftx-2027-iec/``). It is not the production
renderer: that is ``mule.configuration`` (FML-ADR-083), which refuses on every
value an open trade still owns. This one renders a deliberately simplified
two-or-more-node deployment the Program Owner directed on 2026-12-13, and every
place it departs from a production decision is listed in
``docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md``.

Inputs, kept apart on purpose (tasking section 7):

- ``deployment.yml``: what every node of one deployment shares. Safe to copy
  between nodes; carries no secret and no real identity.
- ``node.yml``: this node's name, role, address and interfaces.
- ``secrets.env``: generated on the node by ``install.sh``, mode 0600, never
  committed. Only ``render`` reads it, and only to fill the few files that need
  a secret (the access point passphrase).
- ``regions/<id>/profile.yml``: the repository's region profile. The access
  point channel and country come from it, never from a literal here.

Usage:
  ftx_render.py check  --deployment D --node N
  ftx_render.py render --deployment D --node N --secrets S --out DIR
"""

from __future__ import annotations

import argparse
import hashlib
import html
import ipaddress
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_look

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"
REPO = HERE.parents[1]

#: The roles a node may take. "authority" runs the one predefined OpenTAKServer
#: (tasking section 3: "One predefined authoritative OTS instance"); "access"
#: extends the access network over HaLow, and the maps over the Wi-Fi mesh or a
#: cable only (FML-ADR-092). Any node may carry a
#: LoRa gateway: the authority's relays all the time, an access node's only
#: while the authority cannot be reached, so each message crosses LoRa once.
ROLES = ("authority", "access")
#: Radio links a node may join the mesh by (node file mesh_links): the HaLow
#: HAT (FML-ADR-062) and a conventional Wi-Fi radio (backlog B-24).
# B-24 and O-15 use the same candidates in setup and status.
# See docs/evidence/TBR-RF-01/2026-10-10-awus036acm-one-hop-mesh-card.md
# and halow-hat/README.md. The HAT module still awaits O-15 confirmation.
MESH_DRIVERS = {"halow": "morse", "wifi": "mt76x2u"}
MESH_BEARERS = tuple(MESH_DRIVERS)
#: Fixed names for the mesh radios (templates/mesh-radio.link). The kernel
#: numbers wlan1, wlan2 in probe order, so a HaLow HAT and a USB Wi-Fi radio
#: could swap names, and profiles, at any start.
MESH_NAMES = {"halow": "halow0", "wifi": "wmesh0"}
#: What systemd.link(5) Driver= matches: the bound driver's own name.
#: MorseMicro/morse_driver 7a636e45, spi.c: .name = "morse_spi".
MESH_LINK_DRIVERS = {"halow": "morse_spi", "wifi": "mt76x2u"}
#: A kernel module's name, and a MAC address as sysfs writes it.
DRIVER_PATTERN = re.compile(r"[a-z0-9_-]{1,40}", re.IGNORECASE)
ADDRESS_PATTERN = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")
#: The largest packet given to each mesh radio. A full 1500-byte packet is 1524
#: with batman-adv's header, and its kernel message asks for 1560. The HaLow HAT
#: carries at most 1518 and drops the rest without a word (two Pi 4s, 2026-12-25),
#: although its driver accepts 2304. At 1500 batman-adv splits the packet itself.
MESH_MTU = {"halow": 1500, "wifi": 1560}
#: secrets.env key for every mesh link's SAE passphrase.
MESH_SECRET = "MESH_SAE"  # noqa: S105 (a key name, not a secret)
#: The nodes' shared secret: the nodes' LoRa channel key and the TAK host's
#: heartbeat key are derived from it (ftx_radio.py, fml-lora-gw.py; B-26).
NODES_SECRET = "NODES_KEY"  # noqa: S105 (a key name, not a secret)
#: Where the node keeps it for the gateway's LoadCredential=, root-only.
NODES_KEY_FILE = "/etc/fml-ftx/nodes.key"
#: The nodes' channel name on a gateway radio (ftx_radio.NODES_CHANNEL).
NODES_CHANNEL = "ftx-nodes"
#: Meshtastic's channel name limit: protobufs channel.options,
#: "*ChannelSettings.name max_size:12", a C string, so 11 bytes and its end.
CHANNEL_NAME_MAX_BYTES = 11

#: Keys that would put a secret into a file meant to be copied between nodes.
#: The check is by key name, which is the mistake that actually happens.
SECRET_KEY_PATTERN = re.compile(r"(psk|passphrase|password|secret|token|key)$", re.I)

#: Hostnames the deployment publishes on its local DNS. Fixed names, because the
#: participant guide tells people what to type; the domain is deployment data.
SERVICE_NAMES = ("ots", "maps", "enroll", "status", "go")
#: What avahi-daemon calls a node for itself. It is not published; the name people
#: type, ftx_look.WEB, is in avahi-hosts and leads to the TAK host (Program Owner,
#: 2027-01-01: one address for setup, the browser map and video).
MDNS_NAME = "ftx-node"
#: What phones ask to learn whether a Wi-Fi has internet: iPhone, then Android.
#: Each node answers for them itself, so the phone opens the join page
#: (ftx_go.py, B-34). Plain HTTP only; nothing else of these companies is.
PROBE_HOSTS = (
    "captive.apple.com",
    "connectivitycheck.gstatic.com",
    "connectivitycheck.android.com",
    "clients3.google.com",
)

#: A map id becomes a URL path segment and a Martin source id.
MAP_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
#: A map that only sharpens another (ftx_sharper.py). It is served and copied to
#: the other nodes like any map, and left out of every list a person sees.
ADDON_PATTERN = re.compile(r"^aor-\d{6}-\d{4}-(close[1-9]|fine[1-3])$")

#: Where the LoRa gateway opens its radio. ftx_radio.py ensure (RADIO_LINK
#: there) points it at the plugged-in radio before each start (backlog B-22).
RADIO_LINK = "/run/fml-ftx-gw/radio"

#: The access node that keeps a copy of the TAK host and takes over when it is
#: gone (backlog B-26): the first node to join, the only one in a two-node
#: deployment.
STANDBY_INDEX = 2
#: The TAK host's heartbeat files (ftx_failover.py, B-26): the takeover number
#: the host sends, the flag that makes it hand over, and the newest heartbeat a
#: gateway heard from another node.
EPOCH_FILE = "/var/lib/fml-ftx/epoch"
HANDOVER_FILE = "/run/fml-ftx-gw/handover"
HEARTBEAT_FILE = "/run/fml-ftx-gw/heartbeat.json"
#: fml-lora-gw.py --radio-heard, read by ftx_status.py (B-41).
RADIO_HEARD_FILE = "/run/fml-ftx-gw/radio-heard.json"
#: Exists while the host's start-up gate has failed (units/ftx-host-gate.service).
GATE_FAILED_FILE = "/run/fml-ftx-host-gate-failed"
#: Exists while a running host cannot get its address back (ftx_failover.py, BB-104).
ADDRESS_LOST_FILE = "/run/fml-ftx-host-address-lost"

#: hostapd ssid limit (IEEE 802.11: SSID is 0-32 octets).
SSID_MAX_BYTES = 32
#: An interface name as it goes into hostapd, networkd and a unit's device
#: name (sys-subsystem-net-devices-<name>.device). Linux allows 15 bytes
#: (IFNAMSIZ 16, with its end). Lowercase letters and digits only. systemd.unit(5),
#: String Escaping: "all other characters which are not ASCII alphanumerics,
#: ":", "_" or "." are replaced by C-style "\x2d" escapes", so wl-ap0 bound the
#: access point to a device unit that never appears; and "%" starts a specifier.
INTERFACE_PATTERN = re.compile(r"[a-z][a-z0-9]{0,14}")
#: A Meshtastic channel name as it goes into the gateway's ExecStart= as one
#: argument: no space, no "%" specifier, no leading "-" an option parser reads.
CHANNEL_NAME_PATTERN = re.compile(
    rf"[A-Za-z0-9][A-Za-z0-9_-]{{0,{CHANNEL_NAME_MAX_BYTES - 1}}}"
)
#: hostapd.conf: "This can be either entered as a 256-bit secret in hex format
#: (64 hex digits), wpa_psk, or as an ASCII passphrase (8..63 characters)".
WIFI_PSK_MIN, WIFI_PSK_MAX = 8, 63

#: Seconds between relayed positions per TAK identity. A TAKPacket of about
#: 100 bytes takes about 1 s on air at US LongFast (SF11, 250 kHz, CR 4/5,
#: 16-symbol preamble; the LoRa time-on-air formula, worked in
#: VERIFICATION-AND-BACKLOG.md section 4), and every relay hop sends it again.
#: Firmware 2.7.26 stops some sends above 40 % channel use (airtime.h
#: max_channel_util_percent). Ten phones every 60 s through two relays would
#: need about 50 %; every 120 s, about 25 %. So one position each 12 s, shared by
#: everyone: 10 phones get 120 s each, 5 or fewer get 60 s, and more people wait
#: longer (fml-lora-gw.py --pli-spacing; Program Owner, 2026-12-27).
LORA_PLI_INTERVAL_S = 60
LORA_PLI_SPACING_S = 12

#: OpenTAKServer's mutual-TLS CoT port, the one phones and the gateway use
#: (templates/nginx-ots.conf and the eud_handler_ssl unit).
TAK_TLS_PORT = 8089


class DeploymentError(ValueError):
    """The deployment data cannot produce a working, compliant node."""


@dataclass(frozen=True)
class Node:
    """The resolved values one node is rendered from."""

    name: str
    role: str
    index: int
    address: ipaddress.IPv4Address
    network: ipaddress.IPv4Network
    authority: ipaddress.IPv4Address
    ap_interface: str
    uplink_interface: str
    lora_device: str | None
    mesh_links: tuple[dict[str, str], ...] = ()
    #: Random per node, kept through role changes (BB-37); None on older files.
    identity: str | None = None


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text("utf-8"))
    if not isinstance(data, dict):
        raise DeploymentError(f"{path}: expected a mapping at the top level")
    return data


def find_secret_keys(data: Any, where: str = "") -> list[str]:  # noqa: ANN401
    """Return the dotted paths of keys whose names say they hold a secret."""
    found: list[str] = []
    if isinstance(data, dict):
        for k, v in data.items():
            path = f"{where}.{k}" if where else str(k)
            if SECRET_KEY_PATTERN.search(str(k)):
                found.append(path)
            found.extend(find_secret_keys(v, path))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            found.extend(find_secret_keys(v, f"{where}[{i}]"))
    return found


#: The Program Owner's FTX radio decisions, laid over the region profile.
OWNER_DECISIONS = "os/ftx-2027-iec/owner-decisions.yml"


def load_region(region_id: str, root: Path = REPO) -> dict[str, Any]:
    """Read the repository's region profile, with the owner's FTX decisions.

    owner-decisions.yml may set a value the profile leaves undecided, for
    this exercise only; it never overrides a value the profile has decided.
    """
    path = root / "regions" / region_id / "profile.yml"
    if not path.is_file():
        raise DeploymentError(f"region profile {path} does not exist")
    region = _load_yaml(path)
    decisions = root / OWNER_DECISIONS
    overlay = (_load_yaml(decisions) if decisions.is_file() else {}) or {}
    for section, values in (overlay.get(region_id) or {}).items():
        target = region.setdefault(section, {})
        for key, value in values.items():
            if target.get(key, "TBD") not in ("TBD", None, value):
                raise DeploymentError(
                    f"owner-decisions.yml sets {section}.{key}, which the "
                    f"region profile {region_id} already decides"
                )
            target[key] = value
    return region


def resolve_ap(deployment: dict[str, Any], region: dict[str, Any]) -> dict[str, Any]:
    """Pick the access point channel and country from the region profile.

    A deployment may name a different channel only if the profile permits it:
    the profile's ap_channel, or a 2.4 GHz non-DFS channel when the profile
    permits 2.4 GHz (its own comment names 1, 6 and 11 as the fallback).
    """
    country = (region.get("region") or {}).get("country_code")
    wifi = region.get("wifi") or {}
    default = wifi.get("ap_channel")
    bands = wifi.get("permitted_bands") or []
    if country in (None, "TBD") or default in (None, "TBD"):
        raise DeploymentError("region profile has no decided AP country or channel")
    wanted = (deployment.get("wifi") or {}).get("channel", default)
    permitted = {default}
    if "2.4GHz" in bands:
        permitted |= {1, 6, 11}
    if wanted not in permitted:
        raise DeploymentError(
            f"AP channel {wanted} is not permitted by the region profile "
            f"(permitted here: {sorted(permitted)})"
        )
    if wanted in (1, 6, 11):
        return {"country": country, "channel": wanted, "hw_mode": "g", "ieee80211ac": 0}
    return {"country": country, "channel": wanted, "hw_mode": "a", "ieee80211ac": 1}


#: The 2.4 GHz channels that do not overlap (resolve_ap permits these three).
CHANNELS_24 = (1, 6, 11)


def node_ap(
    ap: dict[str, Any], index: int, mesh_channel: object = None
) -> dict[str, Any]:
    """Give each node its own 2.4 GHz channel, so nodes in range do not share one.

    Program Owner, 2026-12-18: the host (index 1) keeps the deployment's
    channel, the next node takes the next of 1, 6 and 11, and so on round
    them, so only a fourth node within range of the first shares its channel.
    Phones find the same network name on any channel. A 5 GHz access point
    keeps the profile's one permitted channel. A channel the mule-to-mule mesh
    uses, if it is ever on 2.4 GHz, is left to it: an access point there would
    share its air with every message between the nodes.
    """
    if ap["hw_mode"] != "g" or ap["channel"] not in CHANNELS_24:
        return ap
    first = ap["channel"]
    order = [first, *(c for c in CHANNELS_24 if c != first)]
    order = [c for c in order if c != mesh_channel]
    return {**ap, "channel": order[(index - 1) % len(order)]}


def resolve_node(deployment: dict[str, Any], node: dict[str, Any]) -> Node:
    """Validate one node against its deployment and return its resolved values."""
    lan = deployment.get("lan") or {}
    try:
        network = ipaddress.IPv4Network(lan["prefix"], strict=True)
        authority = ipaddress.IPv4Address(lan["authority_address"])
        address = ipaddress.IPv4Address(node["address"])
    except (KeyError, ValueError) as e:
        raise DeploymentError(f"bad LAN addressing: {e}") from e
    if network.prefixlen > 22:
        raise DeploymentError("the LAN prefix must be /22 or larger")
    for what, a in (("authority_address", authority), ("node address", address)):
        if a not in network:
            raise DeploymentError(f"{what} {a} is outside {network}")
    role = node.get("role")
    if role not in ROLES:
        raise DeploymentError(f"node role must be one of {ROLES}, not {role!r}")
    if (role == "authority") != (address == authority):
        raise DeploymentError(
            "the authority node, and only it, shall hold lan.authority_address"
        )
    index = node.get("index")
    if not isinstance(index, int) or index not in NODE_INDEXES:
        raise DeploymentError("node index must be an integer from 1 to 9")
    name = str(node.get("name", ""))
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", name):
        raise DeploymentError(f"node name {name!r} is not a valid hostname label")
    for field, default in (("ap_interface", "wlan0"), ("uplink_interface", "eth0")):
        iface = node.get(field, default)
        if not (isinstance(iface, str) and INTERFACE_PATTERN.fullmatch(iface)):
            raise DeploymentError(
                f"{field} {iface!r} must match {INTERFACE_PATTERN.pattern}"
            )
    identity = node.get("identity")
    if identity is not None and not (
        isinstance(identity, str) and NODE_IDENTITY.fullmatch(identity)
    ):
        raise DeploymentError("node identity must be six lowercase hex digits")
    return Node(
        name=name,
        role=role,
        index=index,
        address=address,
        network=network,
        authority=authority,
        ap_interface=str(node.get("ap_interface", "wlan0")),
        uplink_interface=str(node.get("uplink_interface", "eth0")),
        lora_device=node.get("lora_device"),
        mesh_links=tuple(_mesh_links(node)),
        identity=identity,
    )


def _mesh_links(node: dict[str, Any]) -> list[dict[str, str]]:
    """Validate the node's radio mesh links: interface name and bearer."""
    out = []
    for link in node.get("mesh_links") or []:
        iface = str((link or {}).get("interface", ""))
        bearer = (link or {}).get("bearer")
        if not INTERFACE_PATTERN.fullmatch(iface):
            raise DeploymentError(f"mesh link interface {iface!r} is not a usable name")
        if bearer not in MESH_BEARERS:
            raise DeploymentError(
                f"mesh link bearer must be one of {MESH_BEARERS}, not {bearer!r}"
            )
        if iface in (str(node.get("ap_interface", "wlan0")), "br0", "bat0"):
            raise DeploymentError(f"{iface} cannot be both a mesh link and {iface}")
        out.append({"interface": iface, "bearer": bearer, **_own_adapter(link, bearer)})
    if len({x["interface"] for x in out}) != len(out):
        raise DeploymentError("a mesh link interface is listed twice")
    return out


def _own_adapter(link: dict[str, Any], bearer: str) -> dict[str, str]:
    """Validate the adapter a Wi-Fi link is tied to (ftx_hardware.link_for), if any."""
    driver, address = link.get("driver"), link.get("address")
    if driver is None and address is None:
        return {}
    if bearer != "wifi":
        raise DeploymentError("only a Wi-Fi mesh link names its own adapter")
    if not (isinstance(driver, str) and DRIVER_PATTERN.fullmatch(driver)):
        raise DeploymentError(f"mesh link driver {driver!r} is not a usable name")
    if not (isinstance(address, str) and ADDRESS_PATTERN.fullmatch(address)):
        raise DeploymentError(f"mesh link address {address!r} is not a MAC address")
    return {"driver": driver, "address": address}


def with_identity(
    node: dict[str, Any], rand: Callable[[int], bytes] = os.urandom
) -> dict[str, Any]:
    """Return the node file with an identity, adding one if it has none.

    A node installed before identities (BB-37, 2026-12-19) had none, so the
    installer adds one: without it the node keeps the mesh addresses of its
    index, which a standby takes over with the host's.
    """
    held = node.get("identity")
    if isinstance(held, str) and NODE_IDENTITY.fullmatch(held):
        return node
    return {**node, "identity": rand(3).hex()}


def pin_mesh_links(node: dict[str, Any]) -> dict[str, Any]:
    """Return the node with each mesh radio under its fixed name.

    For a node set up before the names were fixed. Two radios of one bearer
    cannot share a name, so those stay as they are.
    """
    links = node.get("mesh_links") or []
    bearers = [x.get("bearer") for x in links]
    if not links or len(set(bearers)) != len(bearers):
        return node
    return {
        **node,
        "mesh_links": [
            {**x, "interface": MESH_NAMES.get(x.get("bearer"), x.get("interface"))}
            for x in links
        ],
    }


def wan_drivers() -> list[str]:
    """Return the USB network drivers templates/wan.network gives to networkd."""
    text = (TEMPLATES / "wan.network").read_text("utf-8")
    line = next(x for x in text.splitlines() if x.startswith("Driver="))
    return line.removeprefix("Driver=").split()


def unmanaged_devices(node: dict[str, Any]) -> str:
    """Return NetworkManager's unmanaged-devices= line for this node.

    Every interface networkd or wpa_supplicant@ owns, and the mesh radios under
    their fixed names even before one is configured. Also every USB network by its
    driver, as wan.network matches it: a phone's interface has no fixed name, and
    NetworkManager and networkd both asked an iPhone for an address (the iPhone
    session of 2026-12-30, BB-136). NetworkManager.conf(5), Device List Format:
    "driver:DRIVER Match the device driver as reported by "nmcli -f
    GENERAL.DRIVER,GENERAL.DRIVER-VERSION device show". "DRIVER" must match the
    driver name exactly and does not support globbing." (NetworkManager's
    man/NetworkManager.conf.xml at 3f17e8ad.) Without them NetworkManager takes
    every new USB network as its own, which is its default.
    """
    drivers = [f"driver:{d}" for d in wan_drivers()]
    names = [
        "br0",
        str(node.get("ap_interface", "wlan0")),
        str(node.get("uplink_interface", "eth0")),
        *(str(x["interface"]) for x in node.get("mesh_links") or []),
        *MESH_NAMES.values(),
    ]
    unique = dict.fromkeys(names)
    return "unmanaged-devices=" + ";".join(
        [*(f"interface-name:{n}" for n in unique), *drivers]
    )


def service_names(domain: str, n: Node) -> dict[str, str]:
    """Return each service name and its address as this node answers it."""
    return {
        f"ots.{domain}": str(n.authority),
        **{f"{s}.{domain}": str(n.address) for s in SERVICE_NAMES if s != "ots"},
    }


#: The part of /etc/hosts this track owns.
HOSTS_BEGIN = "# FTX names, written by install.sh"
HOSTS_END = "# end of FTX names"


def hosts_file(old: str, names: dict[str, str]) -> str:
    """Return /etc/hosts with this node's service names in one marked part."""
    kept, skip = [], False
    for line in old.splitlines():
        if line == HOSTS_BEGIN:
            skip = True
        elif line == HOSTS_END:
            skip = False
        elif not skip:
            kept.append(line)
    rows = [f"{address} {name}" for name, address in names.items()]
    return "\n".join([*kept, HOSTS_BEGIN, *rows, HOSTS_END]) + "\n"


def wifi_frequency_mhz(channel: int) -> int:
    """Centre frequency of a 2.4 or 5 GHz Wi-Fi channel (IEEE 802.11 numbering)."""
    if 1 <= channel <= 13:
        return 2407 + 5 * channel
    if 32 <= channel <= 177:
        return 5000 + 5 * channel
    raise DeploymentError(f"Wi-Fi channel {channel} is not a 2.4 or 5 GHz channel")


def resolve_mesh(
    deployment: dict[str, Any], region: dict[str, Any], n: Node
) -> list[dict[str, Any]]:
    """Return each mesh link's radio settings, from the region profile.

    A link renders only where the region profile permits its bearer and the
    channel has been decided; nothing here picks a channel itself.
    """
    country = (region.get("region") or {}).get("country_code")
    out = []
    for link in n.mesh_links:
        if country in (None, "TBD"):
            raise DeploymentError("region profile has no decided country")
        if link["bearer"] == "halow":
            halow = region.get("halow") or {}
            if halow.get("permitted") is not True:
                raise DeploymentError(
                    "HaLow is not marked permitted in the region profile "
                    "(halow.permitted; TBR-RF-02, and the HAT's FCC grant)"
                )
            dep = deployment.get("halow") or {}
            channel, op_class = dep.get("channel"), dep.get("op_class")
            if not isinstance(channel, int) or not isinstance(op_class, int):
                raise DeploymentError(
                    "a HaLow mesh link needs halow.channel and halow.op_class, "
                    "from Morse's channel table, in the deployment (TBR-RF-02)"
                )
            out.append(
                {**link, "country": country, "channel": channel, "op_class": op_class}
            )
        else:
            channel = (region.get("wifi") or {}).get("mesh_channel")
            if not isinstance(channel, int):
                raise DeploymentError(
                    "a Wi-Fi mesh link needs wifi.mesh_channel decided in the "
                    "region profile (TBR-RF-01)"
                )
            out.append(
                {**link, "country": country, "frequency": wifi_frequency_mhz(channel)}
            )
    return out


#: The administrator's address on a node's Ethernet port: 169.254.77.<index>.
ADMIN_PREFIX = "169.254.77."


def join_range(network: ipaddress.IPv4Network) -> str:
    """Return the /24 a node takes while it joins from the HaLow side (x.y.255.0/24).

    The same range as ftx_setup.join_network, which accepts node join requests
    only from it; bridge-filter.nft drops it on the phones' Wi-Fi (B-25).
    """
    return f"{network.network_address + (255 << 8)}/24"


def admin_address(n: Node) -> str:
    """Return this node's address on its Ethernet port, for SSH by cable.

    The Program Owner, 2026-12-19: "SSH with the device credentials is
    acceptable over any means". The port carries the mesh, so it had no
    address and a laptop cabled to it reached nothing. An IPv4 link-local
    address, so a laptop that gets no DHCP answer and takes one in
    169.254.0.0/16 reaches the node with nothing set. By index, so two nodes
    cabled together differ; Duplicate Address Detection covers the rest.
    """
    return f"{ADMIN_PREFIX}{n.index}"


#: A node's own identity, written once by ftx_setup.write_conf (BB-37).
NODE_IDENTITY = re.compile(r"[0-9a-f]{6}")


def node_mac(
    deployment: dict[str, Any], index: int, device: int, identity: str | None = None
) -> str:
    """Return a stable, locally administered MAC for one of a node's devices.

    Unique per deployment, node and device (1 br0, 2 bat0, 3 the bat0
    anchor), so it does not depend on /etc/machine-id, which a cloned SD card
    repeats. From the node's own identity where it has one, which it keeps
    through a takeover: keyed by index, a standby that took over had the old
    host's MACs, so when the old host came back batman-adv dropped each one's
    packets as its own, the bridges dropped each other's frames, and Duplicate
    Address Detection could not see the other host (BB-37, 2026-12-19). By
    index only for a node file written before identities.
    """
    d = hashlib.sha256(str(deployment.get("name", "")).encode()).digest()
    if identity is not None:
        i = bytes.fromhex(identity)
        return f"02:{d[0]:02x}:{i[0]:02x}:{i[1]:02x}:{i[2]:02x}:{device:02x}"
    return f"02:{d[0]:02x}:{d[1]:02x}:{d[2]:02x}:{index:02x}:{device:02x}"


#: A mesh ID the setup page made: random, short enough to type in a join code.
MESH_ID = re.compile(r"ftx-[0-9a-f]{6}")


def mesh_id(deployment: dict[str, Any]) -> str:
    """Return the 802.11s mesh ID: stable per deployment, no name on the air.

    A deployment made on the setup page carries its own (mesh_id); an older
    one takes it from a hash of its name.
    """
    own = deployment.get("mesh_id")
    if isinstance(own, str) and MESH_ID.fullmatch(own):
        return own
    digest = hashlib.sha256(str(deployment.get("name", "")).encode()).hexdigest()
    return f"ftx-{digest[:12]}"


def dhcp_slice(n: Node) -> tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]:
    """Give each node a disjoint DHCP range inside the deployment prefix.

    Every node runs its own DHCP server on the shared layer 2 segment, so phones
    still get an address when the authority is down. Ranges never overlap, so
    two servers do not hand a new phone the same address. Node i owns the /24 at
    offset i inside the prefix, hosts .10 to .250. A phone that comes from another
    node keeps that node's address (templates/dnsmasq.conf, BB-75).
    """
    found = _slice(n.network, n.index)
    if found is None:
        raise DeploymentError(f"node index {n.index} has no DHCP slice in {n.network}")
    return found


#: The node indexes resolve_node accepts, and so the DHCP slices there can be.
NODE_INDEXES = range(1, 10)


def _slice(
    network: ipaddress.IPv4Network, index: int
) -> tuple[ipaddress.IPv4Address, ipaddress.IPv4Address] | None:
    base = int(network.network_address) + 256 * index
    first, last = ipaddress.IPv4Address(base + 10), ipaddress.IPv4Address(base + 250)
    return (first, last) if last in network else None


def dhcp_ranges(
    network: ipaddress.IPv4Network,
) -> list[tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]]:
    """Return every node's DHCP range in the prefix, whichever nodes exist yet."""
    return [s for i in NODE_INDEXES if (s := _slice(network, i)) is not None]


def resolve_maps(deployment: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate the map list: ids, files, zoom ranges, attribution."""
    out = []
    for m in deployment.get("maps") or []:
        mid = str(m.get("id", ""))
        if not MAP_ID_PATTERN.fullmatch(mid):
            raise DeploymentError(f"map id {mid!r} must match {MAP_ID_PATTERN.pattern}")
        fmt = m.get("format", "jpg")
        if fmt not in ("jpg", "png"):
            raise DeploymentError(f"map {mid}: raster format must be jpg or png")
        zmin, zmax = int(m.get("min_zoom", 0)), int(m.get("max_zoom", 0))
        if not 0 <= zmin <= zmax <= 20:
            raise DeploymentError(f"map {mid}: zoom range {zmin}-{zmax} is invalid")
        if not m.get("attribution"):
            raise DeploymentError(f"map {mid}: attribution is required (licensing)")
        out.append(
            {
                "id": mid,
                "title": str(m.get("title", mid)),
                "format": fmt,
                "min_zoom": zmin,
                "max_zoom": zmax,
                "attribution": str(m["attribution"]),
            }
        )
    if len({m["id"] for m in out}) != len(out):
        raise DeploymentError("map ids must be unique")
    return out


def to_look_at(maps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the maps a person can choose: all but the add-ons."""
    return [m for m in maps if not ADDON_PATTERN.fullmatch(str(m["id"]))]


def check_map_stores(maps: list[dict[str, Any]], maps_dir: Path) -> None:
    """Refuse a map whose MBTiles disagrees with what the deployment says.

    The map source tells the phone which zooms and which format to ask for; a
    source claiming z16 jpg against a z14 png store shows blank map past z14.
    A store not yet present is skipped: the check runs again on the node.
    """
    import sqlite3

    for m in maps:
        path = maps_dir / f"{m['id']}.mbtiles"
        if not path.is_file():
            continue
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        meta = dict(db.execute("SELECT name, value FROM metadata"))
        db.close()
        want = {"format": m["format"], "minzoom": str(m["min_zoom"])}
        want["maxzoom"] = str(m["max_zoom"])
        wrong = {k: (v, meta.get(k)) for k, v in want.items() if meta.get(k) != v}
        if wrong:
            raise DeploymentError(
                f"map {m['id']}: deployment and store disagree "
                + ", ".join(f"{k} {a} vs {b}" for k, (a, b) in wrong.items())
            )


def check(deployment: dict[str, Any], node: dict[str, Any], root: Path = REPO) -> Node:
    """Every refusal the renderer makes, without writing anything.

    All but the secrets file's, which _check_secrets makes (main runs it when
    check is given --secrets; render runs both).
    """
    leaked = find_secret_keys(deployment) + find_secret_keys(node)
    if leaked:
        raise DeploymentError(
            "secret-bearing keys belong in secrets.env, not here: " + ", ".join(leaked)
        )
    n = resolve_node(deployment, node)
    # Every slice must exist (render() writes this node's), and no fixed
    # address may sit in one: a node would hand it to a phone.
    dhcp_slice(n)
    fixed = (("lan.authority_address", n.authority), ("node address", n.address))
    for what, a in fixed:
        for first, last in dhcp_ranges(n.network):
            if first <= a <= last:
                raise DeploymentError(
                    f"{what} {a} is inside the DHCP range {first} to {last}"
                )
    ssid = (deployment.get("wifi") or {}).get("ssid", "")
    if (
        not isinstance(ssid, str)
        or not 1 <= len(ssid.encode("utf-8")) <= SSID_MAX_BYTES
        or not ssid.isprintable()
    ):
        # hostapd.conf takes the rest of the line as the name: a line break
        # in it would add settings of the name's choosing.
        raise DeploymentError(
            f"wifi.ssid must be 1 to {SSID_MAX_BYTES} bytes of printable text"
        )
    domain = str(deployment.get("domain", ""))
    if (
        not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*", domain)
        or domain == "local"
        or domain.endswith(".local")
    ):
        # .local is mDNS's (RFC 6762); a unicast name there resolves unreliably
        # on iOS and Android.
        raise DeploymentError(f"domain {domain!r} is not a usable local DNS suffix")
    if not isinstance(deployment.get("browser_map_local_https", False), bool):
        raise DeploymentError("browser_map_local_https must be a boolean")
    label = deployment.get("marking", "")
    if not (isinstance(label, str) and label.isprintable() and len(label) <= 40):
        raise DeploymentError("marking must be one line of up to 40 characters")
    region = load_region(str(deployment.get("region", "")), root)
    resolve_ap(deployment, region)
    resolve_mesh(deployment, region, n)
    resolve_maps(deployment)
    lora = deployment.get("meshtastic") or {}
    if n.lora_device and not lora.get("channel_name"):
        raise DeploymentError("a node with a lora_device needs meshtastic.channel_name")
    channel = lora.get("channel_name")
    if channel is not None and not (
        isinstance(channel, str) and CHANNEL_NAME_PATTERN.fullmatch(channel)
    ):
        raise DeploymentError(
            f"meshtastic.channel_name {channel!r} must match "
            f"{CHANNEL_NAME_PATTERN.pattern}"
        )
    if lora.get("frequency", "public") not in ("public", "private"):
        raise DeploymentError("meshtastic.frequency must be public or private")
    return n


#: The uplink of a node in setup mode: an interface that does not exist, so it
#: is on no other node's network (ftx_setup.setup_mode).
SETUP_UPLINK = "setupnone0"


def wifi_security(psk: str) -> str:
    """Return hostapd's WPA2 lines, or none for a new node's open setup Wi-Fi.

    hostapd.conf: "Enable WPA. Setting this variable configures the AP to
    require WPA". Without it the access point is open (Program Owner,
    2026-12-18: open until the password is set on the setup page).
    """
    if not psk:
        return "# Open: no password set yet (setup mode)."
    return _fill("hostapd-wpa2.conf", {"wifi_psk": psk}).rstrip("\n")


def join_secrets(index: int, values: dict[str, str]) -> dict[str, str]:
    """B-26, TBR-SEC-01: issue replica access only to the designated standby."""
    allowed = {
        "WIFI_PSK",
        "MESHTASTIC_PSK",
        MESH_SECRET,
        NODES_SECRET,
        "HOST_CA_PEM_B64",
    }
    if index == STANDBY_INDEX:
        allowed.add("REPLICA_TOKEN")
    return {key: value for key, value in values.items() if key in allowed}


def _check_secrets(node: Node, values: dict[str, str]) -> None:
    psk = values.get("WIFI_PSK", "")
    if not psk and node.uplink_interface != SETUP_UPLINK:
        raise DeploymentError(
            "no WIFI_PSK: only a node in setup mode may have an open access point"
        )
    if psk and not (
        WIFI_PSK_MIN <= len(psk) <= WIFI_PSK_MAX and psk.isascii() and psk.isprintable()
    ):
        raise DeploymentError(
            f"WIFI_PSK must be {WIFI_PSK_MIN} to {WIFI_PSK_MAX} printable ASCII "
            "characters"
        )
    if node.mesh_links and not values.get(MESH_SECRET):
        raise DeploymentError(f"a mesh link needs {MESH_SECRET} in secrets.env")
    for key in (MESH_SECRET, NODES_SECRET):
        if not str(values.get(key, "")).isprintable():
            # Each goes into one line of a radio config or the key file.
            raise DeploymentError(f"{key} must be printable text on one line")
    if node.role == "access" and values != join_secrets(node.index, values):
        raise DeploymentError(
            "credentials exceed this node's role. Use the approved join "
            "or a role-specific secrets file"
        )


def read_secrets(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines; refuse a file other users can read."""
    mode = path.stat().st_mode & 0o077
    if mode:
        raise DeploymentError(f"{path} is readable by group or others; chmod 600 it")
    out = {}
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    psk = out.get("WIFI_PSK", "")
    if not psk and out.get("SETUP_OPEN_AP") == "1":
        return out  # a new node; _check_secrets refuses it outside setup mode
    if not WIFI_PSK_MIN <= len(psk) <= WIFI_PSK_MAX:
        raise DeploymentError(
            f"WIFI_PSK must be {WIFI_PSK_MIN} to {WIFI_PSK_MAX} characters"
        )
    return out


#: Values that are HTML already, built and escaped in values_for.
HTML_VALUES = frozenset(
    {
        "map_rows",
        "map_steps_iphone",
        "map_steps_android",
        "style",
        "brand",
        "menu",
        "trail",
    }
)


def _fill(name: str, values: dict[str, Any]) -> str:
    if name.endswith(".html"):
        values = {
            k: v if k in HTML_VALUES else html.escape(str(v)) for k, v in values.items()
        }
    try:
        text = Template((TEMPLATES / name).read_text("utf-8")).substitute(values)
    except (KeyError, ValueError) as e:
        raise DeploymentError(f"template {name}: {e}") from e
    # nginx variables ($host) are legitimate output; an unfilled ${name} is not.
    if "${" in text:
        raise DeploymentError(f"template {name} left a placeholder unfilled")
    return text


#: What waits on the host's address (BB-37): DHCP, the web server and TAK.
GATED_SERVICES = (
    "dnsmasq",
    "nginx",
    "opentakserver",
    "cot_parser",
    "eud_handler_ssl",
    "ftx-ots-bootstrap",
    "ftx-setup",
)


def address_section(n: Node) -> str:
    """Return br0's [Address] part: an access node's own; none for the host.

    The host's address comes from ftx_failover.py gate at each start, once no
    other host answers for it (BB-37, 2026-12-19); written here, networkd took
    it at once, before the mesh had found the host that took over.
    """
    if n.role == "authority":
        return (
            "# No [Address] here: ftx-host-gate.service adds the host address,\n"
            "# once no other host answers for it (ftx_failover.py gate, BB-37).\n"
        )
    return (
        "[Address]\n"
        f"Address={n.address}/{n.network.prefixlen}\n"
        '# systemd.network(5): DuplicateAddressDetection= "When "ipv4", performs\n'
        '# IPv4 Address Conflict Detection. See RFC 5227." and it "Defaults to\n'
        '# "ipv4" for IPv4 link-local addresses (169.254.0.0/16), "ipv6" for IPv6\n'
        '# addresses, and "none" otherwise." Omitted, a static address like this\n'
        "# one gets none, and two nodes would both answer for it.\n"
        "DuplicateAddressDetection=ipv4\n"
    )


def plan(
    deployment: dict[str, Any], n: Node, maps: list[dict[str, Any]], ap: dict[str, Any]
) -> dict[str, str]:
    """Map each output path (relative to the render root) to its template."""
    files = {
        "etc/systemd/network/10-ftx-br0.netdev": "br0.netdev",
        "etc/systemd/network/11-ftx-br0.network": "br0.network",
        "etc/systemd/network/12-ftx-uplink.network": "uplink.network",
        "etc/systemd/network/13-ftx-bat0.netdev": "bat0.netdev",
        "etc/systemd/network/14-ftx-bat0.network": "bat0.network",
        # bat0's first member, holding the originator address (B-13).
        "etc/systemd/network/13-ftx-anchor.netdev": "anchor.netdev",
        "etc/systemd/network/14-ftx-anchor.network": "anchor.network",
        "etc/systemd/network/20-ftx-wan.network": "wan.network",
        "etc/hostapd/ftx.conf": "hostapd.conf",
        "etc/dnsmasq.d/ftx.conf": "dnsmasq.conf",
        "etc/systemd/system/dnsmasq.service.d/ftx-restart.conf": (
            "dnsmasq-restart.conf"
        ),
        "etc/nginx/sites-available/ftx-portal": "nginx-portal.conf",
        "etc/nginx/snippets/ftx-map-service.conf": "nginx-map-service.conf",
        "etc/fml-ftx/martin.yaml": "martin.yaml",
        "etc/systemd/system/ftx-martin.service": "units/ftx-martin.service",
        # Close-up views past the deepest stored zoom (BB-87).
        "etc/systemd/system/ftx-closeup.service": "units/ftx-closeup.service",
        "etc/chrony/conf.d/ftx.conf": "chrony-authority.conf"
        if n.role == "authority"
        else "chrony-access.conf",
        "etc/systemd/system/ftx-hostapd.service": "units/ftx-hostapd.service",
        # Restarts the access point when it stops taking phones (2026-12-19).
        "etc/systemd/system/ftx-ap-health.service": "units/ftx-ap-health.service",
        "etc/systemd/system/ftx-ap-health.timer": "units/ftx-ap-health.timer",
        # Which phone is nearest each node, for the map (2026-12-21).
        "etc/systemd/system/ftx-where.service": "units/ftx-where.service",
        "etc/systemd/system/ftx-where.timer": "units/ftx-where.timer",
        "etc/systemd/system/ftx-mesh.service": "units/ftx-mesh.service",
        "etc/systemd/system/ftx-mesh.timer": "units/ftx-mesh.timer",
        "etc/systemd/system/ftx-status.service": "units/ftx-status.service",
        "etc/systemd/system/ftx-clock-save.service": "units/ftx-clock-save.service",
        "etc/systemd/system/ftx-clock-save.timer": "units/ftx-clock-save.timer",
        "etc/systemd/system/ftx-status.timer": "units/ftx-status.timer",
        # A week of temperature and power warnings (2026-12-22).
        "etc/systemd/system/ftx-heat.service": "units/ftx-heat.service",
        "etc/systemd/system/ftx-heat.timer": "units/ftx-heat.timer",
        # Internet by USB, and sharing it with phones (FML-ADR-068).
        "etc/systemd/system/ftx-wan.service": "units/ftx-wan.service",
        "etc/systemd/system/ftx-wan.timer": "units/ftx-wan.timer",
        # Internet by Wi-Fi or the network port, while setting up.
        "etc/systemd/system/ftx-lend.service": "units/ftx-lend.service",
        # Starting again after a mule is lost (ftx_reset.py).
        "etc/systemd/system/fml-reset.service": "units/fml-reset.service",
        # A hung board reboots itself (backlog B-22).
        "etc/systemd/system.conf.d/50-ftx-watchdog.conf": "system-watchdog.conf",
        # The log survives a restart (BB-64).
        "etc/systemd/journald.conf.d/50-ftx-journal.conf": "journal.conf",
        "var/lib/fml-ftx/www/index.html": "portal-index.html",
        # The common page and the join steps it leads to (B-34).
        "var/lib/fml-ftx/www/join.html": "join.html",
        "var/lib/fml-ftx/www/away.html": "away.html",
        "var/lib/fml-ftx/www/do.html": "do.html",
        "var/lib/fml-ftx/www/phone-check.js": "phone-check.js",
        "var/lib/fml-ftx/www/map-menu.js": "map-menu.js",
        "etc/systemd/system/ftx-go.service": "units/ftx-go.service",
        # One live camera, once the administrator turns it on (B-51).
        "etc/systemd/system/ftx-video.service": "units/ftx-video.service",
        # Push-to-talk voice, once the administrator turns it on (B-44).
        "etc/systemd/system/ftx-voice.service": "units/ftx-voice.service",
        # A phone has one address, whichever node it walks to (BB-83).
        "etc/systemd/system/ftx-leases.service": "units/ftx-leases.service",
        # mule.local while the TAK host is away (ftx_web_name.py, B-115).
        "etc/systemd/system/ftx-web-name.service": "units/ftx-web-name.service",
        "var/lib/fml-ftx/www/browser-check.html": "browser-check.html",
        "etc/systemd/system/ftx-maps-apply.path": "units/ftx-maps-apply.path",
        "etc/systemd/system/ftx-maps-apply.service": "units/ftx-maps-apply.service",
        # mule.local for this node's own phones (Program Owner, 2026-12-30).
        "etc/fml-ftx/avahi-daemon.conf": "avahi-daemon.conf",
        "etc/fml-ftx/avahi-hosts": "avahi-hosts",
        "etc/systemd/system/avahi-daemon.service.d/ftx.conf": "units/avahi-ftx.conf",
        # Keeps mule.local off the mesh, and the join range off the Wi-Fi (B-25).
        "etc/fml-ftx/bridge-filter.nft": "bridge-filter.nft",
        "etc/systemd/system/ftx-bridge-filter.service": (
            "units/ftx-bridge-filter.service"
        ),
    }
    if n.role == "authority":
        files |= {
            "etc/nginx/sites-available/ftx-ots": "nginx-ots.conf",
            "etc/systemd/system/nginx.service.d/ftx-bootstrap.conf": (
                "units/nginx-bootstrap.conf"
            ),
            "etc/nginx/snippets/ftx-browser-tls.conf": "nginx-browser-tls.conf",
            "etc/systemd/system/opentakserver.service": "units/opentakserver.service",
            "etc/systemd/system/cot_parser.service": "units/cot_parser.service",
            "etc/systemd/system/eud_handler_ssl.service": (
                "units/eud_handler_ssl.service"
            ),
            "etc/systemd/system/ftx-ots-bootstrap.service": (
                "units/ftx-ots-bootstrap.service"
            ),
            "etc/systemd/system/ftx-setup.service": "units/ftx-setup.service",
            # Who, where and which links work, for the Operations page (B-116).
            "etc/systemd/system/ftx-operations.service": (
                "units/ftx-operations.service"
            ),
            # Gives the administrator's starting points to connected phones.
            "etc/systemd/system/ftx-start-points.service": (
                "units/ftx-start-points.service"
            ),
            "etc/systemd/system/ftx-start-points.path": "units/ftx-start-points.path",
            # Restarts a TAK process that runs but stopped answering (B-22).
            "etc/systemd/system/ftx-heal.service": "units/ftx-heal.service",
            "etc/systemd/system/ftx-heal.timer": "units/ftx-heal.timer",
            # The host's clock from the phones' when it has no source.
            "etc/systemd/system/ftx-clock.service": "units/ftx-clock.service",
            "etc/systemd/system/ftx-clock.timer": "units/ftx-clock.timer",
            # Steps down if a newer host took over (B-26).
            "etc/systemd/system/ftx-failover.service": "units/ftx-failover.service",
            "etc/systemd/system/ftx-failover.timer": "units/ftx-failover.timer",
            # The standby's copy of this host (B-26).
            "etc/systemd/system/ftx-replica-export.service": (
                "units/ftx-replica-export.service"
            ),
            "etc/systemd/system/ftx-replica-export.timer": (
                "units/ftx-replica-export.timer"
            ),
            # A new account is copied at once, not at the next export.
            "etc/systemd/system/ftx-join-copy.path": "units/ftx-join-copy.path",
            "etc/systemd/system/ftx-join-copy.service": ("units/ftx-join-copy.service"),
            # Hands the host over when the administrator asks (B-26).
            "etc/systemd/system/ftx-handover.service": "units/ftx-handover.service",
            # Takes the host's address once no other host answers (BB-37).
            "etc/systemd/system/ftx-host-gate.service": "units/ftx-host-gate.service",
            # Says this host's takeover number to another host (BB-68).
            "etc/systemd/system/ftx-peer.service": "units/ftx-peer.service",
        }
        for service in GATED_SERVICES:
            files[f"etc/systemd/system/{service}.service.d/ftx-host-gate.conf"] = (
                "units/ftx-host-gate.conf"
            )
    else:
        # Access nodes copy the host's maps (ftx_setup.py sync).
        files |= {
            "etc/systemd/system/ftx-map-sync.service": "units/ftx-map-sync.service",
            "etc/systemd/system/ftx-map-sync.timer": "units/ftx-map-sync.timer",
            # The host's Wi-Fi password, when the administrator changes it.
            "etc/systemd/system/ftx-ap-sync.service": "units/ftx-ap-sync.service",
            "etc/systemd/system/ftx-ap-sync.timer": "units/ftx-ap-sync.timer",
        }
        if n.index == STANDBY_INDEX:
            # The node that takes over as host keeps a copy of it (B-26).
            files |= {
                "etc/systemd/system/ftx-replica-pull.service": (
                    "units/ftx-replica-pull.service"
                ),
                "etc/systemd/system/ftx-replica-pull.timer": (
                    "units/ftx-replica-pull.timer"
                ),
                # Takes over when the host is gone (B-26).
                "etc/systemd/system/ftx-failover.service": (
                    "units/ftx-failover.service"
                ),
                "etc/systemd/system/ftx-failover.timer": "units/ftx-failover.timer",
            }
    if n.lora_device:
        files["etc/systemd/system/ftx-lora-gw.service"] = "units/ftx-lora-gw.service"
    # B-26: a reboot can interrupt a role change before either role is safe.
    for service in (
        "nginx",
        "opentakserver",
        "cot_parser",
        "eud_handler_ssl",
        "ftx-ots-bootstrap",
        "ftx-setup",
        "ftx-operations",
        "ftx-heal",
        "ftx-replica-export",
        "ftx-replica-pull",
    ):
        guard = f"etc/systemd/system/{service}.service.d/ftx-role.conf"
        files[guard] = "units/ftx-role.conf"
    # The check that repairs a role change must be able to start during one.
    guard = "etc/systemd/system/ftx-failover.service.d/ftx-role.conf"
    files[guard] = "units/ftx-role-failover.conf"
    return files


def values_for(
    deployment: dict[str, Any],
    n: Node,
    maps: list[dict[str, Any]],
    ap: dict[str, Any],
    secrets: dict[str, str],
) -> dict[str, Any]:
    """Every substitution value, in one place so a reviewer can read them all."""
    first, last = dhcp_slice(n)
    domain = deployment["domain"]
    lora = deployment.get("meshtastic") or {}
    # ots is the one authority (tasking section 3). The portal, maps and status
    # resolve to the node answering the query: every node serves the same
    # portal and map files and its own status, so they survive the authority.
    # local= answers a phone's other record types for the same name as "none".
    # With address= alone dnsmasq said the name did not exist, and refused them
    # for the phones' own internet checks (dnsmasq 2.90, 2026-12-19).
    # mule.local is not here: dnsmasq reads avahi-hosts for it, for a phone that
    # asks the name server rather than by multicast DNS, and ftx_web_name.py
    # changes that one file for both.
    answers = {
        **service_names(domain, n),
        **dict.fromkeys(PROBE_HOSTS, str(n.address)),
    }
    names = "\n".join(
        f"address=/{name}/{address}\nlocal=/{name}/"
        for name, address in answers.items()
    )
    # This node first, then the authority: a phone keeps a name server when
    # one of the two is down.
    dns = str(n.address) if n.address == n.authority else f"{n.address},{n.authority}"
    # The template indents the first entry, so the template itself stays
    # valid YAML for yamllint.
    martin_sources = "\n    ".join(
        f"{m['id']}: /var/lib/fml-ftx/maps/{m['id']}.mbtiles" for m in maps
    )
    # Each map's TileJSON through nginx, by name (nginx-map-service.conf, B-8).
    # Exact names: Martin's catalog and health pages are not among them.
    tilejson = "\n".join(
        f"location = /tiles/{m['id']} {{\n"
        f"    proxy_pass http://127.0.0.1:3000/{m['id']};\n"
        "    proxy_set_header Host $host;\n"
        "    proxy_set_header X-Forwarded-Proto $scheme;\n"
        "}"
        for m in maps
    )
    map_rows = (
        "\n".join(
            f"<li><b>{html.escape(str(m['title']))}</b> "
            f"(zoom {m['min_zoom']}-{m['max_zoom']}): "
            f'<a href="/sources/{m["id"]}.xml">live map for ATAK and iTAK</a>'
            f"<br><small>{html.escape(str(m['attribution']))}</small></li>"
            for m in to_look_at(maps)
        )
        or "<li>No maps are loaded on this node yet.</li>"
    )
    # OpenTAKServer binds a certificate to the user its common name names, and
    # refuses hyphens in user names (defaultconfig.py, 1.8.4), so the gateway's
    # identity uses underscores.
    gw_user = "gw_" + n.name.replace("-", "_")
    gw_args = ""
    if n.lora_device:
        common = (
            # ftx_radio.py ensure points this at the radio before each start,
            # so a replacement radio needs no new unit (B-22).
            f"--dev {RADIO_LINK} --channel {lora['channel_name']} "
            f"--allow-primary --pli-interval {LORA_PLI_INTERVAL_S}"
            f" --pli-spacing {LORA_PLI_SPACING_S}"
            " --pins-iphone-only /etc/fml-ftx/pins-iphone-only"
            " --team-marker /etc/fml-ftx/team-marker.json"
            # When the radio last heard any other, for the status page (B-41).
            f" --radio-heard {RADIO_HEARD_FILE}"
            + (" --relay-node-positions" if lora.get("relay_node_positions") else "")
        )
        if n.role == "authority" or n.index == STANDBY_INDEX:
            # fml-lora-gw.py --refused-radios: "file of radio node ids
            # (!xxxxxxxx) whose traffic is dropped". Omission disables the
            # file check. Only the host and its standby share the list (B-18).
            common += " --refused-radios /etc/fml-ftx/refused-radios.txt"
        # The TAK host's heartbeat rides the nodes' own channel with a keyed
        # hash (B-26; Program Owner, 2026-12-18). Without NODES_KEY, as on a
        # node joined before it existed, no heartbeat is sent or accepted, so
        # nothing takes over by itself until the node joins again.
        if secrets.get(NODES_SECRET):
            common += (
                f" --nodes-channel {NODES_CHANNEL}"
                " --heartbeat-key-file %d/nodes-key"
                " --heartbeat-seq /var/lib/fml-ftx/gw/heartbeat-seq"
                " --heartbeat-seen /var/lib/fml-ftx/gw/heartbeat-seen.json"
            )
        if n.role == "authority":
            # Relays between OpenTAKServer and LoRa all the time.
            # Radios refused from the setup wizard, and the TAK users it heard
            # on LoRa for the wizard's list (backlog B-18; ftx_setup.py).
            gw_args = (
                f"--host ots.{domain} {common} --cert /etc/fml-ftx/gw/gw.pem "
                "--key /etc/fml-ftx/gw/gw.key --ca /etc/fml-ftx/gw/ca.pem "
                "--no-hostname-check "
                "--heard /var/lib/fml-ftx/gw/heard.json "
                # The phones' clock offsets, which ftx_clock.py may set the
                # host's clock from (Program Owner, 2026-12-18).
                "--clock-samples /run/fml-ftx-gw/clock-samples.json "
                # Shows each node where its nearest phone is (2026-12-21).
                "--phones-near /run/fml-ftx/phones.json "
                "--node-places /var/lib/fml-ftx/gw/places.json "
                # Says on LoRa that this node is the TAK host, so the standby
                # can tell it from a broken HaLow link (B-26).
                # Each heartbeat names the blocklist, so the standby can tell
                # whether its copy has the latest blocks (2026-12-18).
                "--blocked-map /etc/fml-ftx/blocked-users.map "
                f"--heartbeat-send --epoch-file {EPOCH_FILE} "
                f"--handover-file {HANDOVER_FILE} --heartbeat-file {HEARTBEAT_FILE} "
                # Silent once the start-up gate has failed (B-37).
                f"--gate-failed-file {GATE_FAILED_FILE} "
                f"--address-lost-file {ADDRESS_LOST_FILE}"
            )
        else:
            # The LoRa fallback between nodes (INITIAL-CAPABILITY.md section 5):
            # no TAK server here, so ATAK's own multicast on this node's access
            # network, relayed only while the authority cannot be reached.
            gw_args = (
                f"--tak multicast --multicast-if {n.address} "
                f"--standby-while-reachable ots.{domain}:{TAK_TLS_PORT} {common} "
                f"--heartbeat-file {HEARTBEAT_FILE}"
            )
    return {
        "node_name": n.name,
        "role": n.role,
        "closer_zooms": CLOSER_ZOOMS,
        "closest_zoom": CLOSEST_ZOOM,
        "br0_mac": node_mac(deployment, n.index, 1, n.identity),
        "bat0_mac": node_mac(deployment, n.index, 2, n.identity),
        "anchor_mac": node_mac(deployment, n.index, 3, n.identity),
        "address": str(n.address),
        "address_section": address_section(n),
        # Nodes take the first 256 addresses; phones get theirs from above.
        "node_addresses": f"{n.network.network_address}/24",
        "prefixlen": n.network.prefixlen,
        "netmask": str(n.network.netmask),
        "authority": str(n.authority),
        "ap_interface": n.ap_interface,
        "uplink_interface": n.uplink_interface,
        "admin_address": admin_address(n),
        "mdns_name": MDNS_NAME,
        "join_network": join_range(n.network),
        "ssid": deployment["wifi"]["ssid"],
        "wifi_security": wifi_security(secrets.get("WIFI_PSK", "")),
        "country": ap["country"],
        "channel": ap["channel"],
        "hw_mode": ap["hw_mode"],
        "ieee80211ac": ap["ieee80211ac"],
        "dhcp_first": str(first),
        "dhcp_last": str(last),
        "dhcp_lease": DHCP_LEASE,
        # After the node's own: dnsmasq hands out from the first with room.
        "dhcp_other_ranges": "\n".join(
            f"dhcp-range={a},{b},{n.network.netmask},{DHCP_LEASE}"
            for a, b in dhcp_ranges(n.network)
            if a != first
        ),
        "domain": domain,
        "dns_names": names,
        "probe_hosts": " ".join(PROBE_HOSTS),
        "dns_servers": dns,
        "martin_sources": martin_sources or "{}",
        "tilejson_locations": tilejson or "# No maps yet: no TileJSON.",
        "map_rows": map_rows,
        "map_steps_iphone": map_steps(to_look_at(maps), "iphone"),
        "map_steps_android": map_steps(to_look_at(maps), "android"),
        "deployment_name": deployment.get("name", "exercise"),
        "style": ftx_look.STYLE,
        "brand": ftx_look.BRAND,
        "menu": ftx_look.menu(),
        "web": ftx_look.WEB,
        "menu_places": json.dumps(ftx_look.MENU),
        "marking": ftx_look.band(deployment.get("marking", "")),
        "trail": ftx_look.trail("done", "now", ""),
        "gw_args": gw_args,
        # systemd.exec(5), LoadCredential=: "The data is only accessible to the
        # user associated with the unit, via the User=/DynamicUser= settings
        # (as well as the superuser)", at $CREDENTIALS_DIRECTORY, which the
        # gateway's arguments name as %d (systemd.unit(5): "Credentials
        # directory"). The file itself stays root-only, mode 0600.
        "gw_credentials": (
            f"LoadCredential=nodes-key:{NODES_KEY_FILE}"
            if n.lora_device and secrets.get(NODES_SECRET)
            else "# No nodes' key: no heartbeat (B-26)."
        ),
        "recover_gateway": (
            "ExecStartPre=+/usr/bin/python3 /opt/fml-ftx/repo/"
            "os/ftx-2027-iec/ftx_replica.py recover"
            if n.role == "access" and n.index == STANDBY_INDEX
            else (
                "ExecStartPre=+/usr/bin/python3 /opt/fml-ftx/repo/"
                "os/ftx-2027-iec/ftx_replica.py check-role"
            )
            if n.role == "authority"
            else ""
        ),
        "lora_device": n.lora_device or "",
        "gw_user": gw_user,
        "bootstrap_args": f"--create-user {gw_user}" if n.lora_device else "",
        "prefix": str(n.network),
    }


def map_steps(maps: list[dict[str, Any]], phone: str) -> str:
    """Return the join page's last step for one kind of phone: add the map.

    The same file suits everyone and holds no account (Program Owner, 2026-12-20:
    "Let's go with step 3"). Nothing is shown while the node has no map.
    """
    if not maps:
        return ""
    # Satellite is the main map, so it comes first.
    listed = sorted(maps, key=lambda m: "imagery" not in str(m["id"]))
    buttons = "<br>\n".join(
        f'<a class="button" href="/sources/{m["id"]}.xml">'
        f"Get {html.escape(str(m['title']))}</a>"
        for m in listed
    )
    several = len(listed) > 1
    again = " Do this once for each map." if several else ""
    how = {
        "iphone": "Open iTAK. Go to Settings, Map Source, the plus sign, then <b>Add "
        "Map Source</b>, and pick the file from Downloads.",
        "android": "The file you joined with already holds the maps. For one added "
        "later: in Chrome, tap the three dots, then <b>Downloads</b>. Beside the file, "
        "tap the three dots, <b>Share</b>, then <b>ATAK</b>.",
    }[phone]
    return (
        f"<details><summary>Add the map{'s' if several else ''}</summary>\n"
        "<p>This shows the exercise area without internet. You can do it later.</p>\n"
        f"<ol>\n<li>{buttons}</li>\n<li>{how}{again}</li>\n"
        "<li>Select the one to look at in the list of maps.</li>\n</ol></details>"
    )


#: How long a phone keeps its address. A phone that walks to another node renews
#: there, so the node that gave the address hears no more of it: once its lease
#: ends, that node gives the address to someone else, and a sleeping phone does not
#: answer the check for that. Longer than the exercise, with room for a clock that
#: started weeks behind and is then corrected, which ends leases early.
DHCP_LEASE = "45d"


#: How many zooms past its deepest stored one a map is still drawn, enlarged
#: (ftx_closeup.py, BB-87): at 5, 8 stored pixels fill a 256 pixel tile.
CLOSER_ZOOMS = 5
#: No map is drawn closer than this: about 6 cm a pixel at 40 degrees north.
CLOSEST_ZOOM = 21


def map_source_xml(m: dict[str, Any], domain: str) -> str:
    """Return an ATAK/iTAK custom map source for one map on the local node.

    Same shape as docs/evidence/TBR-MAP-01/2026-09-04-mule-local-tiles.xml, the
    file a real iTAK EUD rendered from on 2026-09-04. The host is a name, so the
    phone reaches whichever node answers maps.<domain> (FML-ADR-031).

    The deepest zoom it names is past the stored one: a TAK app draws nothing
    past it, and the node enlarges its last picture (ftx_closeup.py, BB-87).
    """
    closest = max(int(m["max_zoom"]), min(m["max_zoom"] + CLOSER_ZOOMS, CLOSEST_ZOOM))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<customMapSource>\n"
        f"  <name>{xml_escape(str(m['title']))}</name>\n"
        f"  <minZoom>{m['min_zoom']}</minZoom>\n"
        f"  <maxZoom>{closest}</maxZoom>\n"
        f"  <tileType>{m['format']}</tileType>\n"
        "  <tileUpdate>None</tileUpdate>\n"
        f"  <url>http://maps.{domain}/tiles/{m['id']}/{{$z}}/{{$x}}/{{$y}}</url>\n"
        "  <backgroundColor>#000000</backgroundColor>\n"
        "</customMapSource>\n"
    )


def render(
    deployment: dict[str, Any],
    node: dict[str, Any],
    secrets: dict[str, str],
    out: Path,
    root: Path = REPO,
) -> list[Path]:
    """Write every file for one node under out/, and return what was written."""
    n = check(deployment, node, root)
    _check_secrets(n, secrets)
    region = load_region(deployment["region"], root)
    ap = node_ap(
        resolve_ap(deployment, region),
        n.index,
        (region.get("wifi") or {}).get("mesh_channel"),
    )
    maps = resolve_maps(deployment)
    vals = values_for(deployment, n, maps, ap, secrets)
    written = []
    for rel, tpl in plan(deployment, n, maps, ap).items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_fill(tpl, vals), "utf-8")
        if rel == "etc/hostapd/ftx.conf":
            p.chmod(0o600)  # carries the passphrase
        written.append(p)
    own = {x["bearer"]: x["address"] for x in n.mesh_links if "address" in x}
    for bearer, name in MESH_NAMES.items():
        # systemd.link(5), PermanentMACAddress=: "While MACAddress= matches the
        # device's current MAC address, this matches the device's permanent MAC
        # address". It holds with two adapters on one driver.
        match = (
            f"PermanentMACAddress={own[bearer]}"
            if bearer in own
            else f"Driver={MESH_LINK_DRIVERS[bearer]}"
        )
        p = out / f"etc/systemd/network/10-ftx-{name}.link"
        p.parent.mkdir(parents=True, exist_ok=True)
        lv = {"node_name": n.name, "name": name, "match": match}
        p.write_text(_fill("mesh-radio.link", lv), "utf-8")
        written.append(p)
    links = resolve_mesh(deployment, region, n)
    for link in links:
        lv = {
            "node_name": n.name,
            "mesh_id": mesh_id(deployment),
            "sae": secrets.get(MESH_SECRET, ""),
            "mtu": MESH_MTU[link["bearer"]],
            **link,
        }
        iface = link["interface"]
        files = {
            f"etc/systemd/network/15-ftx-mesh-{iface}.network": "mesh-member.network",
            f"etc/wpa_supplicant/wpa_supplicant-{iface}.conf": (
                "mesh-halow.conf" if link["bearer"] == "halow" else "mesh-wifi.conf"
            ),
            f"etc/systemd/system/wpa_supplicant@{iface}.service.d/ftx-restart.conf": (
                "wpa-restart.conf"
            ),
            f"etc/systemd/system/wpa_supplicant@{iface}.service.d/ftx-device.conf": (
                "wpa-device.conf"
            ),
        }
        if link["bearer"] == "halow":
            files[
                f"etc/systemd/system/wpa_supplicant@{iface}.service.d/ftx-s1g.conf"
            ] = "wpa-s1g.conf"
        for rel, tpl in files.items():
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(_fill(tpl, lv), "utf-8")
            if rel.startswith("etc/wpa_supplicant/"):
                p.chmod(0o600)  # carries the mesh passphrase
            written.append(p)
    if n.lora_device and secrets.get(NODES_SECRET):
        # The gateway's heartbeat key source (B-26), root-only; the unit
        # passes it with LoadCredential=.
        p = out / NODES_KEY_FILE.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets[NODES_SECRET] + "\n", "utf-8")
        p.chmod(0o600)
        written.append(p)
    for m in to_look_at(maps):
        p = out / "var/lib/fml-ftx/www/sources" / f"{m['id']}.xml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(map_source_xml(m, deployment["domain"]), "utf-8")
        written.append(p)
    # Browser map ingress is a runtime deployment setting, not compiled into
    # the frontend. The optional local HTTPS service requires independently
    # provisioned node TLS and CORS; do not turn it on by default.
    local_https = deployment.get("browser_map_local_https", False)  # check()ed
    config = out / "var/lib/fml-ftx/www/ftx-map-config.json"
    config.write_text(
        json.dumps(
            {
                "origin": f"https://maps.{deployment['domain']}" if local_https else "",
                "local_origin": f"https://maps.{deployment['domain']}",
            }
        )
        + "\n",
        "utf-8",
    )
    written.append(config)
    manifest = out / "etc/fml-ftx/node.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps(
            {
                "node": n.name,
                "role": n.role,
                "address": str(n.address),
                # For the status page's node link checks (backlog B-22).
                "authority": str(n.authority),
                "network": str(n.network),
                "domain": deployment["domain"],
                "maps": [m["id"] for m in to_look_at(maps)],
                "lora": bool(n.lora_device),
                # The interfaces install.sh starts wpa_supplicant@ on (B-13).
                "mesh_links": [x["interface"] for x in links],
                # ftx_mesh.py adds the cable to bat0 after the anchor.
                "uplink_interface": n.uplink_interface,
                # ftx_ap_health.py asks this access point's hostapd.
                "ap_interface": n.ap_interface,
                "mesh_drivers": {
                    x["interface"]: x.get("driver", MESH_DRIVERS[x["bearer"]])
                    for x in links
                },
            },
            indent=2,
        )
        + "\n",
        "utf-8",
    )
    written.append(manifest)
    return written


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["check", "render"])
    p.add_argument("--deployment", required=True, type=Path)
    p.add_argument("--node", required=True, type=Path)
    p.add_argument("--secrets", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--maps-dir", type=Path, help="check the MBTiles stores here")
    a = p.parse_args(argv)
    try:
        dep, node = _load_yaml(a.deployment), _load_yaml(a.node)
        if a.maps_dir:
            check_map_stores(resolve_maps(dep), a.maps_dir)
        if a.command == "check":
            n = check(dep, node)
            if a.secrets is not None:
                _check_secrets(n, read_secrets(a.secrets))
            print(f"ok: {n.name} ({n.role}) at {n.address}")
            return 0
        if a.secrets is None or a.out is None:
            p.error("render needs --secrets and --out")
        for f in render(dep, node, read_secrets(a.secrets), a.out):
            print(f)
    except DeploymentError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
