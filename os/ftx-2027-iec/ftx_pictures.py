"""Small drawings of the taps that words alone do not get people through (BB-99).

Our own line drawings of where to tap, not pictures of the apps, which belong to
others and change. Each is decoration beside a step that says the same in words, so
a screen reader skips it.
"""

from __future__ import annotations


def _phone(inside: str) -> str:
    """Return the top half of a phone with something in it to tap."""
    return (
        '<svg class=pic viewBox="0 0 200 96" aria-hidden=true>'
        '<path class=edge d="M10 96V16A12 12 0 0 1 22 4h156a12 12 0 0 1 12 12v80"/>'
        f"{inside}</svg>"
    )


def _dots(x: int, y: int) -> str:
    """Return the three dots of a menu, with the ring that says tap here."""
    dots = "".join(f"<circle class=ink cx={x} cy={y + d} r=2.2 />" for d in (-7, 0, 7))
    return f"{dots}<circle class=tap cx={x} cy={y} r=14 />"


def _words(x: int, y: int, text: str, kind: str = "") -> str:
    """Return a label from the phone's screen."""
    return f'<text class="{kind}" x={x} y={y}>{text}</text>'


#: Chrome's menu, then Downloads in it.
MENU = _phone(
    "<rect class=field x=22 y=14 width=130 height=20 rx=10 />"
    + _dots(172, 24)
    + "<rect class=sheet x=84 y=44 width=98 height=44 rx=6 />"
    + _words(96, 71, "Downloads", "strong")
)
#: The downloaded file, and the dots beside it.
FILE = _phone(
    _words(24, 28, "Downloads")
    + "<rect class=sheet x=20 y=40 width=160 height=44 rx=8 />"
    + '<path class=file d="M32 50h12l6 6v20H32z"/>'
    + _words(60, 67, "tak-android", "strong")
    + _dots(166, 62)
)
#: The share sheet, with ATAK in it.
SHARE = _phone(
    _words(24, 28, "Share")
    + "".join(f"<circle class=field cx={x} cy=56 r=13 />" for x in (42, 82, 162))
    + "<circle class=chosen cx=122 cy=56 r=13 /><circle class=tap cx=122 cy=56 r=18 />"
    + _words(105, 88, "ATAK", "strong")
)
