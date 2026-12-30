"""Internet for setup by Wi-Fi name and password, or by this node's own port.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). The Program Owner, 2026-12-29:
"The plan is for set up to enable a wireless connection through ssid and password
wireless or Ethernet."

A node has no spare radio, so it lends one of its mesh links: the Wi-Fi adapter, or
the Ethernet port. Phones use another radio and stay on. While a link is lent it is
out of bat0, so nothing of the exercise reaches the lender, and only answers and SSH
come in. Everything about it is in /run, the password too: it is gone when the link
is given back, and a node that restarts has its mesh link first.

ftx-lend.service runs ``hold`` as root for as long as the link is lent, and ``back``
whenever that ends, however it ends.
"""

from __future__ import annotations

import html
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ftx_durable import publish_record  # noqa: E402

NODE = Path("/etc/fml-ftx/node.json")
RUN = Path("/run/fml-ftx")
#: What the administrator asked for, with the password. Root only.
ASK = RUN / "lend-ask.json"
#: The link that is lent: ftx_mesh.py leaves it out of the mesh, and ftx_wan.py
#: takes it as this node's internet.
LENT = RUN / "lent.json"
#: What the administrator's page shows. No password in it.
SAID = RUN / "lend-said.json"
SUPPLICANT = RUN / "lend-wpa.conf"
SUPPLICANT_LOG = RUN / "lend-wpa.log"
#: systemd.network(5): "All configuration files are collectively sorted and
#: processed in alphanumeric order", and the first that matches is used. So this one
#: comes before 12-ftx-uplink and 15-ftx-mesh-*.
NETWORK = Path("/run/systemd/network/05-ftx-lent.network")
SYS_NET = Path("/sys/class/net")
MESH_SETTINGS = Path("/etc/wpa_supplicant")
UNIT = "ftx-lend.service"
TABLE = "ftx_lent"
HALOW_DRIVER = "morse"

#: A network has this long to let the node in and give it an address.
CONNECT_S = 60.0
#: One failed key can be a weak signal; this many are a wrong password.
WRONG_KEYS = 2
#: Gone for this long, the network is given up.
LOST_S = 60.0
#: Under QUIET_BYTES a minute for QUIET_MIN minutes, nothing is being downloaded.
QUIET_BYTES, QUIET_MIN = 1_000_000, 20
LOOK_S = 2.0
COMMAND_TIMEOUT_S = 20.0

INTERFACE = re.compile(r"[A-Za-z0-9_.-]{1,15}")
#: IEEE 802.11: an SSID is at most 32 bytes. WPA: a passphrase is 8 to 63 printable
#: ASCII characters.
SSID_BYTES = 32
PASSPHRASE = re.compile(r"[\x20-\x7e]{8,63}")

WRONG = "the password is wrong, or the network refused this MULE"
UNSEEN = "the network was not found. Check its name, and move closer"
NO_ADDRESS = (
    "the network gave no address. It may need a sign-in page, which a MULE cannot use"
)
NO_CABLE = "no cable was found. Plug it in within a minute of pressing the button"
CLASH = "it uses the same addresses as this exercise"
LOST = "the network or the cable is gone"
QUIET = "nothing was downloading any more"
Run = Callable[..., str | None]


class LendError(ValueError):
    """What was asked for cannot be done; the text is for the administrator."""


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


def read(path: Path) -> dict[str, Any]:
    """Return a record, or nothing when there is none that can be read."""
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def lent(path: Path = LENT) -> str:
    """Return the interface that is lent now, or nothing."""
    name = str(read(path).get("name", ""))
    return name if INTERFACE.fullmatch(name) else ""


def wifi_link(node: dict[str, Any]) -> str:
    """Return the mesh's Wi-Fi adapter, never the HaLow radio; "" for none."""
    drivers = node.get("mesh_drivers") or {}
    for name in node.get("mesh_links") or []:
        if INTERFACE.fullmatch(str(name)) and drivers.get(name) != HALOW_DRIVER:
            return str(name)
    return ""


def check_wifi(ssid: str, password: str) -> None:
    """Refuse a name or password no Wi-Fi network can have."""
    if not ssid.strip() or len(ssid.encode()) > SSID_BYTES:
        raise LendError("type the network's name, at most 32 characters")
    if not ssid.isprintable():
        raise LendError("the network's name has a character that cannot be used")
    if password and not PASSPHRASE.fullmatch(password):
        raise LendError("a Wi-Fi password has 8 to 63 letters, digits or signs")


