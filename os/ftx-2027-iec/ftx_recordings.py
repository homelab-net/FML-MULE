"""Recordings of the live camera, kept on the MULE that made them (FINAL-SPRINT part 3).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). The Program Owner chose on
2026-12-30 that video recordings are built, and that they are off until the
administrator turns them on. While they are on, each person's turn with the camera
(ftx_video.py) is one recording, kept 30 days on this MULE as the exercise record.

MediaMTX writes the files; ftx_video.py tells it when to start and stop. This module
decides which files make one recording, whether there is room for more, which are old
enough to go, and how the administrator's page shows them. It runs inside
ftx-video.service, whose own user alone can read the files, and ftx_setup.py asks it
over loopback (ftx_video.recordings_state).

Files, in STORE:
  live/<s>-<us>.mp4   what MediaMTX recorded, named by when it began (recordPath)
  turns/<s>-<us>.json one note for each recorded turn: who, began and ended
A file belongs to the latest note that began before it. A note is written before
the person's camera is connected, so a file never begins before its own note.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ftx_clock import EARLIEST_PLAUSIBLE
from ftx_durable import publish_record

CONF = Path("/etc/fml-ftx")
#: Whether recordings are on, in CONF. A replacement host gets it (ftx_replica.py).
FILE = "recordings.json"
#: ftx-video.service has StateDirectory=ftx-video. systemd.exec(5), v257: "If
#: DynamicUser= is used ... the directories are created below ... /var/lib/private
#: ... Symbolic links are created to hide this difference in behaviour."
STORE = Path("/var/lib/ftx-video")
#: Where MediaMTX writes, below STORE: its recordPath's %path, the stream's name.
FILES = "live"
NOTES = "turns"
#: Program Owner, 2026-12-30: "2 GB at most, and never the last 3 GB of the card."
MOST_BYTES = 2 * 10**9
KEEP_FREE_BYTES = 3 * 10**9
#: What one more piece can add before the next check. mediamtx.yml, v1.23.0:
#: recordMaxPartSize, "This prevents RAM exhaustion", is 50M when left out.
PIECE_BYTES = 50 * 10**6
#: Program Owner, 2026-12-18: the record is kept 30 days after the exercise.
KEEP_S = 30 * 86400
#: Takeover note left by ftx_failover.write_takeover on the host that took over.
TAKEOVER = Path("/var/lib/fml-ftx/takeover.json")
NAME = re.compile(r"(\d{10})-(\d{6})")
FILE_NAME = re.compile(r"\d{10}-\d{6}\.mp4")

#: Why recording stopped during a turn, in words for the person and the administrator.
STOPPED = {
    "full": "The recordings fill their 2 GB. Delete some on the recordings page.",
    "card": "The MULE's card has less than 3 GB free.",
    "off": "The administrator turned recordings off.",
    "failed": "The MULE could not start recording.",
}


def is_on(conf: Path) -> bool:
    """Say whether the administrator turned recordings on. Never chosen is off."""
    try:
        return json.loads((conf / FILE).read_text("utf-8")) == {"on": True}
    except (OSError, ValueError):
        return False


def write(conf: Path, on: object) -> None:
    """As root: keep the administrator's choice."""
    if not isinstance(on, bool):
        raise ValueError("not a recordings setting")
    publish_record(conf / FILE, json.dumps({"on": on}) + "\n", public=True)


def stamp(name: str) -> float | None:
    """Return when a file or note named by MediaMTX's %s-%f began, or nothing."""
    found = NAME.fullmatch(name)
    return int(found[1]) + int(found[2]) / 1e6 if found else None


def name_for(when: float) -> str:
    """Name a note as MediaMTX names its files: seconds, then microseconds."""
    whole = int(when)
    # Rounded down, so that a note never names a time after its own turn began.
    return f"{whole:010d}-{min(999999, int((when - whole) * 1e6)):06d}"


@dataclass
class Recording:
    """One person's recorded turn."""

    id: str
    who: str
    began: float
    ended: float | None
    stopped: str = ""
    files: list[tuple[str, int, float]] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        """Return how long the files hold, from when each began to its last write."""
        return sum(
            max(0.0, last - (stamp(n[:-4]) or last)) for n, _, last in self.files
        )

    @property
    def size(self) -> int:
        """Return the bytes on the card."""
        return sum(size for _, size, _ in self.files)

    def as_dict(self, live: str) -> dict[str, Any]:
        """Return what the administrator's page needs."""
        return {
            "id": self.id,
            "who": self.who,
            "began": self.began,
            "seconds": round(self.seconds),
            "size": self.size,
            "state": state(self, live),
            "stopped": self.stopped,
            "files": [name for name, _, _ in self.files],
        }


