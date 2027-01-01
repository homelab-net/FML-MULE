"""Tests for os/ftx-2027-iec/ftx_wan.py: USB internet, and sharing it."""

from __future__ import annotations

import base64
import ipaddress
import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_wan as wan  # noqa: E402

NET = ipaddress.IPv4Network("10.77.0.0/16")
PHONE, FAR = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02"


class Node:
    """A node whose kernel, firewall and USB port are played."""

    def __init__(self, tmp: Path, role: str = "authority") -> None:
        """Start with an Android phone plugged in and sharing off."""
        self.conf = tmp / "conf"
        self.conf.mkdir()
        (self.conf / "node.json").write_text(
            json.dumps({"role": role, "network": str(NET)})
        )
        self.forward, self.resolv = tmp / "forward", tmp / "resolv"
        self.forward.write_text("0\n")
        self.usb, self.lent, self.refuse = "usb0", "192.168.42.10", False
        self.servers = ["192.168.42.129"]
        self.rules: str | None = None
        self.at_load = ""
        self.ask: Callable[[Path], bool] = lambda _conf: False
        self.iphone: str | None = None

    def run(self, args: list[str], text: str | None = None) -> str | None:
        """Answer as ip, bridge and nft do."""
        if args[0] == "nft":
            if self.refuse:
                return None
            self.rules = text if args[1] == "-f" else None
            self.at_load = self.forward.read_text().strip()
            return ""
        if "route" in args:
            return json.dumps([{"dev": self.usb}] if self.usb else [])
        if "addr" in args:
            one = {"local": self.lent, "prefixlen": 24}
            return json.dumps([{"addr_info": [one]}])
        return json.dumps(
            [
                {"mac": PHONE, "ifname": "wlan0"},
                {"mac": FAR, "ifname": "bat0"},
                {"mac": "aa:bb:cc:00:00:03", "ifname": "wlan0", "state": "permanent"},
            ]
        )

    def step(self) -> dict[str, object]:
        """Run the timer's work once."""
        paths = (self.forward, self.resolv, self.conf / "state")
        drivers = {"usb0": "rndis_host", "eth0": "bcmgenet"}
        return wan.Wan(
            self.conf,
            self.run,
            lambda name: drivers.get(name, ""),
            lambda _name: self.servers,
            paths,
            lambda conf: self.ask(conf),
            lambda *_: self.iphone,
        ).step()


def test_plugged_in_and_not_switched_on_shares_nothing(tmp_path: Path) -> None:
    n = Node(tmp_path)
    said = n.step()
    assert said["plugged"] and not said["sharing"]
    assert n.forward.read_text().strip() == "0" and n.resolv.read_text() == ""
    assert n.rules and "forward" not in n.rules and "masquerade" not in n.rules
    assert "drop" in n.rules  # and nothing comes in from the lent network


def test_switched_on_the_rules_are_there_before_the_kernel_forwards(
    tmp_path: Path,
) -> None:
    n = Node(tmp_path)
    wan.set_share(n.conf, True)
    assert n.step()["sharing"] is True
    assert n.at_load == "0" and n.forward.read_text() == "1"
    assert n.resolv.read_text() == "nameserver 192.168.42.129\n"


def test_only_this_node_s_phones_and_never_a_private_address() -> None:
    text = wan.sharing("usb0", NET, [PHONE])
    lines = [x.strip() for x in text.splitlines()]
    assert "policy drop;" in text
    private = next(i for i, x in enumerate(lines) if "@private reject" in x)
    stranger = next(i for i, x in enumerate(lines) if "!= @phones drop" in x)
    allowed = next(i for i, x in enumerate(lines) if x.endswith("10.77.0.0/16 accept"))
    assert private < allowed and stranger < allowed
    for lent in ("192.168.1.1", "10.0.0.1", "172.20.10.1", "100.64.0.1", "10.77.0.1"):
        address = ipaddress.ip_address(lent)
        assert any(address in ipaddress.ip_network(p) for p in wan.PRIVATE), lent
    assert not any(
        ipaddress.ip_address("1.1.1.1") in ipaddress.ip_network(p) for p in wan.PRIVATE
    )


def test_phones_are_those_on_this_node_s_own_wifi(tmp_path: Path) -> None:
    assert wan.phones(Node(tmp_path).run) == [PHONE]


@pytest.mark.parametrize("how", ["unplugged", "off", "refused", "clash", "no names"])
def test_whatever_goes_wrong_nothing_is_forwarded(tmp_path: Path, how: str) -> None:
    n = Node(tmp_path)
    wan.set_share(n.conf, True)
    n.step()
    if how == "unplugged":
        n.usb = ""
    elif how == "off":
        wan.set_share(n.conf, False)
    elif how == "refused":
        n.refuse = True
    elif how == "clash":
        n.lent = "10.77.3.4"
    else:
        n.servers = []
    said = n.step()
    assert not said["sharing"] and n.forward.read_text() == "0"
    assert n.resolv.read_text() == ""
    assert bool(said["why"]) == (how in ("refused", "clash", "no names"))


def test_the_mesh_cable_is_never_taken_for_internet(tmp_path: Path) -> None:
    n = Node(tmp_path)
    n.usb = "eth0"
    assert n.step()["plugged"] is False