def wanted(ask: dict[str, Any], node: dict[str, Any]) -> dict[str, str]:
    """Return what to lend, checked. LendError says what is wrong with it."""
    how = ask.get("how")
    if how == "cable":
        name = str(node.get("uplink_interface") or "")
        if not INTERFACE.fullmatch(name):
            raise LendError("this MULE has no network port to use")
        return {"how": "cable", "name": name, "ssid": "", "password": ""}
    if how != "wifi":
        raise LendError("choose Wi-Fi or a network cable")
    ssid, password = str(ask.get("ssid", "")), str(ask.get("password", ""))
    check_wifi(ssid, password)
    if not (name := wifi_link(node)):
        raise LendError("this MULE has no Wi-Fi adapter to spare. Use a cable or USB")
    return {"how": "wifi", "name": name, "ssid": ssid, "password": password}


def country(name: str) -> str:
    """Return the country the mesh uses on this adapter, for the radio's limits."""
    try:
        text = (MESH_SETTINGS / f"wpa_supplicant-{name}.conf").read_text("utf-8")
    except OSError:
        return ""
    found = re.search(r"^country=([A-Z]{2})$", text, re.M)
    return found[1] if found else ""


def supplicant(ssid: str, password: str, where: str) -> str:
    """Return wpa_supplicant's settings for the lender's network.

    The name goes in as hex, so nothing in it is read as a setting. For the
    password, wpa_supplicant.conf(5) takes "an ASCII passphrase" in quotes up to the
    last quote on the line, and PASSPHRASE allows no line end.
    """
    lines = [f"country={where}"] if where else []
    lines += ["network={", f"\tssid={ssid.encode().hex()}", "\tscan_ssid=1"]
    if password:
        lines += ["\tkey_mgmt=WPA-PSK WPA-PSK-SHA256 SAE", f'\tpsk="{password}"']
        lines += ["\tieee80211w=1"]
    else:
        lines += ["\tkey_mgmt=NONE"]
    return "\n".join([*lines, "}", ""])


def network(name: str) -> str:
    """Return networkd's settings for a lent link: an IPv4 address, nothing else."""
    return (
        "# Written by ftx_lend.py while this link is lent; removed after.\n"
        f"[Match]\nName={name}\n\n"
        "[Link]\nMTUBytes=1500\nRequiredForOnline=no\n\n"
        "[Network]\nDHCP=ipv4\nLinkLocalAddressing=no\nIPv6AcceptRA=no\n\n"
        "[DHCPv4]\nSendHostname=no\nUseHostname=no\nUseDomains=no\n"
    )


def guard(name: str) -> str:
    """Return the rules for a lent link: answers and SSH in, as in ftx_wan.guard."""
    from ftx_wan import guard as rules

    return (
        f"table ip {TABLE} {{}}\ndelete table ip {TABLE}\n"
        f"table ip {TABLE} {{\n{rules(name)}}}\n"
    )


def why_not_in(log: str) -> str:
    """Return why the network did not let this node in, from the supplicant's log.

    The link's own carrier cannot tell: it comes up before the password is checked.
    """
    if "CTRL-EVENT-CONNECTED" in log:  # after the password was accepted
        return NO_ADDRESS
    # "Trying to associate" or "Trying to authenticate": it was found, not joined.
    return WRONG if "Trying to a" in log else UNSEEN


