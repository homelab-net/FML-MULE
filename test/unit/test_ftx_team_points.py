"""Tests for sharing an edited team point without a Send (ftx_team_points.py, BB-82).

BeautifulSoup is not among the test packages, so Tag below does the few things the
module asks of it. The real one is used in test/ftx-2027-iec/lab_smoke.py.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[2]
OS = ROOT / "os" / "ftx-2027-iec"


def _load(name: str, path: Path) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


tp = _load("ftx_team_points", OS / "ftx_team_points.py")
patch = _load("patch_ots_position_tp", OS / "patch-ots-position.py")


class Tag:
    """One element, or the document when made from text."""

    def __init__(self, raw: str | ET.Element, root: object = None) -> None:
        """Parse a document, or wrap one of its elements."""
        if isinstance(raw, str):
            self.e = ET.Element("document")
            self.e.append(ET.fromstring(raw))  # noqa: S314
            self.root = self.e
        else:
            assert isinstance(root, ET.Element)
            self.e, self.root = raw, root

    @property
    def attrs(self) -> dict[str, str]:
        """Return its attributes."""
        return self.e.attrib

    @property
    def name(self) -> str:
        """Return its tag."""
        return self.e.tag

    @property
    def parent(self) -> Tag:
        """Return the element round it."""
        return next(Tag(p, self.root) for p in self.root.iter() if self.e in list(p))

    def find_all(self, name: str | bool) -> list[Tag]:
        """Return every one of that name inside it."""
        inner = [x for x in self.e.iter() if x is not self.e]
        return [Tag(x, self.root) for x in inner if name is True or x.tag == name]

    def find(self, name: str | bool) -> Tag | None:
        """Return the first of that name inside it."""
        return next(iter(self.find_all(name)), None)

    def get_text(self) -> str:
        """Return the text in it."""
        return "".join(self.e.itertext())

    def decompose(self) -> None:
        """Take it out."""
        self.parent.e.remove(self.e)

    def append(self, other: Tag) -> None:
        """Put another in it."""
        self.e.append(other.e)

    def new_tag(self, name: str) -> Tag:
        """Make one for this document."""
        return Tag(ET.Element(name), self.root)

    def __str__(self) -> str:
        """Return the event as text."""
        return ET.tostring(self.e[0]).decode()


ME = "PHONE-1"
OWN = f'<marti><dest uid="{ME}"/></marti>'


def xml(
    note: str = "second",
    dest: str = OWN,
    kind: str = "b-m-p-s-m",
    uid: str = "place-1",
    lat: str = "38.02",
    extra: str = "",
) -> str:
    return (
        f'<event uid="{uid}" type="{kind}" how="h-g-i-g-o" time="t{note}">'
        f'<point lat="{lat}" lon="-97.98"/><detail><contact callsign="TEST"/>'
        f"<remarks>{note}</remarks>{extra}{dest}</detail></event>"
    )


@pytest.fixture
def share(monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: ANN401
    """Share an event for a point that is in the team's mission."""

    def run(
        text: str,
        before: str | None = None,
        team: bool = True,
        sender: str | None = ME,
    ) -> tuple[bool, str]:
        monkeypatch.setattr(tp, "in_team_mission", lambda _s, _uid: team)
        monkeypatch.setattr(tp, "last_shared", lambda _s, _uid: before)
        soup = Tag(text)
        did = tp.share_edit(soup, soup.find("event"), sender, None)
        return did, str(soup)

    return run


def test_an_edit_of_a_team_point_becomes_one_for_everyone(share: Any) -> None:  # noqa: ANN401
    did, out = share(xml(), before=xml("first", dest=""))
    assert did and "<dest" not in out and "<marti" not in out
    assert "<remarks>second</remarks>" in out and "<ftx_auto" in out


def test_the_first_version_in_the_mission_is_shared_too(share: Any) -> None:  # noqa: ANN401
    assert share(xml())[0]


