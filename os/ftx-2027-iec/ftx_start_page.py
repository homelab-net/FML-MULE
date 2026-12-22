"""The setup page's Starting points step (FTX experimental).

The administrator ticks places the node already has, or drops their own points on
the map, under one name, and shares them. Nothing reaches a phone before **Share**:
until then the choice is a draft, kept while the page's service runs. It can be
skipped, and opened again at any time to change what was shared.

ftx_start_points.py checks, keeps and shares the list; ftx_setup.py serves this page.
"""

from __future__ import annotations

import html
import math
import re
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ftx_places
import ftx_points
import ftx_start_points as start

#: Places on one page of the list.
PER_PAGE = 25
DEFAULT_NAME = "Starting points"
#: How near the map opens: about 100 miles across.
MAP_ZOOM = 9
KML = "{http://www.opengis.net/kml/2.2}"


def place_uid(kind: str, own: str) -> str:
    """Return the ID ftx_places.markers gives this place, so it stays one dot."""
    return str(uuid.uuid5(uuid.uuid5(uuid.UUID(ftx_places.PACKAGE_UID), kind), own))


def places_of(kind: str, folder: Path) -> list[dict[str, Any]]:
    """Return a kind's places on this node as starting points, by name."""
    layer = ftx_points.BY_ID.get(kind)
    if layer is None:
        raise start.ListError("That kind of place is not one of ours.")
    try:
        name = folder / ftx_places.CURRENT / ftx_points.file_name(layer)
        root = ET.fromstring(name.read_bytes())  # noqa: S314 (our own file)
    except (OSError, ET.ParseError):
        raise start.ListError(f"{layer.title}: not on this node.") from None
    a, b, g, r = bytes.fromhex(layer.colour)
    colour = str(int.from_bytes(bytes((a, r, g, b)), "big", signed=True))
    out = []
    for mark in root.iter(f"{KML}Placemark"):
        about = mark.findtext(f"{KML}description") or ""
        lon, lat = (mark.findtext(f"{KML}Point/{KML}coordinates") or "").split(",")[:2]
        label = " ".join((mark.findtext(f"{KML}name") or "Unnamed").split())
        point = {
            "uid": place_uid(kind, about.rsplit("\n", 1)[-1]),
            "label": label[: start.NAME_MAX],
            "note": about[: start.NOTE_MAX],
            "lat": float(lat),
            "lon": float(lon),
            "colour": colour,
        }
        out.append(point)
    return sorted(out, key=lambda p: p["label"].casefold())


def found(places: list[dict[str, Any]], words: str) -> list[dict[str, Any]]:
    """Return the places whose name or details hold every word."""
    wanted = words.casefold().split()
    return [
        p
        for p in places
        if all(w in f"{p['label']}\n{p['note']}".casefold() for w in wanted)
    ]


def bare(point: dict[str, Any]) -> dict[str, Any]:
    """Return a point without the number of its save."""
    return {k: v for k, v in point.items() if k != "made"}


