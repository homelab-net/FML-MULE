"""Tests for os/ftx-2027-iec/ftx_ap_wpa3.py: WPA3 for phones where it works."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_ap_wpa3 as wpa3  # noqa: E402
import ftx_render as render  # noqa: E402

SAE = "\tDevice supports SAE with AUTHENTICATE command\n"
CMAC = "\t\t* CMAC (00-0f-ac:6)\n"


@pytest.fixture
def conf(tmp_path: Path) -> Path:
    """Return what the node's own settings give hostapd."""
    path = tmp_path / "hostapd.conf"
    path.write_text(f"interface=wlan0\n{render.wifi_security('a password')}\n")
    path.chmod(0o600)
    return path


def radio(about: str) -> wpa3.Run:
    return lambda args: "\twiphy 3\n" if args[0] == "dev" else about


def test_a_radio_that_can_offers_both_with_one_password(
    conf: Path, tmp_path: Path
) -> None:
    said = wpa3.choose(conf, tmp_path / "failed", lambda _n: True)
    text = conf.read_text()
    assert "wpa_key_mgmt=WPA-PSK SAE\n" in text and said.startswith("WPA3")
    # Optional for WPA2 phones, required for WPA3 ones.
    assert "ieee80211w=1\nsae_require_mfp=1\n" in text
    assert text.count("a password") == 1 and "wpa=2\n" in text
    assert conf.stat().st_mode & 0o777 == 0o600


def test_only_a_radio_that_can_host_it_counts() -> None:
    good = radio(SAE + CMAC)
    assert wpa3.can("wlan0", good, lambda _n: "mt76x2u")
    assert not wpa3.can("wlan0", good, lambda _n: "brcmfmac")  # says so, cannot
    assert not wpa3.can("wlan0", radio(SAE), lambda _n: "mt76x2u")
    assert not wpa3.can("wlan0", radio(CMAC), lambda _n: "mt76x2u")
    assert not wpa3.can("wlan0", lambda _a: "", lambda _n: "mt76x2u")


def test_anything_else_stays_wpa2_and_never_opens(conf: Path, tmp_path: Path) -> None:
    before, failed = conf.read_text(), tmp_path / "failed"
    assert wpa3.choose(conf, failed, lambda _n: False).startswith("WPA2")

    def broken(_name: str) -> bool:
        raise subprocess.CalledProcessError(1, "iw")

    with pytest.raises(subprocess.CalledProcessError):
        wpa3.choose(conf, failed, broken)
    assert conf.read_text() == before


def test_an_access_point_that_fails_with_wpa3_comes_back_with_wpa2(
    conf: Path, tmp_path: Path
) -> None:
    failed, plain = tmp_path / "failed", conf.read_text()
    wpa3.ended("exit-code", conf, failed)
    assert not failed.exists()  # WPA2 failed: nothing to do with WPA3
    wpa3.choose(conf, failed, lambda _n: True)
    wpa3.ended("success", conf, failed)
    assert not failed.exists()
    wpa3.ended("exit-code", conf, failed)
    conf.write_text(plain)
    assert "did not run" in wpa3.choose(conf, failed, lambda _n: True)
    assert conf.read_text() == plain


def test_the_open_setup_wifi_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "hostapd.conf"
    path.write_text(f"interface=wlan0\n{render.wifi_security('')}\n")
    before = path.read_text()
    assert wpa3.choose(path, tmp_path / "f", lambda _n: True).startswith("open")
    assert path.read_text() == before


def test_the_unit_runs_the_copy_and_starts_whatever_the_check_does() -> None:
    unit = (TRACK / "templates/units/ftx-hostapd.service").read_text()
    lines = [x for x in unit.splitlines() if x.startswith("Exec")]
    copy, check = lines[1], lines[2]
    assert copy.endswith(f"/etc/hostapd/ftx.conf {wpa3.CONF}")
    assert re.match(r"ExecStartPre=-.*ftx_ap_wpa3.py$", check)
    assert lines[3] == f"ExecStart=/usr/sbin/hostapd {wpa3.CONF}"


@pytest.mark.parametrize("name", ["mesh-wifi.conf", "mesh-halow.conf"])
def test_the_links_between_nodes_are_wpa3_only(name: str) -> None:
    text = (TRACK / "templates" / name).read_text()
    assert re.search(r"^\s*key_mgmt=SAE$", text, re.M)
    assert re.search(r"^\s*ieee80211w=2$", text, re.M)
