"""Internet by USB: what is plugged in, and sharing it with this node's phones.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). A phone's USB tethering or a
USB Ethernet adapter gives a node internet (templates/wan.network). The node uses
it for itself. Phones get it only while the administrator's switch is on.

FML-ADR-068 says phones shall be forwarded to the uplink. This differs from it for
the exercise, by the Program Owner's plan of 2026-12-28: off unless switched on,
one speed limit for everyone, and no private addresses, so that nobody on the
exercise reaches the network of whoever lent the connection.

Run as root by ftx-wan.timer on every node. The rules go in before the kernel
forwards anything, and the kernel stops before they come out.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftx_lend  # noqa: E402
from ftx_durable import publish_record  # noqa: E402

CONF = Path("/etc/fml-ftx")
#: While this exists, phones on this node's Wi-Fi share its internet.
SHARE = "internet-for-phones"
#: What the administrator's page shows. A state older than STALE_S is not shown.
STATE = Path("/run/fml-ftx/internet.json")
STALE_S = 60.0
#: The name servers phones' questions go to; empty while nothing is shared
#: (templates/dnsmasq.conf, resolv-file).
RESOLV = Path("/run/fml-ftx/internet-resolv.conf")
LEASES = Path("/run/systemd/netif/leases")
FORWARD = Path("/proc/sys/net/ipv4/ip_forward")
SYS_NET = Path("/sys/class/net")
#: The drivers in templates/wan.network, and what to call each.
DRIVERS = {
    "rndis_host": "a phone",
    "cdc_ether": "a phone or adapter",
    "cdc_ncm": "a phone or adapter",
    "ipheth": "an iPhone",
    "r8152": "a USB Ethernet adapter",
    "ax88179_178a": "a USB Ethernet adapter",
    "asix": "a USB Ethernet adapter",
}
#: A mesh link lent for internet (ftx_lend.py).
LENT_BY = "Wi-Fi or the network cable"
BRIDGE, MESH = "br0", "bat0"
TABLE = "ftx_wan"
#: 2 Mbit/s for all phones together, both ways (sprint plan, 2026-12-28).
SHARE_BYTES_S = 250_000
#: What may pass at once above it, so that a short page is not cut to pieces.
BURST_BYTES = 125_000
#: Not public (IANA IPv4 Special-Purpose Address Registry), and multicast.
PRIVATE = (
    *("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8"),
    *("169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.168.0.0/16"),
    *("198.18.0.0/15", "224.0.0.0/3"),
)
#: A plugged-in USB device's vendor and serial number, one file each (Linux,
#: drivers/usb/core/sysfs.c: usb_descriptor_attr_le16(idVendor, "%04x\n") and
#: usb_string_attr(serial)). Nothing there means nothing plugged in.
USB_DEVICES = Path("/sys/bus/usb/devices")
#: Apple's USB vendor ID (the USB ID Repository, usb.ids: "05ac  Apple, Inc.").
APPLE = "05ac"
#: An iPhone gives a computer internet only through usbmuxd, Debian's package of the
#: same name, which pairs with it once Trust This Computer is tapped (BB-135).
USBMUXD = Path("/usr/sbin/usbmuxd")
#: Where usbmuxd keeps each pairing, as <UDID>.plist (usbmuxd, src/conf.c:
#: base_config_dir = strdup("/var/lib"), CONFIG_DIR "lockdown", CONFIG_EXT ".plist").
LOCKDOWN = Path("/var/lib/lockdown")
#: What an iPhone plugged in still needs, in the order a person fixes it.
HELPER, TRUST, HOTSPOT = "helper", "trust", "hotspot"
COMMAND_TIMEOUT_S = 10.0
FETCH_TIMEOUT_S = 5.0
INTERFACE = re.compile(r"[A-Za-z0-9_.-]{1,15}")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
Run = Callable[..., str | None]


def command(args: list[str], text: str | None = None) -> str | None:
    """Run a program; return what it printed, or None when it failed."""
    try:
        done = subprocess.run(  # noqa: S603
            args,
            input=text,
            capture_output=True,
            text=True,
            check=False,
            timeout=COMMAND_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def rows(text: str | None) -> list[dict[str, Any]]:
    """Return the objects in ip's or bridge's JSON; none if unreadable."""
    try:
        found = json.loads(text or "[]")
    except ValueError:
        return []
    return [x for x in found if isinstance(x, dict)] if isinstance(found, list) else []


def driver(name: str, sys_net: Path = SYS_NET) -> str:
    """Return the driver bound to an interface, or nothing."""
    link = sys_net / name / "device" / "driver"
    return link.resolve().name if link.exists() else ""


def udid(serial: str) -> str:
    """Return an iPhone's UDID from its USB serial number, as usbmuxd names its pairing.

    usbmuxd, src/usb.c: "new style UDID: add hyphen between first 8 and following
    16 digits" when the serial has 24 characters.
    """
    return f"{serial[:8]}-{serial[8:]}" if len(serial) == 24 else serial


def iphones(usb: Path = USB_DEVICES) -> list[str]:
    """Return the USB serial number of each iPhone plugged in."""
    found = []
    try:
        devices = sorted(usb.iterdir())
    except OSError:
        return []
    for device in devices:
        try:
            if (device / "idVendor").read_text().strip() != APPLE:
                continue
            serial = (device / "serial").read_text().strip()
        except OSError:
            continue  # a hub, or unplugged meanwhile
        if serial.replace("-", "").isalnum():
            found.append(serial)
    return found


def iphone_needs(
    run: Run = command,
    find: Callable[[str], str] = driver,
    usb: Path = USB_DEVICES,
    helper: Path = USBMUXD,
    lockdown: Path = LOCKDOWN,
) -> str | None:
    """Return what an iPhone plugged in still needs, or None if none or nothing.

    helper: this node lacks usbmuxd. trust: no pairing yet, so Trust This Computer
    was not tapped. hotspot: paired, but its link has no address, so Personal
    Hotspot is off. The iPhone session of 2026-12-30: one node had no usbmuxd and
    the page said nothing (BB-135).
    """
    plugged = iphones(usb)
    if not plugged:
        return None
    if not helper.exists():
        return HELPER
    if not any((lockdown / f"{udid(s)}.plist").exists() for s in plugged):
        return TRUST
    for link in rows(run(["ip", "-j", "-4", "addr", "show"])):
        name = str(link.get("ifname", ""))
        if find(name) == "ipheth" and link.get("addr_info"):
            return None
    return HOTSPOT


def uplink(run: Run = command, find: Callable[[str], str] = driver) -> str | None:
    """Return the USB or lent interface the default route leaves by, or None."""
    lent = ftx_lend.lent()
    for route in rows(run(["ip", "-j", "-4", "route", "show", "default"])):
        name = str(route.get("dev", ""))
        if INTERFACE.fullmatch(name) and (name == lent or find(name) in DRIVERS):
            return name
    return None


def clash(name: str, network: ipaddress.IPv4Network, run: Run = command) -> bool:
    """Whether the lent network uses this exercise's own addresses."""
    for link in rows(run(["ip", "-j", "-4", "addr", "show", "dev", name])):
        for a in link.get("addr_info", []):
            lent = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network
            if lent.overlaps(network):
                return True
    return False


