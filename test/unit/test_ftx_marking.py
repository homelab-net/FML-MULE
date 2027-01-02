"""The optional label across the top of every page (ftx_look.marking)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TRACK = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_look  # noqa: E402
import ftx_render  # noqa: E402
import ftx_setup  # noqa: E402

BAND = "<p class=marking>EXERCISE</p>"


def test_every_page_has_it_when_set_and_none_when_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf = tmp_path / "deployment.yml"
    monkeypatch.setattr(ftx_look, "DEPLOYMENT", conf)
    assert "class=marking" not in ftx_setup.page("T", "b").decode()  # no file yet
    conf.write_text("name: Lab\n")
    assert "class=marking" not in ftx_setup.page("T", "b").decode()
    conf.write_text("name: Lab\nmarking: EXERCISE\n")
    assert f"<body>{BAND}" in ftx_setup.page("T", "b").decode()
    conf.write_text("marking: '<i>x'\n")
    assert "&lt;i&gt;x" in ftx_setup.page("T", "b").decode()


@pytest.mark.parametrize("text", ["", "[", "- a", "marking"])
def test_a_broken_settings_file_costs_no_page(tmp_path: Path, text: str) -> None:
    (tmp_path / "d.yml").write_text(text)
    assert ftx_look.marking(tmp_path / "d.yml") == ""


def test_every_page_template_has_a_place_for_it() -> None:
    pages = [p for p in (TRACK / "templates").glob("*.html")]
    assert len(pages) == 5  # portal, join, away, browser check, what you can do
    for p in pages:
        assert "<body>\n${marking}<header" in p.read_text(encoding="utf-8"), p.name


def test_the_setup_page_offers_it_and_leaves_it_off() -> None:
    plain = ftx_setup.host_config("Lab", "LAB", "correct horse battery")[0]
    assert "marking" not in plain
    marked = ftx_setup.host_config(
        "Lab", "LAB", "correct horse battery", marking=ftx_look.EXERCISE
    )[0]
    assert marked["marking"] == "EXERCISE"


@pytest.mark.parametrize("bad", ["two\nlines", "x" * 41, 5])
def test_an_unusable_label_is_refused_before_install(bad: object) -> None:
    deployment = yaml.safe_load((TRACK / "examples/deployment.yml").read_text())
    node = yaml.safe_load((TRACK / "examples/nodes/mule-a.yml").read_text())
    with pytest.raises(ftx_render.DeploymentError, match="marking"):
        ftx_render.check({**deployment, "marking": bad}, node, ROOT)