def state(rec: Recording, live: str) -> str:
    """Say whether a recording runs, ended, or was cut off by the MULE stopping."""
    if rec.id == live:
        return "recording"
    return "recorded" if rec.ended is not None else "cut"


class Store:
    """The recordings on this MULE."""

    def __init__(self, root: Path = STORE) -> None:
        """Use root; nothing is made until a turn is recorded."""
        self.root = root

    @property
    def files(self) -> Path:
        """Return where MediaMTX writes."""
        return self.root / FILES

    @property
    def notes(self) -> Path:
        """Return where the notes are."""
        return self.root / NOTES

    def begin(self, who: str, when: float) -> str:
        """Write the note for a turn about to be recorded, and return its name."""
        self.notes.mkdir(parents=True, exist_ok=True)
        self.files.mkdir(parents=True, exist_ok=True)
        name = name_for(when)
        # Two turns never share a note, even within one microsecond.
        while (self.notes / f"{name}.json").exists():
            when += 1e-6
            name = name_for(when)
        note = {"who": who, "began": when, "ended": None, "stopped": ""}
        publish_record(self.notes / f"{name}.json", json.dumps(note))
        return name

    def close(self, name: str, when: float, stopped: str = "") -> None:
        """Note when a recorded turn ended, or why recording stopped during it."""
        path = self.notes / f"{name}.json"
        try:
            note = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if note.get("ended") is not None:
            return
        publish_record(path, json.dumps({**note, "ended": when, "stopped": stopped}))

    def _notes(self) -> list[Recording]:
        out = []
        for path in self.notes.glob("*.json") if self.notes.is_dir() else ():
            began = stamp(path.stem)
            try:
                note = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                note = {}
            if began is None or not isinstance(note, dict):
                continue
            ended = note.get("ended")
            out.append(
                Recording(
                    path.stem,
                    str(note.get("who") or ""),
                    began,
                    float(ended) if isinstance(ended, int | float) else None,
                    str(note.get("stopped") or ""),
                )
            )
        return sorted(out, key=lambda r: r.began)

    def listing(self) -> list[Recording]:
        """Return the recordings, oldest first, each with its files."""
        recs = self._notes()
        for path in sorted(self.files.glob("*.mp4")) if self.files.is_dir() else ():
            began = stamp(path.stem)
            if began is None:
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            item = (path.name, info.st_size, info.st_mtime)
            owner = next((r for r in reversed(recs) if r.began <= began), None)
            if owner is None:
                # Recorded with no note: shown, so that nothing stays unseen.
                owner = Recording(path.stem, "", began, info.st_mtime)
                recs = sorted([*recs, owner], key=lambda r: r.began)
            owner.files.append(item)
        return recs

    def used(self) -> int:
        """Return the bytes every recording takes."""
        total = 0
        for folder in (self.files, self.notes):
            for path in folder.iterdir() if folder.is_dir() else ():
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
        return total

    def room(self, free: Callable[[Path], int] | None = None) -> str:
        """Return why there is no room for more, as a STOPPED key, or nothing."""
        if self.used() + PIECE_BYTES >= MOST_BYTES:
            return "full"
        where = self.root if self.root.exists() else self.root.parent
        left = (free or (lambda p: shutil.disk_usage(p).free))(where)
        return "card" if left - PIECE_BYTES <= KEEP_FREE_BYTES else ""

    def delete(self, name: str, live: str) -> bool:
        """Delete one recording and its files. The one being recorded stays."""
        if not NAME.fullmatch(name) or name == live:
            return False
        rec = next((r for r in self.listing() if r.id == name), None)
        if rec is None:
            return False
        for file_name, _, _ in rec.files:
            (self.files / file_name).unlink(missing_ok=True)
        (self.notes / f"{name}.json").unlink(missing_ok=True)
        return True

    def prune(self, now: float, live: str) -> list[str]:
        """Delete what is older than KEEP_S, and return their names.

        A clock that reads before EARLIEST_PLAUSIBLE has not been set: nothing goes.
        """
        if now < EARLIEST_PLAUSIBLE:
            return []
        old = [r.id for r in self.listing() if now - r.began > KEEP_S and r.id != live]
        return [name for name in old if self.delete(name, live)]

    def path(self, file_name: str) -> Path | None:
        """Return one recorded file, or nothing for any other name."""
        if not FILE_NAME.fullmatch(file_name):
            return None
        path = self.files / file_name
        return path if path.is_file() else None


# --- words and pages, for the setup page (ftx_setup.py) ---------------------------


def when(began: float) -> str:
    """Return 'Sat Jan 23, 14:32' in the MULE's own time."""
    at = datetime.fromtimestamp(began).astimezone()
    return f"{at:%a %b} {at.day}, {at:%H:%M}"


def minutes(seconds: float) -> str:
    """Return a length in whole minutes, in words."""
    count = round(seconds / 60)
    if count < 1:
        return "under 1 minute"
    return "1 minute" if count == 1 else f"{count} minutes"