def test_another_node_follows_the_host_s_switch_and_keeps_it(tmp_path: Path) -> None:
    n = Node(tmp_path, role="access")
    n.ask = lambda _conf: True
    assert n.step()["sharing"] is True

    def gone(_conf: Path) -> bool:
        raise OSError("no host")

    n.ask = gone
    assert n.step()["sharing"] is True
    n.ask = lambda _conf: False
    assert n.step()["sharing"] is False


def test_the_host_tells_only_its_own_nodes(tmp_path: Path) -> None:
    key = base64.b64encode(b"k" * 32).decode()
    (tmp_path / "join-secrets.env").write_text(f"NODES_KEY={key}\n")
    assert wan.serve(tmp_path, "0" * 64) is None
    assert wan.serve(tmp_path, wan.node_token(key)) is False
    wan.set_share(tmp_path, True)
    assert wan.serve(tmp_path, wan.node_token(key)) is True


def test_name_servers_come_from_the_lease(tmp_path: Path) -> None:
    (tmp_path / "net/usb0").mkdir(parents=True)
    (tmp_path / "net/usb0/ifindex").write_text("7\n")
    (tmp_path / "7").write_text("ADDRESS=192.168.42.10\nDNS=192.168.42.129 fe80::1\n")
    assert wan.name_servers("usb0", tmp_path / "net", tmp_path) == ["192.168.42.129"]
    assert wan.name_servers("usb1", tmp_path / "net", tmp_path) == []


def test_the_card_says_what_is_so_and_forgets_an_old_reading(tmp_path: Path) -> None:
    state = tmp_path / "state"
    assert "no internet connection" in wan.card_html(tmp_path, "t", state)
    state.write_text(json.dumps({"plugged": True, "by": "a phone", "why": "<x>"}))
    page = wan.card_html(tmp_path, "t", state)
    assert "through a phone, for this MULE only" in page and "&lt;x&gt;" in page
    assert "value=1" in page and "Share with phones" in page
    wan.set_share(tmp_path, True)
    assert "Stop sharing" in wan.card_html(tmp_path, "t", state)
    import os

    os.utime(state, (1, 1))
    assert "no internet connection" in wan.card_html(tmp_path, "t", state)


def test_the_drivers_are_the_ones_networkd_gives_an_address() -> None:
    text = (TRACK / "templates" / "wan.network").read_text()
    line = next(x for x in text.splitlines() if x.startswith("Driver="))
    assert set(line.removeprefix("Driver=").split()) == set(wan.DRIVERS)


#: A made-up new-style iPhone serial: 24 characters, as USB reports it.
SERIAL = "00008030001A2B3C4D5E6F70"


def _usb(tmp: Path, vendor: str = "05ac") -> Path:
    usb = tmp / "usb"
    (usb / "1-1").mkdir(parents=True)
    (usb / "1-1" / "idVendor").write_text(vendor + "\n")
    (usb / "1-1" / "serial").write_text(SERIAL + "\n")
    (usb / "1-0:1.0").mkdir()  # an interface of it, with no vendor of its own
    return usb


def test_an_iphone_plugged_in_is_told_what_it_still_needs(tmp_path: Path) -> None:
    """BB-135: one node had no usbmuxd, and nothing said so."""
    usb, helper, lockdown = _usb(tmp_path), tmp_path / "usbmuxd", tmp_path / "lockdown"
    links: list[dict[str, object]] = [{"ifname": "eth1", "addr_info": []}]

    def run(args: list[str], _text: str | None = None) -> str:
        assert args[:4] == ["ip", "-j", "-4", "addr"]
        return json.dumps(links)

    def needs() -> str | None:
        return wan.iphone_needs(
            run, lambda n: "ipheth" if n == "eth1" else "", usb, helper, lockdown
        )

    assert needs() == wan.HELPER
    helper.touch()
    assert needs() == wan.TRUST
    lockdown.mkdir()
    (lockdown / f"{SERIAL}.plist").touch()  # usbmuxd puts a hyphen in
    assert needs() == wan.TRUST
    (lockdown / "00008030-001A2B3C4D5E6F70.plist").touch()
    assert needs() == wan.HOTSPOT
    links[0]["addr_info"] = [{"local": "172.20.10.2", "prefixlen": 28}]
    assert needs() is None
    # No iPhone, nothing to say; an older iPhone's 40-character UDID is kept whole.
    assert wan.iphone_needs(run, lambda _n: "", _usb(tmp_path / "x", "18d1")) is None
    assert wan.udid("a" * 40) == "a" * 40


def test_the_card_names_the_node_and_what_the_iphone_needs(tmp_path: Path) -> None:
    state = tmp_path / "state"
    (tmp_path / "node.json").write_text(json.dumps({"node": "mule-b"}))
    for need, words in (
        (wan.HELPER, "lacks the helper for iPhones (usbmuxd)"),
        (wan.TRUST, "Trust This Computer"),
        (wan.HOTSPOT, "Personal Hotspot"),
    ):
        state.write_text(json.dumps({"plugged": False, "iphone": need}))
        page = wan.card_html(tmp_path, "t", state)
        assert words in page and "plugged into mule-b" in page
        assert "On mule-b" in page
    state.write_text(json.dumps({"plugged": False, "iphone": None}))
    assert "An iPhone" not in wan.card_html(tmp_path, "t", state)


def test_each_look_says_what_the_iphone_needs(tmp_path: Path) -> None:
    node = Node(tmp_path)
    node.usb, node.iphone = "", wan.TRUST
    assert node.step()["iphone"] == wan.TRUST
