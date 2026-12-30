"""Tests for os/ftx-2027-iec/ftx_lend.py: internet for setup, by Wi-Fi or cable."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_lend as lend  # noqa: E402
import ftx_mesh as mesh  # noqa: E402
import ftx_setup as setup  # noqa: E402
import ftx_wan as wan  # noqa: E402

NODE = {
    "network": "10.77.0.0/16",
    "mesh_links": ["halow0", "wmesh0"],
    "mesh_drivers": {"halow0": "morse", "wmesh0": "mt76x2u"},
    "uplink_interface": "eth0",
}
SECRET = "correct horse"  # noqa: S105
WIFI = {"how": "wifi", "ssid": "Lab net", "password": SECRET}


class Bench:
    """A node whose links, supplicant and clock are played."""

    def __init__(self) -> None:
        """Start with a network that lets the node in."""
        self.calls: list[str] = []
        self.started: list[list[str]] = []
        self.now, self.joins, self.lease = 0.0, True, "192.168.1.20"
        self.rate, self.gone_at, self.stop_at = 10_000_000, 1e9, 1e9
        self.loan = lend.Lend(self.run, self.started.append, lambda: self.now, self.nap)
        self.loan.carrier = self.carrier  # type: ignore[method-assign]
        self.loan.received = lambda _n: int(self.now * self.rate)  # type: ignore[method-assign]

    def run(self, args: list[str], text: str | None = None) -> str | None:
        """Answer as the system's programs do."""
        self.calls.append(" ".join(args))
        if "addr" in args and "show" in args:
            one = {"local": self.lease, "prefixlen": 24, "dynamic": True}
            return json.dumps([{"addr_info": [one] if self.lease else []}])
        return text or ""

    def carrier(self, _name: str) -> bool:
        """Say it is joined until the network goes away."""
        return self.joins and self.now < self.gone_at

    def nap(self, seconds: float) -> None:
        """Let time pass; SIGTERM comes when it is due."""
        self.now += seconds
        self.loan.stop = self.now >= self.stop_at


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bench:
    """Every file ftx_lend uses, in a folder of its own."""
    for name in ("ASK", "LENT", "SAID", "SUPPLICANT", "SUPPLICANT_LOG", "NODE"):
        monkeypatch.setattr(lend, name, tmp_path / name)
    monkeypatch.setattr(lend, "RUN", tmp_path)
    monkeypatch.setattr(lend, "MESH_SETTINGS", tmp_path)
    monkeypatch.setattr(lend, "NETWORK", tmp_path / "net" / "05.network")
    monkeypatch.setattr(lend.lent, "__defaults__", (tmp_path / "LENT",))
    lend.NODE.write_text(json.dumps(NODE))
    return Bench()


def ask(what: dict[str, str]) -> None:
    lend.ASK.write_text(json.dumps(what))


def said() -> dict[str, object]:
    return json.loads(lend.SAID.read_text())


def test_the_adapter_is_marked_and_guarded_before_it_meets_anybody(
    bench: Bench,
) -> None:
    ask(WIFI)
    bench.stop_at = 200
    assert bench.loan.hold() == 0
    order = [
        next(i for i, c in enumerate(bench.calls) if c.startswith(start))
        for start in (
            "nft -f",
            "systemctl stop wpa_supplicant@wmesh0",
            "ip link set dev wmesh0 nomaster",
            "networkctl reload",
            "ip link set dev wmesh0 up",
        )
    ]
    assert order == sorted(order)
    assert bench.started[0][:3] == ["wpa_supplicant", "-i", "wmesh0"]
    assert "halow0" not in " ".join(bench.calls)
    assert lend.lent() == "wmesh0"


def test_the_password_is_only_in_the_supplicants_own_file(bench: Bench) -> None:
    ask(WIFI)
    bench.stop_at = 200
    bench.loan.hold()
    assert SECRET not in " ".join(bench.calls) + str(bench.started)
    assert SECRET not in lend.SAID.read_text() + lend.LENT.read_text()
    assert not lend.ASK.exists()
    assert lend.SUPPLICANT.stat().st_mode & 0o077 == 0
    lend.back(bench.run)
    assert not lend.SUPPLICANT.exists()


