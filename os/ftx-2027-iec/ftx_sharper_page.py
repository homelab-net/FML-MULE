"""The setup page's part for sharper pictures (ftx_sharper.py, FTX experimental).

It starts by itself once a map download is in use, so the administrator chooses it
once, with the area. It can also be started later for the map already here, and goes
on by itself after a restart.
"""

from __future__ import annotations

import html
import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ftx_places
import ftx_sharper
import ftx_start_points

#: How often it looks whether the maps and the places are in use yet.
LOOK_S = 5.0


class SharperPage:
    """What the setup page shows and does for sharper pictures."""

    def __init__(
        self,
        staging: Path,
        maps_dir: Path,
        places: Path,
        request: Callable[[dict[str, Any]], None],
        waiting: Callable[[], bool],
        online: Callable[[], bool],
        starting: Path = ftx_start_points.LIST,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up; nothing starts until asked, or resume() finds work left."""
        self.staging, self.maps_dir, self.places = staging, maps_dir, places
        self.request, self.waiting, self.online = request, waiting, online
        self.starting, self.sleep = starting, sleep
        self.job: ftx_sharper.Sharpen | None = None
        self.lock = threading.Lock()
        #: Raised by each new choice, so an older one that still waits gives up.
        self.turn = 0
        self.later = ""

    def free(self) -> int:
        """Return the free bytes on the card."""
        return shutil.disk_usage(self.maps_dir if self.maps_dir.exists() else "/").free

    def running(self) -> bool:
        """Whether squares are being downloaded."""
        return bool(self.job and self.job.state["running"])

    def map_here(self) -> str | None:
        """Return the newest satellite map this page made, or None."""
        found = [
            p.stem
            for p in self.maps_dir.glob("aor-*-imagery.mbtiles")
            if ftx_sharper.BASE.fullmatch(p.stem)
        ]
        return max(found, default=None)

    # --- doing it ---------------------------------------------------------------

    def halt(self) -> None:
        """Stop, and forget what was waiting to start."""
        with self.lock:
            self.turn += 1
            self.later = ""
            if self.job:
                self.job.stop()

    def resume(self) -> bool:
        """Go on with what a restart interrupted; True if there was anything."""
        plan = ftx_sharper.unfinished(self.staging)
        if plan is None:
            return False
        self._run(plan)
        return True

    def begin(self, map_id: str, box: ftx_sharper.Box, typed: str, limit: str) -> str:
        """Plan the squares of an installed map and start; say what happens."""
        spots, limit_gb = checked(typed, limit)
        with self.lock:
            if self.running():
                return "Sharper pictures are already downloading."
            done, addons, used = ftx_sharper.already(self.maps_dir, map_id)
            room = ftx_sharper.room_for(self.maps_dir, map_id, limit_gb, self.free())
            if room * 1e9 < used + ftx_sharper.SQUARE_BYTES:
                return (
                    f"No room for sharper pictures. All maps may take {limit_gb:g} GB "
                    f"together, and {ftx_sharper.KEEP_FREE_BYTES / 1024**3:.0f} GB "
                    "stays free on the card. Choose more space, or use a larger card."
                )
            plan = ftx_sharper.make_plan(
                map_id,
                box,
                ftx_sharper.chosen_places(self.places / ftx_places.CURRENT),
                self._starting(),
                spots,
                room,
                done,
                addons,
                used,
                ftx_sharper.already_fine(self.maps_dir, map_id),
            )
            if not plan["addons"]:
                return "Every square of this map that fits is sharp already."
            self._run(plan)
        return "Sharper pictures are downloading. People can use the map meanwhile."

    def _run(self, plan: dict[str, Any]) -> None:
        self.job = ftx_sharper.Sharpen(
            plan,
            self.staging,
            self.maps_dir,
            self.request,
            self.waiting,
            self.free,
        )
        self.job.start()

    def _starting(self) -> list[ftx_sharper.Spot]:
        try:
            points = ftx_start_points.read(self.starting)["points"]
        except (OSError, ValueError, KeyError) as e:
            print(f"starting points not used for the pictures: {e}", file=sys.stderr)
            return []
        return [(p["lat"], p["lon"]) for p in points]

    def after(
        self,
        map_id: str,
        box: ftx_sharper.Box,
        typed: str,
        limit: str,
        busy: Callable[[], bool],
    ) -> None:
        """Begin once the map is in use and the places are here.

        busy() is whether the map or the places are still downloading. Bad typing is
        refused here, before anything is downloaded.
        """
        checked(typed, limit)
        with self.lock:
            self.turn += 1
            turn = self.turn
            self.later = "They start by themselves when the maps are in use."

        def wait() -> None:
            store = self.maps_dir / f"{map_id}.mbtiles"
            while self.turn == turn:
                if not busy():
                    # Finished or given up: the last step is the root one's.
                    if not self.waiting():
                        break
                self.sleep(LOOK_S)
            if self.turn != turn:
                return
            self.later = ""
            if not store.exists():
                self.later = (
                    "The maps did not finish, so the sharper pictures did not start."
                )
                return
            try:
                self.begin(map_id, box, typed, limit)
            except ftx_sharper.SharperError as e:
                self.later = str(e)

        threading.Thread(target=wait, daemon=True).start()

    # --- showing it -------------------------------------------------------------

    def choice(self) -> str:
        """Return the form's part on the page that confirms an area."""
        return (
            "<h2>Sharper pictures</h2>"
            "<label class=agree><input type=checkbox name=sharper value=1 checked> "
            "Get sharper satellite pictures after the maps</label>"
            "<p class=hint>People can use the map as soon as it is here. The pictures "
            "then get sharper while the MULE has internet, about two squares of 2 km a "
            "minute: first the places typed below, then your starting points, then "
            "the places ticked above, then the rest. If there is space left, the "
            "places that matter get closer still, where such photos exist. "
            "A whole area takes about half a "
            "day, so leave it on overnight. Let it finish before people join, if "
            "you can: a phone may keep the blurred pictures of places it has already "
            "shown. The photos come from Microsoft's public "
            "photo service, which learns where the area is.</p>" + self._fields()
        )

    @staticmethod
    def _fields() -> str:
        return (
            "<label>Places that matter most, one on each line, like 39.20000, "
            "-98.40000 (optional)<textarea name=matter rows=3 maxlength=1000>"
            "</textarea></label>"
            "<label>Most space for all maps together, in GB<input name=sharper_gb "
            f"type=number min=1 max=100 value={ftx_sharper.DEFAULT_LIMIT_GB:g}></label>"
        )

    def status(self, csrf: str) -> str:
        """Say how it is going, with one button for what can be done now."""
        hidden = f"<input type=hidden name=csrf value={csrf}>"
        job = self.job
        if job and job.stopping():
            out = "<p>Stopping. This can take a minute. Finished pictures are kept.</p>"
        elif job and job.state["running"]:
            s = job.state
            done, matter = s["done"], s["matter"]
            first = (
                f"<p>{min(done, matter):,} of the {matter:,} squares that matter most "
                "are done.</p>"
                if matter
                else ""
            )
            closest = done - s["total"]
            now = (
                f"{first}<p>{done:,} of {s['total']:,} squares in all."
                if closest < 0 or not s["closest"]
                else "<p>Every square is sharp. The ones that matter most now get "
                f"closer still: {closest:,} of {s['closest']:,}."
            )
            out = f"{now} People can use the map now. It gets sharper by itself.</p>"
            if s["note"]:
                out += f"<p>{html.escape(s['note'])}</p>"
            out += (
                f"<form method=post action=sharper-stop>{hidden}"
                "<button>Stop (finished pictures are kept)</button></form>"
            )
        elif self.later:
            out = f"<p>{html.escape(self.later)}</p>"
        elif self.map_here():
            out = ""
            if job and job.state["error"]:
                out = f"<p class=bad>{html.escape(job.state['error'])}.</p>"
            elif job and job.state["finished"]:
                out = "<p class=ok>Done. The map is as sharp as the limit allows.</p>"
            out += (
                "<details><summary>Make the map here sharper</summary>"
                f"<form method=post action=sharper>{hidden}{self._fields()}"
                "<button>Get sharper pictures</button></form></details>"
            )
        else:
            return ""
        return f"<h2>Sharper pictures</h2>{out}"

    def from_form(self, form: dict[str, str]) -> str:
        """Start for the map already here, from the button on the page."""
        map_id = self.map_here()
        if map_id is None:
            return "Add a map area first."
        if not self.online():
            return "This MULE has no internet. Connect it, then start again."
        box = ftx_sharper.box_of(self.maps_dir / f"{map_id}.mbtiles")
        return self.begin(
            map_id, box, form.get("matter", ""), form.get("sharper_gb", "")
        )


def checked(typed: str, limit: str) -> tuple[list[ftx_sharper.Spot], float]:
    """Return the typed places and the limit in GB, or say what is wrong."""
    try:
        limit_gb = float(limit) if limit.strip() else ftx_sharper.DEFAULT_LIMIT_GB
    except ValueError:
        limit_gb = 0.0
    if not 1 <= limit_gb <= 100:  # also refuses "nan"
        raise ftx_sharper.SharperError("Choose a limit from 1 to 100 GB.")
    return ftx_sharper.typed_places(typed), limit_gb