def phones(run: Run = command) -> list[str]:
    """Return the addresses of devices on this node's own ports, not the mesh."""
    seen = rows(run(["bridge", "-j", "fdb", "show", "br", BRIDGE]))
    macs = {
        str(x.get("mac", "")).lower()
        for x in seen
        if x.get("ifname") not in (MESH, BRIDGE) and x.get("state") != "permanent"
    }
    return sorted(m for m in macs if MAC.fullmatch(m))


def name_servers(
    name: str, sys_net: Path = SYS_NET, leases: Path = LEASES
) -> list[str]:
    """Return the lender's name servers, from networkd's lease."""
    try:
        text = (leases / (sys_net / name / "ifindex").read_text().strip()).read_text()
    except OSError:
        return []
    line = next((x for x in text.splitlines() if x.startswith("DNS=")), "DNS=")
    out = []
    for word in line[4:].split():
        try:
            out.append(str(ipaddress.IPv4Address(word)))
        except ValueError:
            continue
    return out


def guard(name: str) -> str:
    """Return the rules that let nothing in from the lent network but answers.

    SSH stays, with the node's own login (Program Owner, 2026-12-19: "SSH with the
    device credentials is acceptable over any means").
    """
    return (
        "  chain input {\n"
        "    type filter hook input priority filter; policy accept;\n"
        f'    iifname != "{name}" accept\n'
        "    ct state established,related accept\n"
        "    udp sport 67 udp dport 68 accept\n"
        "    tcp dport 22 accept\n"
        "    drop\n  }\n"
    )


