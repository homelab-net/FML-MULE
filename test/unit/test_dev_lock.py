"""The pinned development toolchain holds every development dependency (B-79).

Pillow was in pyproject.toml's dev list but not in tools/requirements-dev.txt,
which is what CI installs, so the tests that draw map pictures were skipped on
GitHub (found 2026-12-29). A test skipped there reads as passed.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "tools" / "requirements-dev.txt"


def _name(requirement: str) -> str:
    """Return a requirement's project name, normalised as PEP 503 does."""
    head = re.split(r"[<>=!~;\[ ]", requirement.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", head).lower()


def _locked() -> dict[str, str]:
    pins = {}
    for line in LOCK.read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            name, _, version = line.partition("==")
            pins[_name(name)] = version
    return pins


def test_every_dev_dependency_is_pinned_in_the_lock() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    wanted = {_name(r) for r in project["project"]["optional-dependencies"]["dev"]}
    assert sorted(wanted - set(_locked())) == []


def test_the_picture_tests_get_the_pillow_the_page_checks_use() -> None:
    lint = (ROOT / ".github" / "workflows" / "lint.yml").read_text("utf-8")
    used = set(re.findall(r"pillow==([\d.]+)", lint))
    assert used == {_locked()["pillow"]}


def test_every_lock_line_is_an_exact_pin() -> None:
    for line in LOCK.read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            assert re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][0-9A-Za-z.]*", line), line
