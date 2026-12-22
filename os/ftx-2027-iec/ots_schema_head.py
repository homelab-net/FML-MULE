#!/usr/bin/env python3
"""Print the newest database version among OpenTAKServer's migration files.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). install.sh compares it with
the version the database holds, so it need not start ``flask db upgrade`` to
learn there is nothing to do: each flask start costs 17.6 s on a Pi 4
(2026-12-21), and a takeover paid it for every step. The files are read, not
run. Anything unclear (no file, a file without a version, two newest versions)
exits 1, and install.sh then runs the upgrade as before.

Usage: ots_schema_head.py SITE/migrations/versions
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def names(tree: ast.Module) -> dict[str, object]:
    """Return a migration file's ``revision`` and ``down_revision``."""
    found: dict[str, object] = {}
    for item in tree.body:
        if isinstance(item, ast.Assign):
            targets: list[ast.expr] = item.targets
        elif isinstance(item, ast.AnnAssign) and item.value is not None:
            targets = [item.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id in (
                "revision",
                "down_revision",
            ):
                found[target.id] = ast.literal_eval(item.value)
    return found


def head(folder: Path) -> str:
    """Return the one version no other migration builds on."""
    versions, replaced = set(), set()
    for path in sorted(folder.glob("*.py")):
        if path.name == "__init__.py":
            continue
        found = names(ast.parse(path.read_text(encoding="utf-8")))
        versions.add(str(found["revision"]))
        down = found["down_revision"]
        if down is not None:
            replaced.update([down] if isinstance(down, str) else down)
    (newest,) = versions - replaced
    return newest


if __name__ == "__main__":
    try:
        print(head(Path(sys.argv[1])))
    except (IndexError, KeyError, OSError, SyntaxError, TypeError, ValueError) as e:
        sys.exit(f"ots_schema_head: {type(e).__name__}: {e}")