class Lend:
    """One link on loan, from taking it out of the mesh to putting it back."""

    def __init__(
        self,
        run: Run = command,
        start: Callable[[list[str]], Any] = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up; hold() does the work."""
        self.run, self.start, self.clock, self.sleep = run, start, clock, sleep
        self.stop = False

    def say(self, **what: object) -> None:
        """Leave how it is for the administrator's page."""
        publish_record(SAID, json.dumps(what) + "\n", public=True)

    def carrier(self, name: str) -> bool:
        """Whether the link is up and joined."""
        try:
            return (SYS_NET / name / "carrier").read_text().strip() == "1"
        except OSError:  # the kernel refuses to read it while the link is down
            return False

    def address(self, name: str) -> ipaddress.IPv4Interface | None:
        """Return the address the lender gave, if it gave one."""
        try:
            links = json.loads(
                self.run(["ip", "-j", "-4", "addr", "show", "dev", name]) or "[]"
            )
        except ValueError:
            return None
        for link in links:
            for a in link.get("addr_info", []):
                if a.get("dynamic"):
                    return ipaddress.IPv4Interface(f"{a['local']}/{a['prefixlen']}")
        return None

    def received(self, name: str) -> int:
        """Return how many bytes came in on the link so far."""
        try:
            return int((SYS_NET / name / "statistics" / "rx_bytes").read_text())
        except (OSError, ValueError):
            return 0

    def take(self, want: dict[str, str]) -> None:
        """Take the link out of the mesh and join the lender's network.

        The mark is made first, so that ftx_mesh.py's timer leaves the link alone,
        and the rules before the link meets anybody.
        """
        name = want["name"]
        publish_record(LENT, json.dumps({"name": name}) + "\n", public=True)
        if self.run(["nft", "-f", "-"], guard(name)) is None:
            raise LendError("the firewall rules were refused, so nothing was joined")
        if want["how"] == "wifi":
            self.run(["systemctl", "stop", f"wpa_supplicant@{name}.service"])
        self.run(["ip", "link", "set", "dev", name, "nomaster"])
        self.run(["ip", "link", "set", "dev", name, "down"])
        NETWORK.parent.mkdir(parents=True, exist_ok=True)
        NETWORK.write_text(network(name))
        NETWORK.chmod(0o644)
        if self.run(["networkctl", "reload"]) is None:
            raise LendError("this MULE could not change its network settings")
        if want["how"] == "wifi":
            self.run(["iw", "dev", name, "set", "type", "managed"])
            publish_record(
                SUPPLICANT, supplicant(want["ssid"], want["password"], country(name))
            )
            SUPPLICANT_LOG.unlink(missing_ok=True)
            self.start(
                [
                    *("wpa_supplicant", "-i", name, "-c", str(SUPPLICANT)),
                    *("-f", str(SUPPLICANT_LOG)),
                ]
            )
        self.run(["ip", "link", "set", "dev", name, "up"])

    def log(self) -> str:
        """Return what the supplicant said so far."""
        try:
            return SUPPLICANT_LOG.read_text("utf-8", "replace")
        except OSError:
            return ""

    def wait(self, want: dict[str, str], ours: ipaddress.IPv4Network) -> None:
        """Return once the lender gave an address; LendError says why it did not."""
        end = self.clock() + CONNECT_S
        while self.clock() < end and not self.stop:
            if self.carrier(want["name"]) and (got := self.address(want["name"])):
                if got.network.overlaps(ours):
                    raise LendError(CLASH)
                return
            if self.log().count("reason=WRONG_KEY") >= WRONG_KEYS:
                break
            self.sleep(LOOK_S)
        if self.stop:
            return
        if want["how"] == "cable":
            raise LendError(NO_ADDRESS if self.carrier(want["name"]) else NO_CABLE)
        raise LendError(why_not_in(self.log()))

    def watch(self, name: str, how: str = "wifi") -> str:
        """Stay until stopped, the network is lost or nothing is downloaded.

        A cable stays until it is unplugged: given back while it is still in a
        router, the port would send mesh traffic there.
        """
        lost: float | None = None
        minute, had, quiet = self.clock(), self.received(name), 0
        while not self.stop:
            self.sleep(LOOK_S)
            now = self.clock()
            lost = None if self.carrier(name) else (lost or now)
            if lost is not None and now - lost >= LOST_S:
                return LOST
            if now - minute >= 60:
                got = self.received(name)
                quiet = quiet + 1 if got - had < QUIET_BYTES else 0
                minute, had = now, got
                if quiet >= QUIET_MIN and how == "wifi":
                    return QUIET
        return ""

    def hold(self) -> int:
        """Lend what was asked for until it ends; back() follows."""
        ask = read(ASK)
        ASK.unlink(missing_ok=True)
        node = read(NODE)
        by = str(ask.get("ssid", "")) if ask.get("how") == "wifi" else ""
        about = {"how": ask.get("how"), "ssid": by}
        self.say(state="joining", **about)
        try:
            want = wanted(ask, node)
            self.take(want)
            self.wait(want, ipaddress.IPv4Network(node["network"]))
        except LendError as e:
            self.say(state="ended", bad=True, why=str(e), **about)
            print(f"internet for setup: {e}", file=sys.stderr)
            return 0
        if self.stop:
            self.say(state="ended", bad=False, why="", **about)
            return 0
        self.say(state="on", **about)
        why = self.watch(want["name"], want["how"])
        gone = why == LOST and want["how"] == "wifi"  # a cable is meant to go
        self.say(state="ended", bad=gone, why=why, **about)
        return 0


def back(run: Run = command) -> None:
    """Give a lent link back to the mesh; nothing to do when none is.

    The mark goes last: until then ftx_mesh.py leaves the link alone. The rules stay
    until the link is down.
    """
    if name := lent():
        run(["ip", "link", "set", "dev", name, "down"])
        NETWORK.unlink(missing_ok=True)
        run(["networkctl", "reload"])
        run(["ip", "-4", "addr", "flush", "dev", name])
        LENT.unlink(missing_ok=True)
        if name == wifi_link(read(NODE)):
            run(["systemctl", "start", "--no-block", f"wpa_supplicant@{name}.service"])
        else:
            run(["ip", "link", "set", "dev", name, "up"])
    run(["nft", "delete", "table", "ip", TABLE])
    # Not ASK: a restart runs this between the old request and the new one.
    for path in (SUPPLICANT, SUPPLICANT_LOG):
        path.unlink(missing_ok=True)
    said = read(SAID)
    if said.get("state") in ("joining", "on"):  # it was stopped, or it crashed
        said = {**said, "state": "ended", "bad": False, "why": ""}
        publish_record(SAID, json.dumps(said) + "\n", public=True)


def asked(body: object, run: Run = command) -> None:
    """As root, for the setup page: lend a link, or give it back."""
    if not isinstance(body, dict):
        raise LendError("choose Wi-Fi or a network cable")
    if body.get("how") == "off":
        run(["systemctl", "stop", UNIT])
        return
    wanted(body, read(NODE))
    RUN.mkdir(parents=True, exist_ok=True)
    publish_record(ASK, json.dumps(body) + "\n")
    # Said here too, or the page shows how the last try ended until this one starts.
    said = {"state": "joining", "how": body["how"], "ssid": str(body.get("ssid", ""))}
    publish_record(SAID, json.dumps(said) + "\n", public=True)
    if run(["systemctl", "restart", "--no-block", UNIT]) is None:
        ASK.unlink(missing_ok=True)
        SAID.unlink(missing_ok=True)
        raise LendError("this MULE could not start it")


def now_html(said: dict[str, Any]) -> str:
    """Return one line on how the lent link is, or nothing."""
    by = html.escape(str(said.get("ssid") or "")) or "the network cable"
    if said.get("state") == "joining":
        return f"<p>Connecting to <b>{by}</b>. This takes up to a minute.</p>"
    if said.get("state") == "on":
        return f"<p>Network: <b>{by}</b>.</p>"
    if said.get("why"):
        kind = " class=bad" if said.get("bad") else ""
        verb = "Not connected to" if said.get("bad") else "Disconnected from"
        why = html.escape(str(said["why"]))
        return (
            f"<p{kind}>{verb} <b>{by}</b>: {why}. The link to other MULEs is back.</p>"
        )
    return ""


def form_html(node: dict[str, Any], csrf: str, said: dict[str, Any]) -> str:
    """Return the two ways to connect, or the button that ends it."""
    token = f"<input type=hidden name=csrf value={csrf}>"
    if said.get("state") in ("joining", "on"):
        end = (
            "<p>Finished? Unplug the cable. The port goes back to linking MULEs "
            "within about a minute.</p>"
            if said.get("how") == "cable"
            else "<p class=hint>It also disconnects by itself 20 minutes after the "
            "last download.</p>"
        )
        verb = (
            "Unplugged. Disconnect now" if said.get("how") == "cable" else "Disconnect"
        )
        return (
            f"<form method=post action=lend>{token}<input type=hidden name=how "
            f"value=off><button class=primary>{verb}</button></form>{end}"
        )
    out = ""
    if wifi_link(node):
        out += (
            "<details><summary>Connect by Wi-Fi</summary>"
            "<p>For setting up, not during the exercise: this MULE's fast link to "
            "other MULEs is off while it is connected.</p>"
            f"<form method=post action=lend>{token}"
            "<input type=hidden name=how value=wifi>"
            "<label>Network name<input name=ssid required maxlength=32 "
            "autocapitalize=none autocorrect=off spellcheck=false></label>"
            "<label>Password<input name=password type=password maxlength=63 "
            "autocomplete=off></label>"
            "<p class=hint>Leave the password empty for an open network. Networks with "
            "a sign-in page or a user name do not work. The password is forgotten when "
            "it disconnects.</p>"
            "<button class=primary>Connect</button></form></details>"
        )
    if node.get("uplink_interface"):
        out += (
            "<details><summary>Connect by network cable</summary><ol>"
            "<li>Unplug any cable between this MULE and another.</li>"
            "<li>Press <b>Use the network port</b>.</li>"
            "<li><b>Then</b> plug in the cable from your router, within a minute.</li>"
            "<li>Unplug it when the downloads are done.</li></ol>"
            f"<form method=post action=lend>{token}"
            "<input type=hidden name=how value=cable>"
            "<button class=primary>Use the network port</button></form></details>"
        )
    return out


def card_html(conf: Path, csrf: str) -> str:
    """Return this part of the administrator's internet card."""
    said = read(SAID)
    return now_html(said) + form_html(read(conf / "node.json"), csrf, said)


if __name__ == "__main__":
    if sys.argv[1:] == ["back"]:
        back()
        sys.exit(0)
    HOLD = Lend()

    def end(*_: object) -> None:
        """Stop at the next look."""
        HOLD.stop = True

    signal.signal(signal.SIGTERM, end)
    os.umask(0o077)
    sys.exit(HOLD.hold())
