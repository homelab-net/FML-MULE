"""The setup page's list of parts: what it says, and what a choice changes (B-28)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_hardware as hw
import ftx_parts
from test_ftx_hardware import AP_ONLY, CLIENT_ONLY, FULL, Bench, our_pi

NODE = {"name": "mule-1", "ap_interface": "wlan0", "uplink_interface": "eth0"}


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    """Return an empty node."""
    return Bench(tmp_path)


def parts(bench: Bench, tmp_path: Path, lora: tuple[str, ...] = ()) -> ftx_parts.Parts:
    """Return the page's helper over a made-up node."""
    return ftx_parts.Parts(
        tmp_path, lambda: bench.net, lambda: list(lora), 36, bench.said.get
    )


def test_the_ftx_node_file_is_left_exactly_as_it_was(
    bench: Bench, tmp_path: Path
) -> None:
    p = parts(our_pi(bench), tmp_path)
    assert p.apply(NODE) == NODE
    assert p.links() == [
        {"interface": "halow0", "bearer": "halow"},
        {"interface": "wmesh0", "bearer": "wifi"},
    ]


def test_another_computer_gets_its_own_names(bench: Bench, tmp_path: Path) -> None:
    bench.add("enp3s0", "r8169", bus="pci").add("wlp2s0", "ath10k_pci", AP_ONLY, "pci")
    bench.add("wlan1", "ath9k_htc", FULL)
    p = parts(bench, tmp_path)
    node = p.apply(NODE)
    assert (node["ap_interface"], node["uplink_interface"]) == ("wlp2s0", "enp3s0")
    # The node file has the fixed name; a join before the restart needs today's.
    assert (p.links() or [])[0]["interface"] == "wmesh0"
    assert p.links_now() == [{"interface": "wlan1", "bearer": "wifi"}]


def test_a_choice_is_kept_and_used(bench: Bench, tmp_path: Path) -> None:
    bench.add("eth0", "bcmgenet", bus="platform")
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio").add("wlan1", "mt76x2u", FULL)
    parts(bench, tmp_path).save({"phones": "wlan1", "mesh": "", "cable": ""})
    again = parts(bench, tmp_path)  # the page restarted
    node = again.apply(NODE)
    assert node["ap_interface"] == "wlan1" and again.links() == []
    assert node["uplink_interface"] == "setupnone0"  # "Not used" means not used


def test_a_part_pulled_out_after_the_choice_is_said(
    bench: Bench, tmp_path: Path
) -> None:
    our_pi(bench)
    p = parts(bench, tmp_path)
    p.save({"phones": "wlan0", "mesh": "wmesh0", "cable": "eth0"})
    (bench.net / "wmesh0/device").unlink()
    assert "wmesh0 is not plugged in" in p.summary()
    assert p.links() == [{"interface": "halow0", "bearer": "halow"}]
    assert p.apply(NODE)["ap_interface"] == "wlan0"


def test_a_refused_choice_changes_nothing(bench: Bench, tmp_path: Path) -> None:
    p = parts(our_pi(bench), tmp_path)
    with pytest.raises(hw.ChoiceError):
        p.save({"phones": "wmesh0", "mesh": "wmesh0", "cable": "eth0"})
    assert not (tmp_path / ftx_parts.CHOSEN).exists()


@pytest.mark.parametrize("kept", ["", "[]", '{"phones": "x"}', "not json"])
def test_a_damaged_choice_is_ignored(bench: Bench, tmp_path: Path, kept: str) -> None:
    (tmp_path / ftx_parts.CHOSEN).write_text(kept)
    assert parts(our_pi(bench), tmp_path).apply(NODE) == NODE


def test_the_page_says_what_is_here_and_what_is_missing(
    bench: Bench, tmp_path: Path
) -> None:
    said = parts(our_pi(bench), tmp_path, ("/dev/x",)).summary()
    assert "HaLow, Wi-Fi (wmesh0), cable (eth0)" in said and "Plugged in" in said
    bare = parts(Bench(_new(tmp_path)), tmp_path).summary()
    assert bare.count("none found") == 3
    assert "No adapter here can make a Wi-Fi network" in bare


def test_only_parts_that_can_do_a_job_are_offered(bench: Bench, tmp_path: Path) -> None:
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio").add("wlan1", "iwlwifi", CLIENT_ONLY)
    form = parts(bench, tmp_path).form()
    phones = form.split("name=phones>")[1].split("</select>")[0]
    assert "wlan0" in phones and "wlan1" not in phones and "Not used" not in phones
    mesh = form.split("name=mesh>")[1].split("</select>")[0]
    assert "wlan" not in mesh and "None found" in mesh
    assert "cannot make one" in form  # and why wlan1 is not on the list


def test_two_adapters_of_one_kind_are_told_apart(bench: Bench, tmp_path: Path) -> None:
    our_pi(bench).add("wlan7", "mt76x2u", FULL)
    p = parts(bench, tmp_path)
    (link,) = [x for x in p.links() or [] if x["bearer"] == "wifi"]
    assert link["address"]  # so the two cannot swap (B-38)
    # Nothing is wrong, so nothing is in red, and the name is one a person can find.
    assert "class=bad" not in p.summary()
    assert p.links_now()[1]["interface"] in ("wlan7", "wmesh0")
    assert "Wi-Fi for phones or link to another node. Tested." in p.form()


def test_an_adapter_without_an_address_still_gives_a_node_file_that_renders(
    bench: Bench, tmp_path: Path
) -> None:
    our_pi(bench).add("wlan7", "mt76x2u", FULL)
    for name in ("wlan7", "wmesh0"):
        (bench.net / name / "phy80211/macaddress").unlink()
    links = parts(bench, tmp_path).links() or []
    assert all(x.get("address", "set") for x in links) and len(links) == 2


def test_names_from_the_system_are_escaped(bench: Bench, tmp_path: Path) -> None:
    bench.add("wlan0", "brcmfmac", AP_ONLY, "sdio")
    assert "<script>" not in parts(bench, tmp_path).form("<script>")


def _new(tmp_path: Path) -> Path:
    (tmp_path / "bare").mkdir()
    return tmp_path / "bare"