def sharing(name: str, network: ipaddress.IPv4Network, macs: list[str]) -> str:
    """Return the rules that let this node's own phones out, and only answers in.

    The kernel forwards for every interface once it forwards at all, so the chain
    drops what no line accepts, other nodes' phones among them. The bridge's own
    traffic is accepted first: with br_netfilter loaded it passes here too.
    """
    ours = f"    elements = {{ {', '.join(macs)} }}\n" if macs else ""
    out = f'iifname "{BRIDGE}" oifname "{name}"'
    back = f'iifname "{name}" oifname "{BRIDGE}"'
    return (
        "  set phones {\n    type ether_addr\n" + ours + "  }\n"
        "  set private {\n    type ipv4_addr; flags interval\n"
        f"    elements = {{ {', '.join(PRIVATE)} }}\n  }}\n"
        f"  limit speed {{\n    rate over {SHARE_BYTES_S} bytes/second "
        f"burst {BURST_BYTES} bytes\n  }}\n"
        "  chain forward {\n"
        "    type filter hook forward priority filter; policy drop;\n"
        f'    iifname "{BRIDGE}" oifname "{BRIDGE}" accept\n'
        "    ct state invalid drop\n"
        f"    {out} ip daddr @private reject with icmp admin-prohibited\n"
        f"    {out} ether saddr != @phones drop\n"
        '    limit name "speed" drop\n'
        f"    {out} ip saddr {network} accept\n"
        f"    {back} ct state established,related accept\n  }}\n"
        "  chain postrouting {\n"
        "    type nat hook postrouting priority srcnat;\n"
        f'    oifname "{name}" ip saddr {network} masquerade\n  }}\n'
    )


def table(name: str, share: tuple[ipaddress.IPv4Network, list[str]] | None) -> str:
    """Return the whole table, replacing the last one in one step."""
    body = guard(name) + (sharing(name, *share) if share else "")
    head = f"table ip {TABLE} {{}}\ndelete table ip {TABLE}\n"
    return f"{head}table ip {TABLE} {{\n{body}}}\n"


def write(path: Path, text: str) -> None:
    """Replace a file everyone may read, if it changed."""
    if path.is_file() and path.read_text() == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    new.write_text(text)
    new.chmod(0o644)
    os.replace(new, path)


def set_share(conf: Path, on: bool) -> None:
    """As root: turn sharing on or off; the timer acts on it."""
    if on:
        publish_record(conf / SHARE, "Written by ftx_wan.py.\n", public=True)
    else:
        (conf / SHARE).unlink(missing_ok=True)


def node_token(nodes_key: str) -> str:
    """Return what a node shows the host to read the switch (as ftx_ap's does)."""
    key = base64.b64decode(nodes_key)
    if len(key) < 16:
        raise ValueError("no NODES_KEY: rejoin from the host")
    return hmac.new(key, b"ftx-internet", hashlib.sha256).hexdigest()


def serve(conf: Path, token: str) -> bool | None:
    """On the host: the switch for a node with the right token, or None."""
    from ftx_ap import read_env

    key = read_env(conf / "join-secrets.env").get("NODES_KEY")
    if not key or not hmac.compare_digest(token.encode(), node_token(key).encode()):
        return None
    return (conf / SHARE).exists()


def ask_host(conf: Path) -> bool:
    """On another node: ask the host whether to share."""
    import yaml
    from ftx_ap import read_env
    from ftx_replica import host_context
    from ftx_setup import host_opener

    domain = yaml.safe_load((conf / "deployment.yml").read_text())["domain"]
    req = urllib.request.Request(f"https://ots.{domain}/setup/node/internet")
    token = node_token(read_env(conf / "secrets.env").get("NODES_KEY", ""))
    req.add_unredirected_header("Authorization", f"Bearer {token}")
    with host_opener(host_context(conf)).open(req, timeout=FETCH_TIMEOUT_S) as r:
        return json.loads(r.read())["share"] is True


def follow(conf: Path, role: str, ask: Callable[[Path], bool] = ask_host) -> None:
    """Take the host's switch; without an answer the last one stays."""
    if role == "authority":
        return
    try:
        on = ask(conf)
    except (OSError, ValueError, KeyError) as e:
        print(f"internet switch not checked with the host: {e}", file=sys.stderr)
        return
    if on != (conf / SHARE).exists():
        set_share(conf, on)


