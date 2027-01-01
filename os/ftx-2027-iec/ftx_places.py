"""Install, copy and list the places ftx_points.py downloads (TBR-DATA-01).

A download becomes one set: a folder holding a KML file for each kind, the
package of markers an iPhone takes for each, the places.zip an Android phone
takes, the page that lists them, and set.json. The folder is written whole,
then the link ``current`` is moved to it, so a power cut leaves either the old
set or the new one and never a mix of two areas.

The setup page's service, user ftx-setup, downloads (Fetch) and asks for the
install; ftx_setup.py apply, as root, does it (install). An access node copies
the host's set (sync), over the Wi-Fi mesh, HaLow or a cable (FML-ADR-092).
"""

from __future__ import annotations

import hashlib
import html
import http
import io
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.error
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from pathlib import Path
from typing import Any

import ftx_look
import ftx_points
import ftx_start_points
from ftx_durable import publish_bytes, sync_directory

#: Where the sets are, under what nginx serves as the node page.
FOLDER = Path("/var/lib/fml-ftx/www/points")
#: The link to the set in use.
CURRENT = "current"
#: What a set holds, for this node's pages and the nodes that copy it.
LIST = "set.json"
PACKAGE = "places.zip"
#: The most a set's KML may be in all. All 25 kinds came to 26 MB for the densest
#: area tried (TBR-DATA-01 evidence, 2026-12-22).
MAX_BYTES = 32 << 20
#: The package keeps one ID, so ATAK takes a new download as the same package.
PACKAGE_UID = "8f1f5a52-6a0c-4f0e-9d3a-5b0c7e1d2027"
#: How long a marker lasts from its download, so none fades in an exercise.
MARKER_LIFE = timedelta(days=365)
#: How long a finished download waits for other root steps, such as a map
#: install that is hashing every store, before it says it was not installed.
WAIT_S = 3600.0
WAIT_STEP_S = 2.0
#: Why the last copy of the places waited, for a person to read (staging).
WAITING = "places-waiting.txt"

OK, NONE, FAILED = "ok", "none", "failed"
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


class PlacesError(ValueError):
    """A request or a host's list that may not be installed."""


def read_set(folder: Path = FOLDER) -> dict[str, Any] | None:
    """Return the installed set's list, or None if there is none to read."""
    try:
        listed = json.loads((folder / CURRENT / LIST).read_text("utf-8"))
        return listed if isinstance(listed["layers"], list) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


# --- the setup page's download ---------------------------------------------------


