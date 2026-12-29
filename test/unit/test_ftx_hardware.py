"""What each radio and port of a node can do, and the job suggested for it (B-28)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
sys.path.insert(0, str(ROOT))
import ftx_hardware as hw  # noqa: E402

# The shape of `iw phy phy0 info` (iw 6.9, Debian 13), cut to what is read.
IW = """Wiphy phy0
\twiphy index: 0
\tBand 1:
\t\tFrequencies:
{two}
\tBand 2:
\t\tFrequencies:
{five}
\tSupported interface modes:
{modes}
\tsoftware interface modes (can always be added):
\t\t * monitor
\t\t * mesh point extras
\tvalid interface combinations:
\t\t * #{{ managed }} <= 1, #{{ AP, mesh point }} <= 1
"""


def iw_text(*modes: str, five: bool = True) -> str:
    """Build one adapter's answer."""
    return IW.format(
        two="\t\t\t* 2412.0 MHz [1] (20.0 dBm)\n\t\t\t* 2484.0 MHz [14] (disabled)",
        five="\t\t\t* 5180.0 MHz [36] (22.0 dBm)" if five else "",
        modes="\n".join(f"\t\t * {m}" for m in modes),
    )


FULL = iw_text("managed", "AP", "mesh point")
AP_ONLY = iw_text("managed", "AP")
CLIENT_ONLY = iw_text("managed")


#: Built into the kernel, so there is no module to name: the Pi 4's own network port, as
#: read on pi-mule-2 on 2026-12-28.
BUILT_IN = {"bcmgenet"}


class Bench:
    """A made-up /sys/class/net and the answers of `iw`."""

    def __init__(self, root: Path) -> None:
        """Start with no interfaces."""
        self.net, self.said, self.n = root / "net", {}, 0
        self.net.mkdir()

    def add(
        self, name: str, driver: str, said: str | None = None, bus: str = "usb"
    ) -> Bench:
        """Add a port, or a radio when it has an `iw` answer."""
        self.n += 1
        device = self.net.parent / "devices" / f"{bus}{self.n}"
        device.mkdir(parents=True)
        run_by = (
            self.net.parent / "bus" / bus / "drivers" / f"{driver}{self.n}" / driver
        )
        run_by.mkdir(parents=True)
        (device / "driver").symlink_to(run_by)
        if driver not in BUILT_IN:
            module = self.net.parent / "module" / driver
            module.mkdir(parents=True, exist_ok=True)
            (run_by / "module").symlink_to(module)
        subsystem = self.net.parent / "bus" / bus
        subsystem.mkdir(parents=True, exist_ok=True)
        (device / "subsystem").symlink_to(subsystem)
        here = self.net / name
        here.mkdir()
        (here / "device").symlink_to(device)
        (here / "type").write_text("1\n")
        (here / "address").write_text(f"02:00:00:00:00:{self.n:02x}\n")
        if said is not None:
            phy = here / "phy80211"
            phy.mkdir()
            (phy / "name").write_text(f"phy{self.n}\n")
            (phy / "macaddress").write_text(f"00:11:22:33:44:{self.n:02x}\n")
            self.said[f"phy{self.n}"] = said
        return self

    def scan(self) -> hw.Found:
        """Read it as a node would."""
        found = hw.scan(self.net, self.said.get)
        assert found is not None
        return found


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    """Return an empty node."""
    return Bench(tmp_path)


def test_a_built_in_driver_is_found_and_a_made_up_interface_is_not(
    bench: Bench,
) -> None:
    """The Pi's own port was missed: it has a driver but no module."""
    bench.add("eth0", "bcmgenet", bus="platform")
    for name in ("br0", "bat0"):  # as Linux shows them: no device behind them
        (bench.net / name).mkdir()
        (bench.net / name / "type").write_text("1\n")
    assert bench.scan().ports == ("eth0",)


def test_a_plain_file_among_the_interfaces_hides_nothing(bench: Bench) -> None:
    """Linux keeps one there, bonding_masters, once its bonding module is loaded."""
    bench.add("eth0", "bcmgenet", bus="platform").add("wlan0", "brcmfmac", AP_ONLY)
    (bench.net / "bonding_masters").write_text("bond0\n")
    found = bench.scan()
    assert found.ports == ("eth0",) and [r.name for r in found.radios] == ["wlan0"]


def our_pi(bench: Bench) -> Bench:
    """Return the FTX node: Pi 4, HaLow HAT and AWUS036ACM."""
    return (
        bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio")
        .add("eth0", "bcmgenet", bus="platform")
        .add("halow0", "morse", FULL, "spi")
        .add("wmesh0", "mt76x2u", FULL)
    )


def test_the_ftx_node_keeps_the_settings_it_has(bench: Bench) -> None:
    plan = hw.suggest(our_pi(bench).scan())
    assert (plan.phones, plan.cable) == ("wlan0", "eth0")
    assert plan.links == (
        {"interface": "halow0", "bearer": "halow"},
        {"interface": "wmesh0", "bearer": "wifi"},
    )
    assert plan.notes == ()


def test_iw_s_answer_is_read_from_the_right_list() -> None:
    can = hw.parse_iw(FULL)
    assert can.phones and can.mesh and can.channels == {1, 36}
    # "monitor" and the combinations list also hold these words.
    assert not hw.parse_iw(CLIENT_ONLY).phones
    assert not hw.parse_iw(CLIENT_ONLY).mesh
    assert hw.parse_iw("") == hw.Ability(False, False, frozenset())


