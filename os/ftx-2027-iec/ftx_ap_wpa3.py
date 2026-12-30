"""Give the phones' Wi-Fi WPA3 where this node's radio can (FTX experimental).

The Program Owner, 2026-12-29: "We should make the mule AP and the mesh WPA3 wherever
possible". The links between nodes already are (templates/mesh-wifi.conf and
mesh-halow.conf: SAE, with management frames protected).

hostapd is given WPA2 and WPA3 together, on one name and one password: a phone that
knows WPA3 uses it, and one that does not still joins. A Raspberry Pi's own radio
cannot: its driver leaves WPA3 to the radio's firmware, and on a Pi 4B with firmware
7.45.265 ``iw phy`` lists no such support for an access point (bench, 2026-12-29).

ftx-hostapd.service copies /etc/hostapd/ftx.conf to CONF and runs ``choose`` on the copy
before every start. If this fails, or an access point with WPA3 does not run
(``ended``), the copy stays as it was: WPA2, never open and never off.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ftx_ap import replace_file  # noqa: E402

#: What hostapd reads. The unit's RuntimeDirectory, so a restart starts clean.
CONF = Path("/run/ftx-ap/hostapd.conf")
#: WPA3 was tried and the access point did not run: WPA2 until the node restarts.
FAILED = Path("/run/ftx-ap/wpa3-failed")
SYS_NET = Path("/sys/class/net")
IW = "/usr/sbin/iw"
IW_TIMEOUT_S = 10.0
#: Drivers that say they can do SAE and mean it only for joining somebody else's
#: network. As an access point they need NL80211_EXT_FEATURE_SAE_OFFLOAD_AP and a
#: hostapd that uses it, which Debian 13's 2.10 does not.
JOIN_ONLY = ("brcmfmac",)
WPA2 = "wpa_key_mgmt=WPA-PSK"
#: hostapd.conf: ieee80211w "1 = optional", sae_require_mfp "Require MFP for all
#: associations using SAE", and sae_pwe "2 = both hunting-and-pecking loop and
#: hash-to-element enabled". SAE takes wpa_passphrase when no sae_password is set.
BOTH = "wpa_key_mgmt=WPA-PSK SAE\nieee80211w=1\nsae_require_mfp=1\nsae_pwe=2"
Run = Callable[[list[str]], str]


def iw(args: list[str]) -> str:
    """Ask iw; an error is the caller's, and means WPA2."""
    return subprocess.run(  # noqa: S603
        [IW, *args], capture_output=True, text=True, check=True, timeout=IW_TIMEOUT_S
    ).stdout


def driver(name: str, sys_net: Path = SYS_NET) -> str:
    """Return the driver bound to an interface, or nothing."""
    link = sys_net / name / "device" / "driver"
    return link.resolve().name if link.exists() else ""


def can(name: str, run: Run = iw, find: Callable[[str], str] = driver) -> bool:
    """Whether this radio can host a WPA3 network."""
    if find(name) in JOIN_ONLY:
        return False
    found = re.search(r"^\s*wiphy (\d+)$", run(["dev", name, "info"]), re.M)
    if not found:
        return False
    about = run(["phy", f"phy{found[1]}", "info"])
    # CMAC protects management frames, which WPA3 does not do without.
    return "Device supports SAE with AUTHENTICATE command" in about and (
        "CMAC (00-0f-ac:6)" in about
    )


def choose(
    conf: Path = CONF, failed: Path = FAILED, able: Callable[[str], bool] = can
) -> str:
    """Add WPA3 to hostapd's copy where it works; return what phones get."""
    text = conf.read_text("utf-8")
    name = re.search(r"^interface=(\S+)$", text, re.M)
    if not re.search(rf"^{WPA2}$", text, re.M):
        return "open, no password set yet"
    if failed.exists():
        return "WPA2: WPA3 did not run on this radio"
    if name is None or not able(name[1]):
        return "WPA2: this radio cannot host WPA3"
    replace_file(conf, re.sub(rf"^{WPA2}$", BOTH, text, flags=re.M))
    return "WPA3, and WPA2 for older phones"


def ended(result: str, conf: Path = CONF, failed: Path = FAILED) -> None:
    """After hostapd stops: if it failed with WPA3, use WPA2 the next time.

    systemd.exec(5), $SERVICE_RESULT: "success" is "the service ran successfully and
    exited cleanly"; "Only used for ... ExecStop= and ExecStopPost=".
    """
    if result != "success" and conf.exists() and BOTH in conf.read_text("utf-8"):
        failed.touch()


if __name__ == "__main__":
    if sys.argv[1:] == ["ended"]:
        ended(os.environ.get("SERVICE_RESULT", ""))
    else:
        print(f"Wi-Fi for phones: {choose()}")