@pytest.mark.parametrize(
    "text",
    [
        xml(dest=""),  # an ordinary Send is for everyone already
        xml(dest='<marti><dest uid="PHONE-2"/></marti>'),
        xml(dest='<marti><dest callsign="BRAVO"/></marti>'),
        xml(dest=f'<marti><dest uid="{ME}"/><dest uid="PHONE-2"/></marti>'),
        xml(dest=f'<marti><dest uid="{ME}" mission="Other"/></marti>'),
        xml(kind="b-t-f"),
        xml(kind="b-m-p-s-p-loc"),
        xml(kind="t-x-d-d"),
        xml(uid=ME, kind="a-f-G-U-C"),
        xml(kind="a-f-G-U-C", extra="<takv/>"),
    ],
)
def test_anything_else_is_left_as_it_came(share: Any, text: str) -> None:  # noqa: ANN401
    did, out = share(text)
    assert not did and out == str(Tag(text))


def test_a_place_outside_the_team_mission_stays_private(share: Any) -> None:  # noqa: ANN401
    did, out = share(xml(), team=False)
    assert not did and out == str(Tag(xml()))
    assert not share(xml(), sender=None)[0]


def test_the_servers_own_points_keep_their_mark(share: Any) -> None:  # noqa: ANN401
    """The mark keeps the starting points off LoRa (ftx_start_points.py)."""
    text = xml(dest="", extra="<ftx_auto made='5'/>")
    assert share(text, sender=None) == (False, str(Tag(text)))


def test_a_version_that_says_nothing_new_is_not_shared_again(share: Any) -> None:  # noqa: ANN401
    """A phone may send back what it received, with new times and its own tags."""
    before = xml("second", dest="", extra="<ftx_auto/>")
    did, out = share(xml("second", extra="<ftx_auto/><creator uid='x'/>"), before)
    assert not did and "<dest" in out
    assert share(xml("second", lat="38.03"), before)[0]
    # A changed height is a change; one that is not known is not.
    high = xml("second").replace('lon="-97.98"', 'lon="-97.98" hae="200.0"')
    assert share(high, before)[0]
    assert not share(high.replace("200.0", "9999999.0"), before)[0]


def test_a_tag_that_came_back_does_not_turn_a_send_into_an_edit(share: Any) -> None:  # noqa: ANN401
    did, out = share(xml(dest="", extra="<ftx_auto/>"))
    assert not did and "ftx_auto" not in out


PARSER = (
    "class CoTController:\n    def on_message(self, soup, event, uid):\n"
    "        try:\n            if event:\n" + patch.EDIT_ANCHOR + "                "
    "return cot_pk\n        finally:\n            pass\n"
)


def test_the_parser_looks_before_it_stores() -> None:
    out = patch.patch_edits(PARSER)
    compile(out, "parser", "exec")
    assert out.index("share_edit(soup, event, uid") < out.index("self.insert_cot(")
    assert patch.patch_edits(out) == out
    with pytest.raises(ValueError):
        patch.patch_edits("class CoTController: pass\n")


MISSIONS = (
    "def verify_itak_certificate():\n    mission_role = (1,)\n"
    + patch.ROLE_OLD
    + "):\n    return True\n\n\n"
    "def delete(role, db=None, mission_name=None):\n    if True:\n"
    + (patch.REFUSED_OLD + "            return role\n") * 5
    + "    if True:\n"
    + patch.DELETE_OLD
)


def test_itak_can_take_a_place_out_of_a_mission() -> None:
    out = patch.patch_missions(MISSIONS)
    names: dict[str, Any] = {"flask": type("F", (), {"Response": bytes})}
    exec(compile(out, "missions", "exec"), names)  # noqa: S102
    assert names["verify_itak_certificate"]() == 1
    refused = ("not yours", 403)
    assert names["delete"](refused) == refused
    # A mission still tied to its group could not be deleted (virtual host).
    assert out.index("query(GroupMission)") < out.index("session.delete(mission)")
    assert patch.patch_missions(out) == out
    # A node that holds only an earlier build of this patch gets the rest.
    part = out.replace(patch.DELETE_NEW, patch.DELETE_OLD)
    assert patch.patch_missions(part) == out
    with pytest.raises(ValueError):
        patch.patch_missions("x = 1\n")


def test_the_installer_puts_the_module_beside_the_server() -> None:
    install = (OS / "install.sh").read_text()
    assert install.index("ftx_team_points.py") < install.index(
        'python" "$HERE/patch-ots-position.py"'
    )