def test_a_pc_with_other_names_and_makers_gets_every_job(bench: Bench) -> None:
    bench.add("enp3s0", "r8169", bus="pci").add("wlp2s0", "ath10k_pci", FULL, "pci")
    bench.add("wlx001", "ath9k_htc", FULL)
    plan = hw.suggest(bench.scan())
    assert (plan.phones, plan.cable) == ("wlp2s0", "enp3s0")
    # No fixed driver: the name is tied to this adapter's own address.
    assert plan.links == (
        {
            "interface": "wmesh0",
            "bearer": "wifi",
            "driver": "ath9k_htc",
            "address": "00:11:22:33:44:03",
        },
    )


def test_the_only_adapter_that_can_mesh_is_not_spent_on_phones(bench: Bench) -> None:
    bench.add("wlan0", "mt7921e", FULL, "pci").add("wlan1", "rtl8xxxu", AP_ONLY)
    plan = hw.suggest(bench.scan())
    assert plan.phones == "wlan1"
    assert [x["driver"] for x in plan.links] == ["mt7921e"]


def test_an_adapter_that_cannot_do_a_job_says_so_and_is_left_out(bench: Bench) -> None:
    bench.add("wlan0", "iwlwifi", CLIENT_ONLY, "pci")
    found = bench.scan()
    plan = hw.suggest(found)
    assert plan.phones is None and plan.links == ()
    assert any("cannot make a Wi-Fi network" in n for n in plan.notes)
    assert "cannot" in hw.describe(found.radios[0])


def test_a_mesh_channel_the_adapter_lacks_rules_it_out(bench: Bench) -> None:
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio")
    bench.add("wlan1", "ath9k_htc", iw_text("managed", "AP", "mesh point", five=False))
    assert hw.suggest(bench.scan(), mesh_channel=36).links == ()
    assert len(hw.suggest(bench.scan(), mesh_channel=1).links) == 1


def test_two_identical_adapters_are_told_apart_by_address(bench: Bench) -> None:
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio")
    bench.add("wlan1", "mt76x2u", FULL).add("wlan2", "mt76x2u", FULL)
    plan = hw.suggest(bench.scan())
    assert [x["address"] for x in plan.links] == ["00:11:22:33:44:02"]
    assert any("two" in n.lower() for n in plan.notes)


def test_phones_and_the_link_on_one_kind_of_adapter_do_not_swap(bench: Bench) -> None:
    # B-38: a name given by driver alone could land on the phones' adapter.
    bench.add("wlan0", "mt76x2u", FULL).add("wlan1", "mt76x2u", FULL)
    plan = hw.suggest(bench.scan())
    assert plan.phones == "wlan0"
    assert [x["address"] for x in plan.links] == ["00:11:22:33:44:02"]


def test_no_iw_answer_falls_back_to_the_parts_we_know(bench: Bench) -> None:
    our_pi(bench).said.clear()
    plan = hw.suggest(bench.scan())
    assert plan.phones == "wlan0"
    assert [x["bearer"] for x in plan.links] == ["halow", "wifi"]


def test_halow_is_never_offered_as_the_phones_wifi(bench: Bench) -> None:
    bench.add("wlan0", "morse", FULL, "spi")
    plan = hw.suggest(bench.scan())
    assert plan.phones is None
    assert plan.links == ({"interface": "wlan0", "bearer": "halow"},)


def test_an_unreadable_system_is_unknown_not_empty(tmp_path: Path) -> None:
    assert hw.scan(tmp_path / "none", lambda _phy: None) is None


@pytest.mark.parametrize(
    ("pick", "why"),
    [
        ({"phones": "wlan9"}, "not plugged in"),
        ({"phones": "halow0"}, "HaLow"),
        ({"phones": "wmesh0", "mesh": "wmesh0"}, "two jobs"),
        ({"phones": "wlan0", "mesh": "wlan0"}, "two jobs"),
        ({"phones": "wlan0", "mesh": "eth0"}, "cannot"),
        ({"phones": "wlan0", "cable": "wlan0"}, "cable"),
    ],
)
def test_a_choice_that_cannot_work_is_refused(
    bench: Bench, pick: dict[str, str], why: str
) -> None:
    with pytest.raises(hw.ChoiceError, match=why):
        hw.choose(our_pi(bench).scan(), **pick)


def test_a_choice_replaces_the_suggestion(bench: Bench) -> None:
    bench.add("eth0", "bcmgenet", bus="platform")
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio").add("wlan1", "mt76x2u", FULL)
    plan = hw.choose(bench.scan(), phones="wlan1", mesh="", cable="eth0")
    assert plan.phones == "wlan1" and plan.links == () and plan.cable == "eth0"


def test_known_parts_say_tested_and_others_say_should_work(bench: Bench) -> None:
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio").add("wlan1", "ath9k_htc", FULL)
    first, second = bench.scan().radios
    assert "tested" in hw.describe(first).lower()
    assert "should work" in hw.describe(second).lower()


def test_the_setup_wifi_adapter_for_the_installer(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    our_pi(bench)
    assert hw.main(["phones"], bench.net, bench.said.get) == 0
    assert capsys.readouterr().out.strip() == "wlan0"