class Fetch:
    """One background download of the ticked kinds."""

    def __init__(
        self,
        kinds: list[str],
        box: ftx_points.Box,
        request: Callable[[dict[str, Any]], None],
        waiting: Callable[[], bool],
        gather: Callable[..., Any] = ftx_points.gather,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up; start() runs it. waiting() is whether a root step is queued."""
        self.kinds, self.request, self.waiting = kinds, request, waiting
        # Rounded so the same square asked for twice compares equal.
        self.box = tuple(round(v, 5) for v in box)
        self.gather, self.sleep = gather, sleep
        #: Told apart from any other request, so the page knows it was this one.
        self.asked = str(time.time_ns())
        self.state: dict[str, Any] = {"running": False, "now": "", "error": ""}

    def start(self) -> None:
        """Run in a background thread."""
        self.state["running"] = True
        threading.Thread(target=self.run, daemon=True).start()

    def run(self) -> None:
        """Download every kind, then ask root to install what came."""
        try:
            found, failed = self.gather(
                self.kinds,
                self.box,
                progress=lambda title: self.state.update(now=title),
            )
            self.state["now"] = "waiting to be installed"
            self._ask(self._request(found, failed))
        except Exception as e:
            self.state["error"] = f"The places were not downloaded: {e}"
        finally:
            self.state["running"] = False

    def _request(self, found: dict, failed: dict) -> dict[str, Any]:
        day = time.strftime("%Y-%m-%d", time.gmtime())
        area = ftx_points.area_label(self.box)
        layers, files = [], {}
        for ident in self.kinds:
            second_best = ident in failed and ident in found
            if ident in failed and not second_best:
                layers.append({"id": ident, "state": FAILED, "why": failed[ident]})
                continue
            places = found[ident]
            entry = {"id": ident, "state": OK if places else NONE}
            entry |= {"count": len(places), "day": day}
            layers.append(
                entry
                | ({"second_best": True, "why": failed[ident]} if second_best else {})
            )
            if places:
                kind = ftx_points.BY_ID[ident]
                files[ident] = ftx_points.kml(kind, places, day, area, second_best)
        size = sum(len(text.encode()) for text in files.values())
        if size > MAX_BYTES:
            raise PlacesError(
                f"they came to {size / 2**20:.0f} MB and {MAX_BYTES >> 20} MB is "
                "the most. Tick fewer kinds."
            )
        body = {"asked": self.asked, "area": list(self.box), "layers": layers}
        return {"places": body | {"files": files}}

    def _ask(self, req: dict[str, Any]) -> None:
        """Wait for a quiet moment, so an account block is never held up."""
        waited = 0.0
        while self.waiting():
            if waited >= WAIT_S:
                raise PlacesError("another setup action never finished. Try again.")
            self.sleep(WAIT_STEP_S)
            waited += WAIT_STEP_S
        self.request(req)


# --- the root step ---------------------------------------------------------------


def _entry(raw: object, files: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """Return one kind's checked entry and file, taking nothing else from raw."""
    if not isinstance(raw, dict):
        raise PlacesError("a kind of place in the request is not one of ours")
    kind = ftx_points.BY_ID.get(raw.get("id"))
    if kind is None or raw.get("state") not in (OK, NONE, FAILED):
        raise PlacesError("a kind of place in the request is not one of ours")
    entry: dict[str, Any] = {"id": kind.ident, "state": raw["state"]}
    if raw.get("second_best") is True:
        entry["second_best"] = True
    if raw["state"] == FAILED or "second_best" in entry:
        entry["why"] = str(raw.get("why") or "no reason given")[:200]
    count, day = raw.get("count", 0), raw.get("day", "")
    if type(count) is not int or count < 0 or not isinstance(day, str):
        raise PlacesError(f"{kind.ident}: the count or the day is not one")
    text = files.get(kind.ident)
    if (raw["state"] == OK) != isinstance(text, str) and raw["state"] != FAILED:
        raise PlacesError(f"{kind.ident}: its file and its state do not agree")
    if raw["state"] != FAILED or text is not None:
        if not _DAY.fullmatch(day):
            raise PlacesError(f"{kind.ident}: the count or the day is not one")
        entry |= {"count": count, "day": day}
    data = text.encode("utf-8") if isinstance(text, str) else b""
    if data:
        # What is handed to every phone is at least KML.
        if not ET.fromstring(data).tag.endswith("}kml"):  # noqa: S314 (size-capped)
            raise PlacesError(f"{kind.ident}: not KML")
        entry |= _named(kind, data)
    return entry, data


def _named(kind: ftx_points.Layer, data: bytes) -> dict[str, str]:
    digest = hashlib.sha256(data).hexdigest()
    return {"file": ftx_points.file_name(kind), "sha256": digest}


def install(
    req: dict[str, Any], folder: Path = FOLDER, clock: Callable[[], float] = time.time
) -> dict[str, Any]:
    """As root: make the asked-for set the one in use, and return its list.

    A kind that failed to download keeps the copy already here, with that
    copy's date, when it is of the same square. So does one that is second best
    (ftx_points.gather), when the copy here is not. A set copied from the host
    ("made" in the request) is taken only when it is newer than the one here:
    after a takeover the new host may hold an older one, or none.
    """
    area, files = req.get("area"), req.get("files")
    if (
        not isinstance(area, list)
        or [type(v) in (int, float) for v in area] != [True] * 4
        or not isinstance(files, dict)
        or not isinstance(req.get("layers"), list)
    ):
        raise PlacesError("the request is not a set of places")
    if sum(len(t) for t in files.values() if isinstance(t, str)) > MAX_BYTES:
        raise PlacesError("the places are too large")
    old = read_set(folder)
    made_before = int(old["made"]) if old else 0
    made = req.get("made")
    if made is None:
        made = max(int(clock()), made_before + 1)
    elif type(made) is not int or made < 0:
        raise PlacesError("the set has no time")
    elif old and made <= made_before:
        return old
    entries = []
    for raw in req["layers"]:
        entry, data = _entry(raw, files)
        # A set from the host is taken as it is: the host made this choice.
        second_best = "second_best" in entry and "made" not in req
        if old and (second_best or (entry["state"] == FAILED and not data)):
            entry, data = _older(entry, data, old, area, folder)
        entries.append((entry, data))
    listed = {
        "made": made,
        "asked": str(req.get("asked", "")),
        "area": area,
        "layers": [entry for entry, _ in entries],
        "notes": _notes(req, old),
    }
    _publish(listed, entries, folder)
    return listed


def _notes(req: dict[str, Any], old: dict[str, Any] | None) -> bool:
    """Whether ATAK and WinTAK get places with notes (set_notes).

    A set from the host, or the administrator's switch, says so itself; a new
    download keeps what was chosen. Anything but true is off.
    """
    if "notes" in req or "made" in req:
        return req.get("notes") is True
    return bool(old and old.get("notes") is True)


def set_notes(
    on: bool, folder: Path = FOLDER, clock: Callable[[], float] = time.time
) -> dict[str, Any]:
    """As root: offer ATAK and WinTAK one package of markers for each kind, or not.

    Places with notes are off until the administrator turns them on (Program
    Owner, 2026-12-30). The set is written again as a newer one, so the other
    nodes copy the choice with it (sync). Its files do not change.
    """
    old = read_set(folder)
    if old is None:
        raise PlacesError("there are no places on this MULE yet")
    files = {}
    for e in old["layers"]:
        if "file" in e:
            text = (folder / CURRENT / e["file"]).read_text("utf-8")
            files[e["id"]] = text
    req = {key: old[key] for key in ("asked", "area", "layers")}
    return install(req | {"files": files, "notes": on is True}, folder, clock)


def _older(
    entry: dict[str, Any], data: bytes, old: dict[str, Any], area: list, folder: Path
) -> tuple[dict[str, Any], bytes]:
    """Return the copy already here, if it is this square's and no worse."""
    had = next((e for e in old["layers"] if e["id"] == entry["id"]), {})
    if old.get("area") != area or (data and "second_best" in had):
        return entry, data
    name = ftx_points.file_name(ftx_points.BY_ID[entry["id"]])
    try:
        here = (folder / CURRENT / name).read_bytes()
    except OSError:
        return entry, data
    # A copy that no longer matches its own list is not one to hand on.
    if hashlib.sha256(here).hexdigest() != had.get("sha256") or "day" not in had:
        return entry, data
    keep = ("count", "day", "file", "sha256", "second_best")
    kept = {k: had[k] for k in keep if k in had}
    return {"id": entry["id"], "state": FAILED, "why": entry["why"]} | kept, here


def refresh(folder: Path = FOLDER) -> bool:
    """Write the page of the set in use again if this version words it differently.

    It is written when places arrive, so an update alone left the old steps on it.
    """
    listed, at = read_set(folder), folder / CURRENT / "index.html"
    if listed is None:
        return False
    text = page(listed).encode("utf-8")
    if at.exists() and at.read_bytes() == text:
        return False
    publish_bytes(at, text, public=True)
    return True


def _publish(
    listed: dict[str, Any], entries: list[tuple[dict[str, Any], bytes]], folder: Path
) -> None:
    """Write the set's folder whole, move ``current`` to it, drop the others."""
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o755)
    new = folder / str(listed["made"])
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    new.chmod(0o755)
    files = {e["file"]: data for e, data in entries if data}
    for name, data in files.items():
        publish_bytes(new / name, data, public=True)
    for entry, data in entries:
        if data:
            kind = ftx_points.BY_ID[entry["id"]]
            made = markers(kind, data, entry["day"])
            publish_bytes(new / marker_name(kind), made, public=True)
    if files:
        publish_bytes(new / PACKAGE, package(files), public=True)
    publish_bytes(new / "index.html", page(listed).encode("utf-8"), public=True)
    text = json.dumps(listed, indent=1)
    publish_bytes(new / LIST, text.encode("utf-8"), public=True)
    sync_directory(folder)
    link = folder / (CURRENT + ".new")
    link.unlink(missing_ok=True)
    link.symlink_to(new.name)
    os.replace(link, folder / CURRENT)
    sync_directory(folder)
    for other in folder.iterdir():
        if other.is_dir() and not other.is_symlink() and other != new:
            shutil.rmtree(other, ignore_errors=True)


