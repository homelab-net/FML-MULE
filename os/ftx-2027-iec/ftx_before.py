#!/usr/bin/env python3
"""List what the administrator can turn on, before an exercise (FTX 2027, B-117).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Each optional feature is
off until someone turns it on, and its switch is in the part of the setup page it
belongs to. ``/setup/before`` says in one place which are on, and leads to each
switch. It changes nothing itself. A setting that cannot be read says "Not known".
"""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import NamedTuple

#: Before the name of a part of the setup page, so a link can lead to it.
ANCHOR = "set-"
WORDS = {True: "On", False: "Off", None: "Not known"}
#: The part a link leads to is open when it is reached, so its switch is in view.
OPEN_JS = (
    "<script>(function(){function o(){var e=location.hash.indexOf("
    f"'#{ANCHOR}')===0&&document.getElementById(location.hash.slice(1));"
    "if(!e)return;var d=e.querySelector('details');if(d)d.open=true;"
    "e.scrollIntoView();}addEventListener('hashchange',o);o();})();</script>"
)


class Feature(NamedTuple):
    """One thing the administrator can turn on."""

    title: str
    #: What changes for people while it is on.
    does: str
    #: The part of the setup page that has its switch.
    part: str
    is_on: Callable[[], bool]


def part(name: str, body: str) -> str:
    """Return a part of the setup page that a link can lead to."""
    return f"<div id={ANCHOR}{name}>{body}</div>" if body else ""


def state(feature: Feature) -> bool | None:
    """Return whether it is on, or None when that cannot be read."""
    try:
        return bool(feature.is_on())
    except Exception:  # one setting that cannot be read hides no other
        return None


def body(features: list[Feature]) -> str:
    """Return the list, with a link to each switch."""
    rows = []
    for feature in features:
        now = state(feature)
        mark = "bad" if now is None else "ok" if now else ""
        rows.append(
            f"<a class=choice href='./#{ANCHOR}{feature.part}'><b>"
            f'<span class="dot {mark}"></span>{html.escape(feature.title)}: '
            f"{WORDS[now]}</b><span>{html.escape(feature.does)}</span></a>"
        )
    return (
        "<p>Each of these is your choice, and off is a good answer. Turn on only what "
        "the exercise needs, and try it on one phone first. Tap one to change it.</p>"
        + "".join(rows)
    )
