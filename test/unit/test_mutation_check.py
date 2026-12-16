"""Tests for the parallel scheduling in tools/mutation-check.py.

The tool's own subject, whether the suite catches each mutation, is exercised
by running it in tools/lint.sh. These tests cover only what running it in
parallel could break: the report order, and two suite runs sharing a tree. They
use a fake test function, because running the real suite from inside the suite
would recurse through every mutation.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

import pytest


class _Identified(Protocol):
    id: str


REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "tools" / "mutation-check.py"


@pytest.fixture
def tool() -> ModuleType:
    """Import the hyphenated mutation-check script as a module."""
    spec = importlib.util.spec_from_file_location("mutation_check", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _mutations(tool: ModuleType, count: int) -> list[Any]:
    return [
        tool.Mutation(
            id=f"M{index:02d}",
            path=Path("x.py"),
            find="a",
            replace="b",
            describe="",
        )
        for index in range(count)
    ]


def test_verdicts_come_back_in_specification_order(
    tool: ModuleType, tmp_path: Path
) -> None:
    """A run that finishes early does not move its verdict up the report."""
    mutations = _mutations(tool, 8)
    roots = [tmp_path / f"r{index}" for index in range(4)]

    def fake(mutation: _Identified, _root: Path) -> str:
        # Earlier mutations take longer, so completion order is reversed.
        time.sleep(0.01 * (len(mutations) - int(mutation.id[1:])))
        return mutation.id

    assert list(tool.run_all(mutations, roots, fake)) == [m.id for m in mutations]


def test_no_two_runs_share_a_tree_and_every_tree_is_used(
    tool: ModuleType, tmp_path: Path
) -> None:
    """Each concurrent run holds a tree of its own, and the work is spread."""
    mutations = _mutations(tool, 12)
    roots = [tmp_path / f"r{index}" for index in range(3)]
    in_use: set[Path] = set()
    used: set[Path] = set()
    lock = threading.Lock()
    collisions: list[Path] = []

    def fake(_mutation: object, root: Path) -> str:
        with lock:
            if root in in_use:
                collisions.append(root)
            in_use.add(root)
            used.add(root)
        time.sleep(0.02)
        with lock:
            in_use.discard(root)
        return "killed"

    list(tool.run_all(mutations, roots, fake))
    assert collisions == []
    assert used == set(roots)


def test_each_tree_gets_its_own_pytest_temporary_directory(
    tool: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runs do not share pytest's default basetemp, and it is not in the tree."""
    seen: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        seen.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    first, second = tmp_path / "w0" / "tree", tmp_path / "w1" / "tree"
    tool.run_suite(first)
    tool.run_suite(second)

    basetemps = [
        Path(arg.split("=", 1)[1])
        for args in seen
        for arg in args
        if arg.startswith("--basetemp=")
    ]
    assert len(basetemps) == 2
    assert basetemps[0] != basetemps[1]
    assert not basetemps[0].is_relative_to(first)
    assert not basetemps[1].is_relative_to(second)


def test_listed_test_files_cover_everything_pytest_collects(tool: ModuleType) -> None:
    """Listing files explicitly drops nothing a bare `pytest` would run."""
    collected = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    files = {
        Path(line.split("::", 1)[0])
        for line in collected.stdout.splitlines()
        if "::" in line
    }
    assert files
    assert files <= set(tool.test_files(REPO_ROOT))


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "tree"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "thing.py").write_text("VALUE = 1\n")
    (root / "test" / "unit").mkdir(parents=True)
    (root / "test" / "twin").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\n"
        'testpaths = ["test/unit", "test/twin"]\n'
        'python_files = ["test_*.py"]\n'
    )
    (root / "test" / "unit" / "test_a.py").write_text("def test_a(): pass\n")
    (root / "test" / "unit" / "test_b.py").write_text("from pkg.thing import VALUE\n")
    (root / "test" / "twin" / "helper.py").write_text("from pkg import thing\n")
    (root / "test" / "twin" / "test_c.py").write_text("from helper import x\n")
    return root


def test_tests_that_name_the_mutated_file_run_first(
    tool: ModuleType, tmp_path: Path
) -> None:
    root = _tree(tmp_path)
    (mutation,) = [
        tool.Mutation(
            id="M1", path=Path("pkg/thing.py"), find="1", replace="2", describe=""
        )
    ]
    order = tool.ordered_tests(root, mutation)
    assert sorted(order) == sorted(str(p) for p in tool.test_files(root))
    assert len(order) == len(set(order))
    # Direct reference, then one helper hop, ahead of the unrelated file.
    assert order.index("test/unit/test_a.py") > order.index("test/unit/test_b.py")
    assert order.index("test/unit/test_a.py") > order.index("test/twin/test_c.py")


def test_each_mutation_run_lists_every_test_file(
    tool: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path)
    seen: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        seen.append(args)
        return subprocess.CompletedProcess(args, 1)

    monkeypatch.setattr(tool.subprocess, "run", fake_run)
    mutation = tool.Mutation(
        id="M1", path=Path("pkg/thing.py"), find="1", replace="2", describe=""
    )
    assert tool.apply_and_test(mutation, root) == "killed"
    listed = [a for a in seen[0] if a.endswith(".py")]
    assert sorted(listed) == sorted(str(p) for p in tool.test_files(root))
    assert (root / "pkg" / "thing.py").read_text() == "VALUE = 1\n"