@pytest.mark.parametrize(
    ("log", "why"),
    [
        ("Trying to associate\n" + "x reason=WRONG_KEY\n" * 2, lend.WRONG),
        ("Trying to authenticate\nCTRL-EVENT-SSID-TEMP-DISABLED", lend.WRONG),
        ("Trying to associate\nCTRL-EVENT-CONNECTED", lend.NO_ADDRESS),
        ("", lend.UNSEEN),
    ],
)
def test_a_network_that_does_not_let_it_in_says_why(
    bench: Bench, log: str, why: str
) -> None:
    ask(WIFI)
    bench.joins = False
    bench.loan.start = lambda _args: lend.SUPPLICANT_LOG.write_text(log)
    bench.loan.hold()
    assert (said()["state"], said()["bad"], said()["why"]) == ("ended", True, why)
    assert bench.now <= lend.CONNECT_S + lend.LOOK_S


def test_a_wrong_password_is_said_soon_though_the_link_looks_joined(
    bench: Bench,
) -> None:
    ask(WIFI)
    bench.lease = ""  # the carrier is up before the password is checked
    text = "Trying to associate\n" + "x reason=WRONG_KEY\n" * 2
    bench.loan.start = lambda _args: lend.SUPPLICANT_LOG.write_text(text)
    bench.loan.hold()
    assert said()["why"] == lend.WRONG
    assert bench.now < lend.CONNECT_S / 2


def test_no_address_and_our_own_addresses_are_refused(bench: Bench) -> None:
    ask(WIFI)
    bench.lease = ""
    text = "Trying to associate\nCTRL-EVENT-CONNECTED"
    bench.loan.start = lambda _args: lend.SUPPLICANT_LOG.write_text(text)
    bench.loan.hold()
    assert said()["why"] == lend.NO_ADDRESS
    ask(WIFI)
    bench.lease = "10.77.5.9"
    bench.loan.hold()
    assert said()["why"] == lend.CLASH


def test_it_ends_when_the_network_is_lost(bench: Bench) -> None:
    ask(WIFI)
    bench.gone_at = 300
    bench.loan.hold()
    assert said()["why"] == lend.LOST and said()["bad"]
    assert bench.now == pytest.approx(300 + lend.LOST_S, abs=5)


def test_it_ends_after_the_downloads_but_never_during_one(bench: Bench) -> None:
    ask(WIFI)
    bench.stop_at = 10_000
    bench.loan.hold()
    assert said()["why"] == ""  # it was stopped: it never ended by itself
    fresh = Bench()
    ask(WIFI)
    fresh.rate = 100  # chatter on somebody's network, not a download
    fresh.loan.hold()
    assert said()["why"] == lend.QUIET and not said()["bad"]
    assert fresh.now < (lend.QUIET_MIN + 2) * 60


def test_a_cable_stays_until_it_is_unplugged(bench: Bench) -> None:
    ask({"how": "cable"})
    bench.rate, bench.gone_at = 0, 9000
    bench.loan.hold()
    assert bench.now >= 9000 and not said()["bad"]
    assert bench.started == []
    assert "Name=eth0" in lend.NETWORK.read_text()


def test_back_returns_the_link_and_lifts_the_mark_last(bench: Bench) -> None:
    ask(WIFI)
    bench.stop_at = 200
    bench.loan.hold()
    bench.calls.clear()
    seen: list[bool] = []

    def run(args: list[str], text: str | None = None) -> str | None:
        if args[0] == "networkctl":
            seen.append(bool(lend.lent()) and not lend.NETWORK.exists())
        return bench.run(args, text)

    lend.back(run)
    assert seen == [True]
    assert lend.lent() == ""
    assert bench.calls[0] == "ip link set dev wmesh0 down"
    assert "systemctl start --no-block wpa_supplicant@wmesh0.service" in bench.calls
    assert bench.calls[-1] == f"nft delete table ip {lend.TABLE}"


def test_back_after_a_crash_says_it_ended_and_keeps_a_new_request(
    bench: Bench,
) -> None:
    lend.SAID.write_text(json.dumps({"state": "on", "how": "wifi", "ssid": "x"}))
    ask(WIFI)  # "restart" runs back() between the old request and the new one
    lend.back(bench.run)
    assert said()["state"] == "ended"
    assert lend.ASK.exists()


