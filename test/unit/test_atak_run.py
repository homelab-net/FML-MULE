"""The two-phone ATAK check reads a screen and a person's file correctly."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "ftx-2027-iec"))

import atak_run

SCREEN = """<?xml version='1.0' encoding='UTF-8'?><hierarchy rotation="1">
<node text="join-aa.zip" class="android.widget.TextView" bounds="[900,400][1300,440]"/>
<node text="" class="android.widget.CheckBox" bounds="[1420,300][1468,348]"/>
<node text="" class="android.widget.CheckBox" bounds="[1420,412][1468,460]"/>
<node content-desc="Done" class="android.widget.Button" bounds="[10,20][30,60]"/>
</hierarchy>"""


def package(settings: str) -> bytes:
    def packed(name: str, data: bytes | str) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(name, data)
        return out.getvalue()

    return packed("ab/ann.zip", packed("cd/preference.pref", settings))


def test_a_button_is_found_by_its_words_or_its_description() -> None:
    seen = atak_run.texts(SCREEN)
    assert ("Done", (20, 40), "Button") in seen
    assert ("join-aa.zip", (1100, 420), "TextView") in seen


def test_the_box_ticked_is_the_one_on_the_file_s_line() -> None:
    seen = atak_run.texts(SCREEN)
    assert atak_run.box_beside(seen, "join-aa.zip") == (1444, 436)
    with pytest.raises(atak_run.RunError):
        atak_run.box_beside(seen, "other.zip")


def test_a_file_that_does_not_name_its_person_fails_the_check() -> None:
    named = '<preferences><preference><entry key="locationCallsign">ann</entry>'
    assert atak_run.person(package(named + "</preference></preferences>")) == "ann"
    with pytest.raises(atak_run.RunError, match="BB-98"):
        atak_run.person(package("<preferences/>"))


@pytest.mark.parametrize("wifi", ["inet 10.0.2.16/24\nasked", ""])
def test_no_phone_starts_atak_while_it_may_share_a_wifi_with_the_other(
    wifi: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Over that Wi-Fi ATAK talks phone to phone, and the check passed with the
    # server cut off (2026-12-26).
    monkeypatch.setattr(atak_run.time, "sleep", lambda _s: None)
    settings = '<preferences><preference><entry key="locationCallsign">ann</entry>'
    file = tmp_path / "ann.zip"
    file.write_bytes(package(settings + "</preference></preferences>"))
    ran: list[str] = []

    def adb(self: atak_run.Phone, *args: str) -> str:
        ran.append(" ".join(args))
        if "wm size" in ran[-1]:
            return atak_run.SIZE
        # However often it is asked: an address, or a phone that says nothing.
        return wifi if "wlan0" in ran[-1] else "Success"

    monkeypatch.setattr(atak_run.Phone, "adb", adb)
    with pytest.raises(atak_run.RunError, match="Wi-Fi"):
        atak_run.Phone("emulator-5554", file).install(Path("atak.apk"))
    assert "shell svc wifi disable" in ran
    assert not any("am start" in line for line in ran)


def test_a_message_sent_while_the_other_phone_reconnects_is_sent_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Talker:
        callsign = "ann"

        def __init__(self) -> None:
            self.said: list[str] = []

        def say(self, words: str) -> None:
            self.said.append(words)

    phone, heard_from = Talker(), 2

    def appears(_other: object, words: str, _seconds: float) -> float:
        if phone.said.index(words) + 1 < heard_from:
            raise atak_run.RunError("not seen")
        return 0.0

    monkeypatch.setattr(atak_run, "appears", appears)
    assert atak_run.talk(phone, phone) == heard_from
    assert len(set(phone.said)) == heard_from  # a new message each time
    heard_from, phone.said = 9, []
    with pytest.raises(atak_run.RunError, match="none"):
        atak_run.talk(phone, phone)