class StartPage:
    """The draft list, and the page that edits and shares it."""

    def __init__(
        self,
        places: Path,
        position: Callable[[str], tuple[float, float]],
        map_html: str,
        path: Path = start.LIST,
    ) -> None:
        """Remember where the places and the list are, and how to read a position."""
        self.places, self.position, self.map_html = places, position, map_html
        self.path = path
        #: The points chosen, or None while they are the ones shared.
        self.draft: list[dict[str, Any]] | None = None

    def shared(self) -> dict[str, Any]:
        """Return the list in use; an empty one when it cannot be read."""
        try:
            return start.read(self.path)
        except (OSError, ValueError):
            return {**start.EMPTY}

    def points(self) -> list[dict[str, Any]]:
        """Return the points chosen so far."""
        if self.draft is not None:
            return self.draft
        return [bare(p) for p in self.shared()["points"]]

    # --- what the buttons do ---

    def act(self, form: dict[str, str]) -> str:
        """Do what one button asks, and say what happened."""
        actions = {
            "add": self._add,
            "drop": self._drop,
            "remove": self._remove,
            "share": self._share,
            "undo": self._undo,
        }
        action = actions.get(form.get("do", ""))
        if action is None:
            raise start.ListError("That button is not one of ours.")
        return action(form)

    def _put(self, new: list[dict[str, Any]]) -> None:
        """Add points to the draft, in place of any with the same ID."""
        ids = {p["uid"] for p in new}
        points = [*(p for p in self.points() if p["uid"] not in ids), *new]
        if len(points) > start.MOST:
            raise start.ListError(
                f"At most {start.MOST} points. That would make {len(points)}."
            )
        self.draft = points

    def _add(self, form: dict[str, str]) -> str:
        ticked = {v for k, v in form.items() if k.startswith("tick")}
        if not ticked:
            raise start.ListError("Tick at least one place.")
        listed = places_of(form.get("kind", ""), self.places)
        new = [start.checked(p) for p in listed if p["uid"] in ticked]
        self._put(new)
        return f"Added {len(new)}. Nobody has them until you share the list."

    def _drop(self, form: dict[str, str]) -> str:
        lat, lon = self.position(form.get("position", ""))
        point = {
            "uid": str(uuid.uuid4()),
            "label": form.get("label", ""),
            "note": form.get("note", "").replace("\r\n", "\n"),
            "lat": lat,
            "lon": lon,
        }
        self._put([start.checked(point)])
        return "Added. Nobody has it until you share the list."

    def _remove(self, form: dict[str, str]) -> str:
        self.draft = [p for p in self.points() if p["uid"] != form.get("uid")]
        return "Taken off the list. Phones that have it keep it until you share."

    def _undo(self, form: dict[str, str]) -> str:
        self.draft = None
        return "Back to the list as it was last shared."

    def _share(self, form: dict[str, str]) -> str:
        points = self.points()
        start.share(form.get("name", ""), points, path=self.path)
        self.draft = None
        if not points:
            return "The list is empty now. Its points are being taken off phones."
        return f"Sharing {len(points)} points with every phone."

    # --- the page ---

    def summary(self) -> str:
        """Return what the home page says, with the way in."""
        listed = self.shared()
        count = len(listed["points"])
        now = (
            f"{html.escape(listed['name'])}: {count} shared with every phone."
            if count
            else "None yet. You can skip this and come back."
        )
        waiting = "<p><b>Changes not shared yet.</b></p>" if self._changed() else ""
        return (
            f"<h2>Starting points</h2><p>{now}</p>{waiting}"
            "<p><a class=button href=start-points>Choose starting points</a></p>"
        )

    def _changed(self) -> bool:
        had = [bare(p) for p in self.shared()["points"]]
        return self.draft is not None and self.draft != had

    def body(self, csrf: str, query: dict[str, str], note: str = "") -> str:
        """Return the page: what is chosen, the two ways to add, and Share."""
        token = f"<input type=hidden name=csrf value={csrf}>"
        cards = (
            self._places_html(token, query),
            self._own_html(token),
            self._list_html(token),
        )
        intro = (
            "<p class=sub>Points every phone gets, now and when it joins. People "
            "can add their own and change these later.</p>"
        )
        return (
            f"{note}{intro}"
            + "".join(f"<div class=card>{c}</div>" for c in cards)
            + "<p><a href=./>Back</a></p>"
        )

    def _places_html(self, token: str, query: dict[str, str]) -> str:
        listed = ftx_places.read_set(self.places)
        kinds = [e["id"] for e in (listed or {}).get("layers", []) if "file" in e]
        title = "<h2>1. Add from places</h2>"
        if not kinds:
            return (
                f"{title}<p>No places on this node. Add a map area on the setup page "
                "to get them, or add your own points below.</p>"
            )
        kind = query.get("kind", "")
        words = query.get("find", "")[:80]
        options = "".join(
            f"<option value={k}{' selected' if k == kind else ''}>"
            f"{html.escape(ftx_points.BY_ID[k].title)}</option>"
            for k in kinds
        )
        search = (
            f"{title}<form method=get action=start-points>"
            f"<label>Kind<select name=kind>{options}</select></label>"
            f"<label>Name or address<input name=find value="
            f'"{html.escape(words)}" autocomplete=off></label>'
            "<button>Show</button></form>"
        )
        if kind not in kinds:
            return search
        try:
            matches = found(places_of(kind, self.places), words)
        except start.ListError as e:
            return f"{search}<p class=bad>{html.escape(str(e))}</p>"
        return search + self._matches_html(token, kind, words, matches, query)

    def _matches_html(
        self,
        token: str,
        kind: str,
        words: str,
        matches: list[dict[str, Any]],
        query: dict[str, str],
    ) -> str:
        if not matches:
            return "<p>No place matches.</p>"
        last = math.ceil(len(matches) / PER_PAGE)
        asked = query.get("page", "1")
        at = min(max(int(asked) if re.fullmatch(r"\d{1,6}", asked) else 1, 1), last)
        first = (at - 1) * PER_PAGE
        chosen = {p["uid"] for p in self.points()}
        rows = "".join(
            f"<label class=tick><input type=checkbox name=tick{n} value={p['uid']}"
            f"{' checked disabled' if p['uid'] in chosen else ''}>"
            f"<span>{html.escape(p['label'])}"
            f"<br><span class=hint>{html.escape(p['note'].split(chr(10))[0])}"
            "</span></span></label>"
            for n, p in enumerate(matches[first : first + PER_PAGE])
        )

        def turn(page: int, text: str) -> str:
            link = urllib.parse.urlencode({"kind": kind, "find": words, "page": page})
            return f'<a class=button href="start-points?{html.escape(link)}">{text}</a>'

        turns = " ".join(
            [
                *([turn(at - 1, "Earlier")] if at > 1 else []),
                *([turn(at + 1, "More")] if at < last else []),
            ]
        )
        return (
            f"<p>{len(matches)} places, page {at} of {last}</p>"
            "<form method=post action=start-points>"
            f"{token}<input type=hidden name=do value=add>"
            f"<input type=hidden name=kind value={kind}>"
            f'<input type=hidden name=find value="{html.escape(words)}">'
            f"<input type=hidden name=page value={at}>"
            f"{rows}<button class=primary>Add the ticked places</button></form>"
            f"<p>{turns}</p>"
        )

    def _own_html(self, token: str) -> str:
        return (
            "<h2>2. Add your own</h2>"
            f"{self._map()}<form method=post action=start-points>{token}"
            "<input type=hidden name=do value=drop>"
            "<label>Where: tap the map, or type latitude and longitude or MGRS"
            "<input name=position required autocomplete=off></label>"
            f"<label>Label<input name=label required maxlength={start.NAME_MAX} "
            "autocomplete=off></label>"
            f"<label>Note<textarea name=note rows=3 maxlength={start.NOTE_MAX}>"
            "</textarea></label><button class=primary>Add this point</button></form>"
        )

    def _map(self) -> str:
        """Return the tap map, open at the points or the places if there are any."""
        points = self.points()
        listed = ftx_places.read_set(self.places)
        if points:
            lat, lon = points[-1]["lat"], points[-1]["lon"]
        elif listed:
            west, south, east, north = listed["area"]
            lat, lon = (south + north) / 2, (west + east) / 2
        else:
            return self.map_html
        n = 1 << MAP_ZOOM
        x = int((lon + 180) / 360 * n) % n
        flat = math.asinh(math.tan(math.radians(max(-85.0, min(85.0, lat)))))
        y = int((1 - flat / math.pi) / 2 * n)
        return self.map_html.replace(
            "var z=4,cx=3,cy=6;", f"var z={MAP_ZOOM},cx={x},cy={y};"
        )

    def _list_html(self, token: str) -> str:
        listed, points = self.shared(), self.points()
        had = {p["uid"]: bare(p) for p in listed["points"]}
        rows = "".join(
            f"<div class=row><span>{html.escape(p['label'])}<br><span class=hint>"
            f"{'Shared' if had.get(p['uid']) == p else 'Not shared yet'}</span></span>"
            f"<form method=post action=start-points>{token}"
            "<input type=hidden name=do value=remove>"
            f"<input type=hidden name=uid value={p['uid']}>"
            "<button>Remove</button></form></div>"
            for p in points
        )
        gone = len(set(had) - {p["uid"] for p in points})
        off = (
            f"<p><b>{gone} will be taken off every phone.</b></p>"
            if gone and self._changed()
            else ""
        )
        title = f"<h2>3. Check and share ({len(points)} of {start.MOST})</h2>"
        if not points and not gone:
            return f"{title}<p>Nothing chosen yet.</p>"
        undo = (
            f"<form method=post action=start-points>{token}"
            "<input type=hidden name=do value=undo>"
            "<button>Undo my changes</button></form>"
            if self._changed()
            else ""
        )
        name = html.escape(listed["name"] or DEFAULT_NAME)
        return (
            f"{title}{rows}{off}<form method=post action=start-points>{token}"
            "<input type=hidden name=do value=share>"
            f'<label>Name of this list<input name=name value="{name}" required '
            f"maxlength={start.NAME_MAX}></label>"
            "<button class=primary>Share with every phone</button></form>"
            f"{undo}<p class=hint>Phones connected now get them within seconds. "
            "Anyone who joins later gets them too. They do not go over LoRa.</p>"
        )
