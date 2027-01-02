"""What the administrator can turn on, in one list (ftx_before.py, B-117)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
import ftx_before as before  # noqa: E402
import ftx_setup as su  # noqa: E402


@pytest.fixture
def wiz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> su.Wizard:
    """Return a setup service with a node's settings and the video program."""
    monkeypatch.setattr(su.ftx_video, "installed", lambda: True)
    conf = tmp_path / "conf"
    su.write_conf(conf, *su.host_config("Winter FTX", "EX-WIFI", "a-long-admin-pw"))
    monkeypatch.setattr(su, "list_users", lambda *_a: [])
    (tmp_path / "maps").mkdir()
    (tmp_path / "setup").mkdir()
    return su.Wizard(
        su.Gate(lambda _pw: True),
        None,
        tmp_path / "setup" / "staging",
        tmp_path / "maps",
        conf=conf,
        admin_password=lambda: "right",
        api=lambda: None,
        online=lambda: False,
        request=lambda _req: None,
    )


def rows(wiz: su.Wizard) -> dict[str, str]:
    """Return what the page says of each feature."""
    text = wiz.before_page().decode()
    return dict(re.findall(r"</span>([^<:]+): ([^<]+)</b>", text))


def test_everything_is_off_until_it_is_turned_on(wiz: su.Wizard) -> None:
    """Nobody chose anything yet."""
    told = rows(wiz)
    assert len(told) == 9
    assert set(told.values()) == {"Off"}


def test_what_is_on_says_on(wiz: su.Wizard) -> None:
    """Each row reads the switch itself, not a copy of it."""
    assert wiz.conf
    wiz.sign_up.turn_on()
    (wiz.conf / su.TAK_MAP_FILE).write_text(json.dumps({"on": True}))
    (wiz.conf / su.ftx_voice.FILE).write_text(json.dumps({"on": True}))
    (wiz.conf / su.ftx_wan.SHARE).touch()
    on = {title for title, now in rows(wiz).items() if now == "On"}
    assert on == {
        "Joining with a code",
        "TAK-style map",
        "Voice in the browser",
        "Internet for phones",
    }


def test_every_row_leads_to_a_switch_on_the_setup_page(wiz: su.Wizard) -> None:
    """A link that leads nowhere leaves the administrator looking for it."""
    home = wiz.home("token").decode()
    links = set(re.findall(r"href='\./#([a-z-]+)'", wiz.before_page().decode()))
    assert len(links) == 8  # voice has two rows and one switch
    assert {name for name in links if f"<div id={name}>" not in home} == set()
    assert "href=before" in home


def test_a_setting_that_cannot_be_read_is_not_called_off() -> None:
    """One broken setting says so, and hides no other."""

    def broken() -> bool:
        raise OSError("card")

    told = before.body(
        [
            before.Feature("A", "a", "a", broken),
            before.Feature("B", "b", "b", lambda: True),
        ]
    )
    assert "A: Not known" in told
    assert "B: On" in told


def test_video_that_is_not_installed_is_never_on(
    wiz: su.Wizard, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An update without its program left the choice behind."""
    assert wiz.conf
    (wiz.conf / su.ftx_video.FILE).write_text(json.dumps({"on": True}))
    monkeypatch.setattr(su.ftx_video, "installed", lambda: False)
    assert rows(wiz)["Live video"] == "Off"
    assert "Recordings" not in rows(wiz)
