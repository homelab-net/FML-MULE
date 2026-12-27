"""A power cut while the installer writes leaves each file whole."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"))
import ftx_durable as d

NAMES = ("etc/a.service", "etc/b.d/x.conf", "etc/c.conf", "etc/key")


class PowerCutError(BaseException):
    """Nothing after this line runs."""


def trees(tmp_path: Path) -> tuple[Path, Path]:
    """Return a rendered tree and a node that holds the older one."""
    source, target = tmp_path / "new", tmp_path / "node"
    for root, text in ((source, "new"), (target, "old")):
        for name in NAMES:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(f"{text} {name}\n")
    return source, target


def publish(source: Path, target: Path) -> int:
    return d.publish_tree(source, target, lambda name: name == "etc/key")


def test_nothing_is_renamed_before_everything_is_on_the_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = trees(tmp_path)
    done: list[str] = []
    fsync, replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (done.append("sync"), fsync(fd))[1])
    monkeypatch.setattr(
        os, "replace", lambda a, b: (done.append("name"), replace(a, b))[1]
    )
    assert publish(source, target) == len(NAMES)
    n = len(NAMES)
    # Then the folders, so that the new names stay too.
    assert done == ["sync"] * n + ["name"] * n + ["sync"] * 2
    for name in NAMES:
        assert (target / name).read_text() == f"new {name}\n"
        mode = (target / name).stat().st_mode & 0o777
        assert mode == (0o600 if name == "etc/key" else 0o644)
    assert not list(target.rglob(".*"))


@pytest.mark.parametrize("renamed", range(len(NAMES)))
def test_a_cut_between_two_files_leaves_each_old_or_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renamed: int
) -> None:
    source, target = trees(tmp_path)
    replace, left = os.replace, [renamed]

    def cut(a: Path, b: Path) -> None:
        if not left[0]:
            raise PowerCutError
        left[0] -= 1
        replace(a, b)

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", cut)
        with pytest.raises(PowerCutError):
            publish(source, target)
    now = [(target / name).read_text().split()[0] for name in NAMES]
    assert sorted(now) == ["new"] * renamed + ["old"] * (len(NAMES) - renamed)
    # The next run finishes, over what the first left beside the files.
    assert publish(source, target) == len(NAMES) - renamed
    assert not list(target.rglob(".*"))


def test_a_file_that_is_right_is_not_written_again(tmp_path: Path) -> None:
    source, target = trees(tmp_path)
    publish(source, target)
    before = {n: (target / n).stat().st_ino for n in NAMES}
    (target / "etc/key").chmod(0o644)  # readable by all: put right
    (target / "etc/c.conf").unlink()
    (target / "etc/c.conf").symlink_to(source / "etc/c.conf")  # not a file of its own
    assert publish(source, target) == 2
    assert (target / "etc/key").stat().st_mode & 0o777 == 0o600
    assert not (target / "etc/c.conf").is_symlink()
    same = [n for n in NAMES if (target / n).stat().st_ino == before[n]]
    assert same == ["etc/a.service", "etc/b.d/x.conf"]