def label(item: dict[str, Any]) -> str:
    """Return 'ALPHA, Sat Jan 23, 14:32, 12 minutes, recorded'."""
    said = {
        "recording": "recording now",
        "recorded": "recorded",
        "cut": "recorded, the MULE stopped during it",
    }[str(item["state"])]
    if item.get("stopped") in STOPPED:
        said = "recorded, stopped early"
    who = str(item["who"]) or "Someone"
    return f"{who}, {when(float(item['began']))}, {minutes(item['seconds'])}, {said}"


def took_over(path: Path = TAKEOVER) -> bool:
    """Say whether this MULE took over as the TAK host from another one."""
    return path.is_file()


def card(conf: Path, csrf: str, found: dict[str, Any] | None) -> str:
    """Return the administrator page's switch for recordings."""
    on = is_on(conf)
    stopped = STOPPED.get(str((found or {}).get("room") or ""), "")
    state = "on, stopped: no room" if on and stopped else "on" if on else "off"
    token = f"<input type=hidden name=csrf value={csrf}>"
    count = len((found or {}).get("list") or [])
    told = f"<p class=bad>Recording stopped. {stopped} Live video goes on.</p>"
    return (
        f"<details{' open' if on and stopped else ''}><summary>Recordings: {state}"
        f"</summary>{told if on and stopped else ''}"
        "<p>When on, each time someone shares their camera this MULE records it "
        "until they stop. They are told before they start. Nothing else is recorded: "
        "no sound, and no TAK app's own video.</p>"
        "<p class=hint>Recordings are the exercise record: kept 30 days on this MULE "
        "and then deleted, and never copied to the other MULE. At most 2 GB, and "
        "never the last 3 GB of the card. When there is no room, recording stops and "
        "live video goes on.</p>"
        f"<form method=post action=recordings>{token}"
        f"<button name=recordings value={'off' if on else 'on'}>Turn recordings "
        f"{'off' if on else 'on'}</button></form>"
        f'<a class=go href="recordings">See the recordings ({count})</a></details>'
    )


def page_body(found: dict[str, Any] | None, took: bool, note: str = "") -> str:
    """Return the recordings page: one line for each, to play or download."""
    parts = [f"<p class=note>{html.escape(note)}</p>" if note else ""]
    if took:
        parts.append(
            "<p class=note>This MULE took over as the TAK host. Recordings made "
            "before that stay on the MULE that made them. They are not copied.</p>"
        )
    if found is None:
        parts.append(
            "<p class=bad>The video program did not answer, so the recordings "
            "cannot be listed now. Wait a minute, then open this page again.</p>"
        )
        return "".join(parts)
    if stopped := STOPPED.get(str(found.get("room") or "")):
        parts.append(f"<p class=bad>Recording is stopped. {html.escape(stopped)}</p>")
    items = list(reversed(found.get("list") or []))
    if not items:
        parts.append("<p>There are no recordings on this MULE.</p>")
    for item in items:
        files = [f for f in item.get("files") or [] if FILE_NAME.fullmatch(f)]
        if not files:
            continue
        words = html.escape(label(item))
        first = files[0]
        links = "".join(
            f'<a class=button href="recordings/{f}?download=1" download>Download'
            f"{f' part {n} of {len(files)}' if len(files) > 1 else ''}</a> "
            for n, f in enumerate(files, 1)
        )
        delete = (
            ""
            if item["state"] == "recording"
            else f'<a class=button href="recordings?delete={item["id"]}">Delete</a>'
        )
        parts.append(
            f"<div class=card><h2>{words}</h2>"
            f'<video controls preload=none src="recordings/{first}" '
            f'aria-label="{words}" style="width:100%;height:auto"></video>'
            f"<p>{links}{delete}</p></div>"
        )
    parts.append(
        "<p class=hint>Each MULE keeps the recordings it made, and never copies them. "
        "They are kept 30 days, then deleted. They hold people's faces and places: "
        "download one only to keep the exercise record.</p>"
    )
    return "".join(parts)


def confirm_body(found: dict[str, Any] | None, name: str, csrf: str) -> str | None:
    """Return the question before a recording is deleted, or nothing if it is gone."""
    item = next((i for i in (found or {}).get("list") or [] if i["id"] == name), None)
    if item is None or item["state"] == "recording" or not NAME.fullmatch(name):
        return None
    words = html.escape(label(item))
    return (
        f"<p>Delete <b>{words}</b>? It cannot be brought back.</p>"
        "<form method=post action=recording-delete>"
        f"<input type=hidden name=csrf value={csrf}>"
        f"<input type=hidden name=id value={name}>"
        "<button class=primary name=decision value=confirm>Delete it</button></form>"
        '<p><a href="recordings">Keep it</a></p>'
    )