class Wan:
    """One look at the USB internet, and what follows from it."""

    def __init__(
        self,
        conf: Path = CONF,
        run: Run = command,
        find: Callable[[str], str] = driver,
        servers: Callable[[str], list[str]] = name_servers,
        paths: tuple[Path, Path, Path] = (FORWARD, RESOLV, STATE),
        ask: Callable[[Path], bool] = ask_host,
        iphone: Callable[..., str | None] = iphone_needs,
    ) -> None:
        """Set up; step() does the work."""
        self.conf, self.run, self.find = conf, run, find
        self.servers, self.ask, self.iphone = servers, ask, iphone
        self.forward, self.resolv, self.state = paths

    def stop(self) -> None:
        """Forward nothing: the kernel first, then the names."""
        if self.forward.read_text().strip() != "0":
            self.forward.write_text("0")
        write(self.resolv, "")

    def step(self) -> dict[str, Any]:
        """Make the rules fit what is plugged in and switched on; say how it is."""
        node = json.loads((self.conf / "node.json").read_text())
        name = uplink(self.run, self.find)
        said: dict[str, Any] = {"plugged": bool(name), "sharing": False, "why": ""}
        said["iphone"] = self.iphone(self.run, self.find)
        if name is None:
            self.stop()
            self.run(["nft", "delete", "table", "ip", TABLE])
            return said
        said["by"] = DRIVERS.get(self.find(name), LENT_BY)
        follow(self.conf, node["role"], self.ask)
        network = ipaddress.IPv4Network(node["network"])
        servers = self.servers(name)
        wanted = (self.conf / SHARE).exists()
        if wanted and clash(name, network, self.run):
            said["why"] = "it uses the same addresses as this exercise"
        elif wanted and not servers:
            said["why"] = "it gave no name server"
        share = (network, phones(self.run)) if wanted and not said["why"] else None
        if share is None:
            self.stop()
        if self.run(["nft", "-f", "-"], table(name, share)) is None:
            self.stop()
            said["why"] = "the firewall rules were refused, so nothing is shared"
        elif share:
            write(self.resolv, "".join(f"nameserver {s}\n" for s in servers))
            if self.forward.read_text().strip() != "1":
                self.forward.write_text("1")
            said["sharing"] = True
        return said


#: What the card says an iPhone still needs, naming the node: two look the same.
IPHONE_SAYS = {
    HELPER: "An iPhone is plugged into {node}, which lacks the helper for iPhones "
    "(usbmuxd). Run the update on {node}, or use an Android phone or a USB Ethernet "
    "adapter.",
    TRUST: "An iPhone is plugged into {node}. On the iPhone, tap <b>Trust This "
    "Computer</b> and type its passcode. If it did not ask, unplug it and plug it in "
    "again.",
    HOTSPOT: "An iPhone is plugged into {node} and trusts it, but gives no internet. "
    "On the iPhone, turn on <b>Personal Hotspot</b>: Settings, Personal Hotspot, "
    "<b>Allow Others to Join</b>.",
}


def card_html(conf: Path | None, csrf: str, state: Path = STATE) -> str:
    """Return the administrator's internet card, or nothing without a node."""
    if conf is None:
        return ""
    try:
        said = json.loads(state.read_text())
        if time.time() - state.stat().st_mtime > STALE_S:
            said = {}
    except (OSError, ValueError):
        said = {}
    on = (conf / SHARE).exists()
    try:
        node = str(json.loads((conf / "node.json").read_text())["node"])
    except (OSError, ValueError, KeyError, TypeError):
        node = "This MULE"
    told = IPHONE_SAYS.get(str(said.get("iphone")), "")
    iphone = f"<p class=bad>{told.format(node=html.escape(node))}</p>" if told else ""
    if not said.get("plugged"):
        now = "This MULE has no internet connection."
    elif said.get("sharing"):
        now = f"Connected through {said.get('by', 'USB')}, and shared with phones."
    else:
        now = f"Connected through {said.get('by', 'USB')}, for this MULE only."
    why = str(said.get("why") or "")
    bad = f"<p class=bad>Not shared: {html.escape(why)}.</p>" if why else ""
    verb = "Stop sharing with phones" if on else "Share with phones"
    return (
        f"<h2>Internet</h2><p class=sub>On {html.escape(node)}</p>"
        f"<p>{html.escape(now)}</p>{iphone}{bad}"
        f"{ftx_lend.card_html(conf, csrf)}"
        "<details><summary>Connect by USB</summary><ol>"
        "<li>Plug a phone into the MULE with a data cable, or plug in a USB Ethernet "
        "adapter.</li>"
        "<li>On an Android phone, turn on <b>USB tethering</b>. On an iPhone, tap "
        "<b>Trust This Computer</b>, then turn on <b>Personal Hotspot</b>.</li>"
        "<li>Wait 20 seconds, then open this page again.</li></ol></details>"
        f"<details><summary>Phones: {'shared' if on else 'not shared'}</summary>"
        "<p class=hint>Each MULE that has internet shares it with the phones on its "
        "own Wi-Fi. It is slow, about 2 Mbit/s for everyone together, and it uses "
        "the data plan of whoever lent it. Phones cannot reach the lender's own "
        "network.</p><form method=post action=internet>"
        f"<input type=hidden name=csrf value={csrf}>"
        f"<input type=hidden name=share value={'0' if on else '1'}>"
        f"<button>{verb}</button></form></details>"
    )


if __name__ == "__main__":
    SAID = Wan().step()
    write(STATE, json.dumps(SAID))
    os.utime(STATE)
    if SAID["why"]:
        print(f"internet not shared: {SAID['why']}", file=sys.stderr)