def package(files: dict[str, bytes]) -> bytes:
    """Return the ATAK data package holding every kind, one file each.

    ATAK reads MANIFEST/manifest.xml and imports each file it lists. Nothing
    here connects or signs in: that stays in the person's own connection file,
    so a bad layer cannot stop anyone joining.
    """
    root = ET.Element("MissionPackageManifest", version="2")
    settings = ET.SubElement(root, "Configuration")
    ET.SubElement(settings, "Parameter", name="uid", value=PACKAGE_UID)
    ET.SubElement(settings, "Parameter", name="name", value="MULE places")
    contents = ET.SubElement(root, "Contents")
    for name in sorted(files):
        ET.SubElement(contents, "Content", ignore="false", zipEntry=name)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("MANIFEST/manifest.xml", ET.tostring(root, "unicode"))
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    return out.getvalue()


def marker_name(kind: ftx_points.Layer) -> str:
    """Return the name of a kind's package of markers."""
    return Path(ftx_points.file_name(kind)).with_suffix(".zip").name


def markers(kind: ftx_points.Layer, kml: bytes, day: str) -> bytes:
    """Return one kind as a data package of TAK markers, for iTAK.

    iTAK gives each package under Layers, Packages its own switch, and did not
    show KML put inside one (docs/evidence/TBR-DATA-01/, 2026-12-21 and -22). An
    ID is the same in every download, so a place taken again is the same marker.
    """
    space = "{http://www.opengis.net/kml/2.2}"
    # KML orders a colour alpha, blue, green, red; TAK wants a signed ARGB number.
    a, b, g, r = bytes.fromhex(kind.colour)
    colour = str(int.from_bytes(bytes((a, r, g, b)), "big", signed=True))
    start = datetime.combine(date.fromisoformat(day), day_time(), UTC)
    root = ET.Element("MissionPackageManifest", version="2")
    settings = ET.SubElement(root, "Configuration")
    uid = str(uuid.uuid5(uuid.UUID(PACKAGE_UID), kind.ident))
    ET.SubElement(settings, "Parameter", name="uid", value=uid)
    title = f"{kind.tier} {kind.title}"
    ET.SubElement(settings, "Parameter", name="name", value=title)
    contents = ET.SubElement(root, "Contents")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        doc = ET.fromstring(kml)  # noqa: S314 (size-capped)
        for mark in doc.iter(f"{space}Placemark"):
            about = mark.findtext(f"{space}description") or ""
            where = mark.findtext(f"{space}Point/{space}coordinates") or ""
            lon, lat = where.split(",")[:2]
            # The last line is the place's own ID (ftx_points.kml).
            own = str(uuid.uuid5(uuid.UUID(uid), about.rsplit("\n", 1)[-1]))
            point = {
                "uid": own,
                "label": mark.findtext(f"{space}name") or "Unnamed",
                "note": about,
                "lat": lat,
                "lon": lon,
                "colour": colour,
            }
            event, _ = ftx_start_points.spot(point, start, start + MARKER_LIFE)
            entry = f"{own}/{own}.cot"
            z.writestr(entry, ET.tostring(event, "utf-8", xml_declaration=True))
            item = ET.SubElement(contents, "Content", ignore="false", zipEntry=entry)
            ET.SubElement(item, "Parameter", name="uid", value=own)
        z.writestr("MANIFEST/manifest.xml", ET.tostring(root, "unicode"))
    return out.getvalue()


