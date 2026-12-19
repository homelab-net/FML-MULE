"""The optional HaLow HAT installer's boot-configuration edits.

os/ftx-2027-iec/halow-hat/install-on-pi.sh adds a marked block to the Pi's
config.txt and takes it out again with --remove. These tests run only that
path, against a temporary boot directory. Everything else the script does
needs a Raspberry Pi 4 and is owner test O-15. SIMULATED.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HAT = ROOT / "os" / "ftx-2027-iec" / "halow-hat"
INSTALL = HAT / "install-on-pi.sh"

BLOCK = (
    "# BEGIN fml-ftx-halow-hat (os/ftx-2027-iec/halow-hat)\n"
    "[pi4]\nkernel=kernel8-halow.img\nauto_initramfs=0\n"
    "dtparam=spi=on\ndtoverlay=mm610x-spi\n[all]\n"
    "# END fml-ftx-halow-hat\n"
)
STOCK = "dtparam=audio=on\ncamera_auto_detect=1\n[all]\narm_boost=1\n"


BASH = shutil.which("bash") or "/bin/bash"
DTC = shutil.which("dtc")


def run(boot: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, FTX_HALOW_BOOT=str(boot))
    return subprocess.run(  # noqa: S603
        [BASH, str(INSTALL), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_remove_takes_out_only_the_marked_block(tmp_path: Path) -> None:
    (tmp_path / "config.txt").write_text(STOCK + BLOCK)
    result = run(tmp_path, "--remove")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "config.txt").read_text() == STOCK


def test_remove_without_a_block_changes_nothing(tmp_path: Path) -> None:
    (tmp_path / "config.txt").write_text(STOCK)
    assert run(tmp_path, "--remove").returncode == 0
    assert (tmp_path / "config.txt").read_text() == STOCK


def test_install_refuses_without_the_board_file_and_country(tmp_path: Path) -> None:
    (tmp_path / "config.txt").write_text(STOCK)
    result = run(tmp_path, "--bundle", str(tmp_path / "missing.tar.gz"))
    assert result.returncode != 0
    assert "need --bundle, --bcf and --country" in result.stderr
    assert (tmp_path / "config.txt").read_text() == STOCK


@pytest.mark.skipif(DTC is None, reason="device-tree-compiler not installed")
def test_overlay_compiles(tmp_path: Path) -> None:
    out = tmp_path / "mm610x-spi.dtbo"
    subprocess.run(  # noqa: S603
        [
            str(DTC),
            "-@",
            "-q",
            "-I",
            "dts",
            "-O",
            "dtb",
            "-o",
            str(out),
            str(HAT / "mm610x-spi-overlay.dts"),
        ],
        check=True,
    )
    assert out.stat().st_size > 0


def test_a_failed_package_install_leaves_the_boot_files_alone(tmp_path: Path) -> None:
    """BB-24: without internet the node must still start its stock kernel."""
    boot, tools, stage = tmp_path / "boot", tmp_path / "bin", tmp_path / "stage"
    for d in (
        boot / "overlays",
        tools,
        stage / "boot/firmware/overlays",
        stage / "lib/modules/6.12-test",
        stage / "lib/firmware/morse",
    ):
        d.mkdir(parents=True)
    (boot / "config.txt").write_text(STOCK)
    (stage / "BUNDLE").write_text("kernel=6.12-test\n")
    (stage / "boot/firmware/kernel8-halow.img").write_text("kernel")
    (stage / "boot/firmware/overlays/mm610x-spi.dtbo").write_text("overlay")
    bundle, bcf = tmp_path / "bundle.tar.gz", tmp_path / "bcf_test.bin"
    with tarfile.open(bundle, "w:gz") as tar:
        tar.add(stage, arcname=".")
    bcf.write_text("board")
    (tmp_path / "model").write_text("Raspberry Pi 4 Model B")
    for name, body in {"uname": "echo aarch64", "apt-get": "exit 100"}.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    env = dict(
        os.environ,
        FTX_HALOW_BOOT=str(boot),
        FTX_HALOW_MODEL=str(tmp_path / "model"),
        PATH=f"{tools}:{os.environ['PATH']}",
    )
    args = ["--bundle", str(bundle), "--bcf", str(bcf), "--country", "US"]
    result = subprocess.run(  # noqa: S603
        [BASH, str(INSTALL), *args], env=env, capture_output=True, text=True
    )
    assert result.returncode == 100, result.stderr
    assert (boot / "config.txt").read_text() == STOCK
    assert not (boot / "kernel8-halow.img").exists()
