"""Tests for the shared look (os/ftx-2027-iec/ftx_look.py, ftx_pictures.py)."""

import re
import sys
from pathlib import Path

import pytest

FTX = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_go  # noqa: E402
import ftx_join  # noqa: E402
import ftx_look  # noqa: E402
import ftx_person  # noqa: E402
import ftx_pictures  # noqa: E402

TEMPLATES = FTX / "templates"


def test_a_page_escapes_its_title_and_fetches_nothing() -> None:
    page = ftx_look.document("<b>Winter</b>", "<h1>Hi</h1>", with_menu=False)
    assert "<title>&lt;b&gt;Winter&lt;/b&gt;</title>" in page
    assert not re.search(r"(src|href)=|url\(|@import", page)


def test_the_menu_button_stays_on_one_line() -> None:
    """Beside a link back, a phone showed it as "Men" and "u"."""
    assert ".menu summary{white-space:nowrap;" in ftx_look.document("Hi", "")


def test_every_page_has_the_menu_once_the_mule_is_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Program Owner, 2027-01-01: a way on by hand when a page sends nobody on."""
    monkeypatch.setattr(ftx_look, "SETUP_MODE", tmp_path / "setup-mode")
    page = ftx_look.document("Hi", "")
    for to, name in ftx_look.MENU:
        assert f'<a href="{to}">{name}</a>' in page
        assert to.startswith("/")  # on the address the person came by
    assert "<summary>Menu</summary>" in page and "<script" not in page
    # A phone's own sign-in window cannot open the https pages, and during the first
    # setup every address leads to setup.
    assert "<nav" not in ftx_look.document("Hi", "", with_menu=False)
    (tmp_path / "setup-mode").touch()
    assert "<nav" not in ftx_look.document("Hi", "")
    for name in ("join.html", "away.html", "do.html", "portal-index.html"):
        assert "${menu}</header>" in (TEMPLATES / name).read_text("utf-8")


def test_the_signal_line_says_each_stop_aloud() -> None:
    """Colour alone tells a colour-blind person or a screen reader nothing."""
    line = ftx_look.trail("done", "stop", "")
    assert '<li class="done">This Wi-Fi<b>: done</b>' in line
    assert "TAK app<b>: not working</b>" in line
    assert "On the map<b>: not yet</b>" in line
    with pytest.raises(ValueError, match="shorter"):
        ftx_look.trail("done", "now")


@pytest.mark.parametrize(
    "name",
    ["join.html", "away.html", "do.html", "portal-index.html", "browser-check.html"],
)
def test_every_page_from_a_template_has_the_shared_look(name: str) -> None:
    text = (TEMPLATES / name).read_text("utf-8")
    assert "<style>${style}</style>" in text and "${brand}" in text
    assert text.count("<style>") == 1 and " style=" not in text


def test_the_style_has_nothing_the_template_filler_would_read() -> None:
    assert "$" not in ftx_look.STYLE + ftx_look.BRAND


def test_a_screen_reader_skips_the_drawings() -> None:
    for drawing in (ftx_pictures.MENU, ftx_pictures.FILE, ftx_pictures.SHARE):
        assert "aria-hidden=true" in drawing and "href" not in drawing


def test_the_card_has_the_steps_for_both_phones_and_the_safety_line() -> None:
    card = ftx_join.invite("FTX", "pass word 12", "ABCDEFGH", "ftx.lan", lambda _: "")
    assert "does <b>not</b> replace your radio or 911" in card
    # The buttons the card names are the ones the pages have.
    page = ftx_person.steps("tok", "ann", "Android") + ftx_go.STAY
    for button in ("Get ATAK ready", "Connect ATAK", "Keep this Wi-Fi"):
        assert f"<b>{button}</b>" in card and f">{button}</a>" in page


def test_a_password_in_a_table_stays_on_one_line() -> None:
    """Broken over two lines it is read, and typed, with a space in it."""
    assert re.search(r"td code\{white-space:nowrap\}", ftx_look.STYLE)


def test_the_browser_map_uses_the_same_colours() -> None:
    css = (Path(ftx_look.__file__).parent / "ftx-participant.css").read_text()
    for theme in (0, 1):
        look = ftx_look.STYLE.split("prefers-color-scheme:dark")[theme]
        page = css.split("prefers-color-scheme: dark")[theme]
        names = re.findall(r"--(\w+): (#[0-9a-f]+)", page)
        assert len(names) >= 8
        for name, colour in names:
            assert f"--{name}:{colour}" in look, (name, colour)


def test_what_you_can_do_starts_with_help_and_promises_nothing() -> None:
    text = (TEMPLATES / "do.html").read_text("utf-8")
    assert text.index('id="help"') < text.index("Talk to people")
    assert text.index("Use your voice radio first") < text.index("In ATAK")
    for part in ("Nothing here calls 911", "not a promise of", "Save this page now"):
        assert part in text
    # Nobody has pressed iTAK's emergency button on a real iPhone yet (V-list).
    assert "not yet confirmed on a real iPhone" in text