# --- what people read ------------------------------------------------------------


def line(entry: dict[str, Any]) -> str:
    """Say in words what a kind's download came to."""
    if entry["state"] == NONE:
        return "none listed in this area"
    if entry["state"] == OK:
        told = f"{entry['count']:,} on {entry['day']}"
        return (
            f"{told}, a usual list did not answer" if entry.get("second_best") else told
        )
    if "file" in entry:
        return f"the last download failed; {entry['count']:,} kept from {entry['day']}"
    return "did not download; none here"


def _all_in_one() -> str:
    """Say how ATAK takes every kind in one file, as KML layers (the default)."""
    return (
        "<details><summary>Android, ATAK</summary><ol>"
        f'<li><a href="{PACKAGE}">Download all places</a>, one file. '
        "If Chrome says it cannot be downloaded securely, tap <b>Keep</b>.</li>"
        "<li>In Chrome, tap the three dots, then <b>Downloads</b>. Beside "
        f"<b>{PACKAGE}</b>, tap the three dots, <b>Share</b>, then <b>ATAK</b>.</li>"
        "<li>Show or hide each kind in the overlay list.</li></ol></details>"
    )


def _with_notes(takes: str) -> str:
    """Say how ATAK and WinTAK take one package of markers for each kind.

    The same packages as iTAK's (markers()), so a place is a point a person can
    add a note to. Only once the administrator turns places with notes on.
    """
    return (
        "<details><summary>Android, ATAK</summary><ol>"
        "<li>Tap a kind below. If Chrome says it cannot be downloaded securely, "
        "tap <b>Keep</b>.</li>"
        "<li>In Chrome, tap the three dots, then <b>Downloads</b>. Beside the "
        "file, tap the three dots, <b>Share</b>, then <b>ATAK</b>.</li>"
        "<li>Repeat for each kind you need. Each kind is a package of its own.</li>"
        f"</ol>{takes}</details>"
        "<details><summary>Windows, WinTAK</summary><ol>"
        "<li>Download a kind below.</li>"
        "<li>In WinTAK open the menu, <b>Import Manager</b>, <b>Import Files</b>, "
        "and pick the file.</li>"
        "<li>Repeat for each kind you need. Each kind is a package of its own.</li>"
        f"</ol>{takes}</details>"
    )


