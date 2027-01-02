#!/usr/bin/env python3
"""Keep an unfinished map download, and say when to go on with it (FTX 2027, BB-199).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Used by ftx_setup.py. A map
download takes hours. Its plan is kept in a file from its start until its maps are
handed over, so a power cut, lost internet or Stop loses nothing that came.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

NAME = "pull.json"
#: How often the setup service looks whether to go on by itself.
EVERY_S = 60.0


class Unfinished:
    """The plan of the map download that is not finished, if there is one."""

    def __init__(self, folder: Path) -> None:
        """Keep it in this folder, beside the staging one."""
        self.path = folder / NAME
        #: False once a try brought nothing with internet there: only a tap, a
        #: restart or internet that comes back helps then.
        self.hope = True

    def read(self) -> dict[str, Any] | None:
        """Return the plan, or None when there is none that can be used."""
        try:
            plan = json.loads(self.path.read_text("utf-8"))
            box = tuple(float(x) for x in plan["bbox"])
            ids = [m["id"] for m in plan["maps"]]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return {**plan, "bbox": box} if len(box) == 4 and ids else None

    def save(
        self,
        plan: dict[str, Any],
        sharper: list[str] | None = None,
        *,
        stopped: bool = False,
    ) -> None:
        """Keep a plan, with what to do after it, in one step."""
        self.hope = True
        kept = {"bbox": list(plan["bbox"]), "maps": plan["maps"]}
        kept |= {"sharper": sharper, "stopped": stopped}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(json.dumps(kept))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def forget(self) -> None:
        """Drop the plan: its maps are handed over, or it was replaced."""
        self.path.unlink(missing_ok=True)

    def same(self, plan: dict[str, Any]) -> dict[str, Any] | None:
        """Return the kept plan if it is for the same area and zooms as this one.

        A plan's maps are named by the minute it was made, so a second plan for the
        same place would otherwise start from nothing.
        """
        kept = self.read()
        if kept is None or kept["bbox"] != tuple(plan["bbox"]):
            return None
        parts = [[m.get("parts") for m in p["maps"]] for p in (kept, plan)]
        return kept if parts[0] == parts[1] else None

    def due(self, last: dict[str, Any] | None, *, online: bool) -> bool:
        """Whether to go on by itself. ``last`` is the state of the last try."""
        kept = self.read()
        if kept is None or kept["stopped"] or (last and last["running"]):
            return False
        if not online:
            self.hope = True
            return False
        if last and (last["full"] or not last["fetched"]):
            self.hope = False
        return self.hope