@pytest.mark.parametrize(
    ("what", "says"),
    [
        ({**WIFI, "ssid": " "}, "name"),
        ({**WIFI, "ssid": "x" * 33}, "32"),
        ({**WIFI, "ssid": "a\nb"}, "character"),
        ({**WIFI, "password": "short"}, "8 to 63"),
        ({**WIFI, "password": 'good"\nssid=bad'}, "8 to 63"),
        ({"how": "smoke"}, "choose"),
    ],
)
def test_what_cannot_be_used_is_refused_in_plain_words(
    bench: Bench, what: dict[str, str], says: str
) -> None:
    with pytest.raises(lend.LendError, match=says):
        lend.asked(what, bench.run)
    assert bench.calls == [] and not lend.ASK.exists()


def test_a_node_with_only_halow_has_nothing_to_lend() -> None:
    only = {**NODE, "mesh_links": ["halow0"]}
    assert lend.wifi_link(only) == ""
    with pytest.raises(lend.LendError, match="cable or USB"):
        lend.wanted(WIFI, only)
    assert "Connect by Wi-Fi" not in lend.form_html(only, "t", {})


def test_a_name_cannot_become_a_setting() -> None:
    text = lend.supplicant('x"\n}', 'a"b c}d#e', "US")
    assert re.search(r"^\tssid=[0-9a-f]+$", text, re.M)
    assert '\tpsk="a"b c}d#e"\n' in text
    assert "country=US\n" in text
    assert "key_mgmt=NONE" in lend.supplicant("open", "", "US")


def test_the_mesh_leaves_a_lent_link_alone(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    up = {"flags": ["UP", "LOWER_UP"]}
    links = [
        {"ifname": mesh.ANCHOR, "master": mesh.MESH, **up},
        {"ifname": "wmesh0", **up},
    ]
    done: list[list[str]] = []

    def look() -> None:
        done.clear()
        mesh.reconcile(lend.NODE, lambda: links, done.append, lambda: mesh.ANCHOR)

    look()
    assert done == [["wmesh0", "master", mesh.MESH]]
    lend.LENT.write_text(json.dumps({"name": "wmesh0"}))
    look()
    assert done == []


def test_a_lent_link_counts_as_this_nodes_internet(bench: Bench) -> None:
    def route(_args: list[str], _text: str | None = None) -> str:
        return json.dumps([{"dev": "wmesh0"}])

    assert wan.uplink(route, lambda _n: "mt76x2u") is None
    lend.LENT.write_text(json.dumps({"name": "wmesh0"}))
    assert wan.uplink(route, lambda _n: "mt76x2u") == "wmesh0"


def test_the_page_escapes_a_networks_name_and_offers_one_way_out() -> None:
    on = {"state": "on", "how": "wifi", "ssid": "<b>x"}
    assert "<b>x" not in lend.now_html(on).replace("<b>&lt;b&gt;x", "")
    page = lend.form_html(NODE, "t", on)
    assert page.count("<button") == 1 and "Disconnect" in page


def test_the_unit_gives_the_link_back_however_it_ends() -> None:
    unit = (TRACK / "templates/units/ftx-lend.service").read_text()
    assert re.search(r"^ExecStopPost=.*ftx_lend.py back$", unit, re.M)
    assert "[Install]" not in unit  # never at start-up
    assert "ftx-lend" not in (TRACK / "install.sh").read_text()


def test_the_setup_page_asks_and_never_repeats_the_password() -> None:
    class Page:
        """Only what Wizard.lend uses."""

        def __init__(self) -> None:
            """Remember what was asked."""
            self.asked: list[object] = []
            self.request = self.asked.append

    page = Page()
    told = setup.Wizard.lend(page, dict(WIFI))  # type: ignore[arg-type]
    assert page.asked == [{"lend": WIFI}] and SECRET not in told
    told = setup.Wizard.lend(page, {**WIFI, "password": "short"})  # type: ignore[arg-type]
    assert "8 to 63" in told and len(page.asked) == 1
    setup.Wizard.lend(page, {"how": "cable", "ssid": "x"})  # type: ignore[arg-type]
    assert page.asked[1] == {"lend": {"how": "cable"}}


def test_a_new_try_does_not_show_how_the_last_one_ended(bench: Bench) -> None:
    lend.SAID.write_text(json.dumps({"state": "ended", "bad": True, "why": "x"}))
    lend.asked(dict(WIFI), bench.run)
    assert said() == {"state": "joining", "how": "wifi", "ssid": "Lab net"}
    assert lend.ASK.stat().st_mode & 0o077 == 0