def page(listed: dict[str, Any]) -> str:
    """Return the page a phone takes the places from: how first, then what."""
    by_id, takes, about = ftx_points.BY_ID, "", ""
    for tier, words in ftx_points.TIERS.items():
        here = [e for e in listed["layers"] if by_id[e["id"]].tier == tier]
        rows = ""
        for e in here:
            kind = by_id[e["id"]]
            title = html.escape(kind.title)
            told = ftx_points.note(kind, bool(e.get("second_best")))
            about += f"<li><b>{title}</b>: {html.escape(line(e))}. {html.escape(told)}"
            about += "</li>"
            if "file" in e:
                _, b, g, r = bytes.fromhex(kind.colour)
                rows += (
                    f'<a class=get href="{marker_name(kind)}">'
                    f"<i style='background:rgb({r},{g},{b})'></i>"
                    f"<span>{title}</span><small>{e['count']:,}</small></a>"
                )
        if rows:
            takes += f"<h3>{words}</h3>{rows}"
    how = (
        "<p>Do this on this Wi-Fi, before you go out. After that they need no "
        "network.</p>"
        "<details><summary>iPhone, iTAK</summary><ol>"
        "<li>In Safari, tap a kind below. It saves to Files, Downloads.</li>"
        "<li>In iTAK open <b>Layers</b>, the plus sign, <b>Add Mission Package</b>, "
        "<b>Local Device</b>, and pick the file.</li>"
        "<li>Repeat for each kind you need. Each is one import, so take a few.</li>"
        "<li>Show or hide each under <b>Layers</b>, <b>Packages</b>.</li></ol>"
        f"{takes}</details>"
        + (_with_notes(takes) if listed.get("notes") is True else _all_in_one())
        + "<details><summary>Good to know</summary><ul>"
        "<li>On an iPhone a green circle with a number is several places close "
        "together. Tap it to list them, or zoom in.</li>"
        "<li>Tap a place for its address and where it was listed.</li>"
        "<li>A note you add to a place is on your phone only, unless you send it. "
        "Write it down before you import that kind again: it may be lost.</li>"
        "<li>If the area has changed, first delete the old places in the app. This "
        "page cannot.</li></ul></details>"
        if takes
        else "<p>There are no places to download.</p>"
    )
    area = html.escape(ftx_points.area_label(tuple(listed["area"])))
    return ftx_look.document(
        "Places",
        f"<h1>Places</h1><p>Area centred on {area}.</p>"
        "<p class='note act'><b>Real places from public lists. Any of them may be "
        f"closed, moved or wrong.</b></p><section class=card>{how}"
        f"<details><summary>What is here, and from when</summary><ul>{about}</ul>"
        "</details></section>",
        link="<a href=/index.html>Back</a>",
    )


