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
