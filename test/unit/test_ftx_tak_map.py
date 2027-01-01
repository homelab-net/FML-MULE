"""Tests for the "TAK-style map" switch and the browser map's own name (B-111).

The switch is the administrator's, off by default, and only the browser map reads it
(patch-ots-map.mjs). ATAK, iTAK, WinTAK, TAK Aware and TAKX are not changed by it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_browser_position as position  # noqa: E402
import ftx_replica  # noqa: E402
import ftx_setup as su  # noqa: E402


def test_the_switch_is_off_until_the_administrator_turns_it_on(tmp_path: Path) -> None:
    path = tmp_path / position.TAK_MAP_FILE
    assert position.tak_map_on(path) is False  # never chosen
    for text in ("", "nonsense", '{"on": "yes"}', '{"on": true, "x": 1}', "true"):
        path.write_text(text, "utf-8")
        assert position.tak_map_on(path) is False, text
    su.write_tak_map(tmp_path, True)
    assert position.tak_map_on(path) is True
    su.write_tak_map(tmp_path, False)
    assert position.tak_map_on(path) is False


def test_root_keeps_only_a_true_or_false(tmp_path: Path) -> None:
    for wrong in ("on", 1, None, {"on": True}):
        with pytest.raises(ValueError):
            su.write_tak_map(tmp_path, wrong)
    assert not (tmp_path / position.TAK_MAP_FILE).exists()


def test_the_server_reads_the_same_file_the_setup_page_writes() -> None:
    assert position.TAK_MAP == Path("/etc/fml-ftx") / position.TAK_MAP_FILE
    assert su.TAK_MAP_FILE == position.TAK_MAP_FILE


def test_a_replacement_host_gets_the_switch() -> None:
    assert position.TAK_MAP_FILE in ftx_replica.CONF_FILES


def test_the_access_answer_is_unchanged_while_the_switch_is_off() -> None:
    off = position.access_reply(["send"], False, "ALPHA (web)")
    assert off == {"actions": ["send"], "tak_map": False}
    on = position.access_reply(["send"], True, "ALPHA (web)")
    assert on == {"actions": ["send"], "tak_map": True, "callsign": "ALPHA (web)"}


def test_the_own_name_is_the_one_everyone_else_sees() -> None:
    assert position.own_callsign("ALPHA", None) == "ALPHA (web)"
    identity = ("fml-web-1", "ALPHA (web)")
    assert position.own_callsign("other", identity) == "ALPHA (web)"


def test_the_access_route_reads_the_switch_and_the_name_only_when_on() -> None:
    text = (FTX / "ftx_browser_position.py").read_text("utf-8")
    after = text.split('"/api/ftx/browser/access"', 1)[1]
    route = after.split("@blueprint.route", 1)[0]
    assert "tak_map = tak_map_on()" in route
    assert "if tak_map" in route and "own_callsign(" in route
    assert "jsonify(access_reply(actions, tak_map, callsign))" in route
    # The live-video "who" answer still goes only to nginx.
    who = text.split('"/api/ftx/browser/who"', 1)[1].split("@blueprint.route", 1)[0]
    assert "jsonify" not in who


def _wizard(tmp_path: Path, asked: list[dict]) -> su.Wizard:
    from test_ftx_setup import _wizard as wizard

    conf = tmp_path / "conf"
    conf.mkdir()
    return wizard(tmp_path, conf, asked.append)


def test_the_switch_is_on_the_administrators_page_and_root_keeps_it(
    tmp_path: Path,
) -> None:
    asked: list[dict] = []
    wiz = _wizard(tmp_path, asked)
    page = wiz._radios_html("tok")
    assert "TAK-style map: off" in page and "Turn the TAK-style map on" in page
    assert "ATAK, iTAK, WinTAK, TAK Aware and TAKX" in page
    assert "on" in wiz.tak_map({"tak_map": "on"})
    assert "not changed" in wiz.tak_map({"tak_map": "maybe"})
    assert asked == [{"tak_map": True}]
    staging = tmp_path / "state" / "staging"
    conf = tmp_path / "conf"
    where = ["--state", str(tmp_path / "state"), "--conf", str(conf)]
    su.request_apply(staging)({"tak_map": True})
    assert su.main(["apply", *where]) == 0
    assert position.tak_map_on(conf / position.TAK_MAP_FILE)
    assert "TAK-style map: on" in wiz._radios_html("tok")
    su.request_apply(staging)({"tak_map": "yes"})
    assert su.main(["apply", *where]) == 1
    assert position.tak_map_on(conf / position.TAK_MAP_FILE)
    su.request_apply(staging)({"tak_map": False})
    assert su.main(["apply", *where]) == 0
    assert json.loads((conf / position.TAK_MAP_FILE).read_text("utf-8")) == {
        "on": False
    }


def test_the_setup_page_posts_the_switch() -> None:
    text = (FTX / "ftx_setup.py").read_text("utf-8")
    assert 'if action == "tak-map":' in text