# --- copying the host's set ------------------------------------------------------


def sync(
    base: str,
    request: Callable[[dict[str, Any]], None],
    opener: Callable[..., Any],
    check: Callable[[], None],
    folder: Path = FOLDER,
) -> bool:
    """Ask for the host's set when it is newer than this node's; True if so.

    check() raises unless the route to the host is known: places may use any
    of them (FML-ADR-092). A host with no set changes nothing here.
    """
    at = f"{base}/points/{CURRENT}"
    try:
        with opener(f"{at}/{LIST}") as r:
            listed = json.loads(r.read(MAX_BYTES))
    except urllib.error.HTTPError as e:
        if e.code == http.HTTPStatus.NOT_FOUND:
            return False
        raise
    here = read_set(folder)
    if here and listed["made"] <= here["made"]:
        return False
    check()
    files, room = {}, MAX_BYTES
    for e in listed["layers"]:
        kind = ftx_points.BY_ID.get(e["id"])
        if kind is None or "file" not in e:
            continue
        # The name is ours, not the host's, so it can only be a layer's.
        with opener(f"{at}/{ftx_points.file_name(kind)}") as r:
            data = r.read(room + 1)
        room -= len(data)
        if room < 0:
            raise PlacesError("the host's places are too large")
        if hashlib.sha256(data).hexdigest() != e["sha256"]:
            raise PlacesError(f"{kind.ident} did not match the host's checksum")
        files[kind.ident] = data.decode("utf-8")
    known = [e for e in listed["layers"] if e["id"] in ftx_points.BY_ID]
    request({"places": listed | {"layers": known, "files": files}})
    return True


def main(argv: list[str]) -> int:
    """Rewrite the places page after an update (install.sh)."""
    if argv != ["refresh"]:
        print("usage: ftx_places.py refresh", file=sys.stderr)
        return 2
    if refresh():
        print("places page updated")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
