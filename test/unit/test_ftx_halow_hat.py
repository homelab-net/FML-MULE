"""The optional HaLow HAT installer's boot-configuration edits.

os/ftx-2027-iec/halow-hat/install-on-pi.sh adds a marked block to the Pi's
config.txt and takes it out again with --remove. These tests run only that
path, against a temporary boot directory. Everything else the script does
needs a Raspberry Pi 4 and is owner test O-15. SIMULATED.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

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
GIT = shutil.which("git") or "git"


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
    (stage / "BUNDLE").write_text("kernel=6.12-test\ndriver_patches=fix.patch\n")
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


def test_the_installer_sets_a_card_speed_the_hat_was_seen_to_start_at() -> None:
    """O-15, 2026-12-25: 50 MHz never started; 20 and 25 MHz did, patched."""
    text = INSTALL.read_text()
    speed = re.search(r"^SPI_HZ=(\d+)$", text, re.MULTILINE)
    assert speed and int(speed[1]) <= 25_000_000
    # Only the one printf that writes the option file, never more of the script.
    start = text.index("printf '# FTX 2027 experimental HaLow HAT")
    write = text[start : text.index('>"$MODPROBE"', start)]
    assert write.count("\n") == 1 and write.count("printf") == 1
    script = f"BCF=/x/card.bin COUNTRY=US {speed[0]}\n{write}"
    result = subprocess.run(  # noqa: S603
        [BASH, "-c", script],
        capture_output=True,
        text=True,
        check=True,
    )
    options = result.stdout.splitlines()[-1]
    assert options == (
        f"options morse bcf=card.bin country=US spi_clock_speed={speed[1]}"
    )


def test_the_build_applies_every_driver_patch_before_compiling() -> None:
    patches = sorted((HAT / "patches").glob("*.patch"))
    assert patches
    build = (HAT / "build-bundle.sh").read_text()
    apply = build.index('for patch in "$HERE"/patches/*.patch')
    assert apply < build.index("make -C")
    for patch in patches:
        counted = subprocess.run(  # noqa: S603
            [GIT, "apply", "--numstat", str(patch)],
            capture_output=True,
            text=True,
            check=True,
        )
        assert counted.stdout.strip()
    assert "morse_spi_wait_chip_ready(mspi)" in patches[0].read_text()


# --- a folder of files, for a node without internet (B-13) ----------------------

PROGRAMS = re.search(r'^PROGRAM_NAMES="(.+)"$', INSTALL.read_text(), re.M)[1].split()


class Node:
    """A stand-in Raspberry Pi 4: its own boot, module and program folders."""

    def __init__(self, tmp: Path, bundle: str = "driver_patches=fix.patch\n") -> None:
        """Make the node, and a complete folder of HaLow files beside it."""
        self.root, self.folder = tmp / "root", tmp / "halow"
        self.boot, tools = self.root / "boot/firmware", tmp / "bin"
        stage, programs = tmp / "stage", tmp / "programs"
        for d in (
            *(self.boot / "overlays", self.folder, tools, programs),
            stage / "boot/firmware/overlays",
            stage / "lib/modules/6.12-test",
            stage / "lib/firmware/morse",
        ):
            d.mkdir(parents=True)
        (self.boot / "config.txt").write_text(STOCK)
        (stage / "BUNDLE").write_text(f"kernel=6.12-test\n{bundle}")
        (stage / "boot/firmware/kernel8-halow.img").write_text("kernel")
        (stage / "boot/firmware/overlays/mm610x-spi.dtbo").write_text("overlay")
        (stage / "lib/modules/6.12-test/morse.ko").write_text("driver")
        (stage / "lib/firmware/morse/mm6108.bin").write_text("firmware")
        for name in PROGRAMS:
            (programs / name).write_text("#!/bin/sh\n")
            (programs / name).chmod(0o755)
        self.pack(stage, "halow-hat-bundle-1.tar.gz")
        self.pack(programs, "halow-programs.tar.gz")
        (self.folder / "bcf_test.bin").write_text("board")
        self.sums()
        (tmp / "model").write_text("Raspberry Pi 4 Model B")
        self.tools = tools
        self.tool("uname", "echo aarch64")
        self.tool("ldd", "exit 0")
        self.tool("apt-get", "echo no internet >&2; exit 100")
        self.env = dict(
            os.environ,
            FTX_HALOW_BOOT=str(self.boot),
            FTX_HALOW_ROOT=str(self.root),
            FTX_HALOW_MODEL=str(tmp / "model"),
            PATH=f"{tools}:{os.environ['PATH']}",
        )

    def tool(self, name: str, body: str) -> None:
        """Put a stand-in for a program first on the path."""
        (self.tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (self.tools / name).chmod(0o755)

    def pack(self, source: Path, name: str) -> None:
        """Pack a folder into one of the HaLow files."""
        with tarfile.open(self.folder / name, "w:gz") as tar:
            tar.add(source, arcname=".")

    def sums(self, *leave_out: str) -> None:
        """Write SHA256SUMS over the folder."""
        lines = [
            f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
            for f in sorted(self.folder.iterdir())
            if f.name not in ("SHA256SUMS", *leave_out)
        ]
        (self.folder / "SHA256SUMS").write_text("".join(lines))

    def files(self) -> dict[str, str]:
        """Return everything on the node."""
        return {
            f.relative_to(self.root).as_posix(): f.read_text()
            for f in self.root.rglob("*")
            if f.is_file()
        }

    def install(self, *more: str) -> subprocess.CompletedProcess[str]:
        """Run the installer on the folder."""
        return subprocess.run(  # noqa: S603
            [BASH, str(INSTALL), "--folder", str(self.folder), *more],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )


def test_a_folder_installs_halow_without_internet(tmp_path: Path) -> None:
    node = Node(tmp_path)
    before = node.files()
    checked = node.install("--check")
    assert checked.returncode == 0, checked.stderr
    assert node.files() == before, "a check changes nothing"
    done = node.install("--country", "US")
    assert done.returncode == 0, done.stderr
    files = node.files()
    assert files["boot/firmware/config.txt"] == STOCK + BLOCK
    assert files["boot/firmware/kernel8-halow.img"] == "kernel"
    assert files["lib/modules/6.12-test/morse.ko"] == "driver"
    assert files["lib/firmware/morse/bcf_test.bin"] == "board"
    assert {f"usr/local/sbin/{name}" for name in PROGRAMS} <= files.keys()
    options = files["etc/modprobe.d/fml-ftx-halow.conf"]
    assert "bcf=bcf_test.bin country=US" in options
    # Again, as an update does: one block, not two.
    assert node.install("--country", "US").returncode == 0
    assert node.files() == files


def _lose(name: str) -> Callable[[Node], None]:
    return lambda node: (node.folder / name).unlink()


def _change(node: Node) -> None:
    (node.folder / "halow-programs.tar.gz").write_bytes(b"other")


def _second_board_file(node: Node) -> None:
    (node.folder / "bcf_other.bin").write_text("other")
    node.sums()


@pytest.mark.parametrize(
    ("harm", "said"),
    [
        (_lose("SHA256SUMS"), "no SHA256SUMS"),
        (_lose("halow-hat-bundle-1.tar.gz"), "no halow-hat-bundle-"),
        (_lose("halow-programs.tar.gz"), "no halow-programs.tar.gz"),
        (_lose("bcf_test.bin"), "no bcf_"),
        (_change, "missing or changed"),
        (_second_board_file, "more than one bcf_"),
        (lambda n: n.sums("bcf_test.bin"), "does not name bcf_test.bin"),
    ],
)
def test_a_folder_that_is_not_complete_changes_nothing(
    tmp_path: Path, harm: Callable[[Node], None], said: str
) -> None:
    node = Node(tmp_path)
    before = node.files()
    harm(node)
    for more in (["--check"], ["--country", "US"]):
        result = node.install(*more)
        assert result.returncode != 0
        assert said in result.stderr
        assert node.files() == before


def test_a_bundle_from_before_the_driver_fix_is_refused(tmp_path: Path) -> None:
    node = Node(tmp_path, bundle="")
    result = node.install("--check")
    assert result.returncode != 0
    assert "before the driver fix" in result.stderr


@pytest.mark.parametrize(
    ("tool", "body"),
    [
        ("cp", "exit 1"),  # the modules
        (
            "install",
            'case "$*" in */kernel8-halow.img) exit 1;; esac\n'
            'exec /usr/bin/install "$@"',
        ),
    ],
)
def test_an_update_cut_short_leaves_the_stock_kernel_in_charge(
    tmp_path: Path, tool: str, body: str
) -> None:
    """The block must not name a kernel or modules that are half copied."""
    node = Node(tmp_path)
    (node.boot / "config.txt").write_text(STOCK + BLOCK)
    node.tool(tool, body)
    result = node.install("--country", "US")
    assert result.returncode != 0
    assert (node.boot / "config.txt").read_text() == STOCK
    assert "HaLow was on and is now off" in result.stderr


@pytest.mark.parametrize("more", [["--country", "US"], ["--remove"]])
def test_config_txt_is_never_written_in_place(tmp_path: Path, more: list[str]) -> None:
    """A power cut before the new file takes the name leaves the old one whole."""
    node = Node(tmp_path)
    config = node.boot / "config.txt"
    config.write_text(STOCK + BLOCK)
    node.tool("mv", f'cat "{config}" > "{tmp_path}/then"; exit 1')
    args = [BASH, str(INSTALL), *more]
    if "--remove" not in more:
        args += ["--folder", str(node.folder)]
    done = subprocess.run(args, env=node.env, capture_output=True, check=False)  # noqa: S603
    assert done.returncode != 0
    assert (tmp_path / "then").read_text() == STOCK + BLOCK
    assert config.read_text() == STOCK + BLOCK


def test_install_sh_checks_the_halow_files_first_and_installs_them_last() -> None:
    text = (HAT.parent / "install.sh").read_text()
    check = text.index('install-on-pi.sh" --check --folder "$HALOW"')
    install = text.index('install-on-pi.sh" --folder "$HALOW" --country "$COUNTRY"')
    assert text.index('die "run as root"') < check < text.index("setup-mode --conf")
    assert text.index("units_on $units\n") < install < text.index("systemctl reboot\n")
    # A failure is told after the setup Wi-Fi's details, not instead of them.
    failed = text.index('[ "$HALOW_FAILED" -eq 0 ]')
    assert text.index('/setup-wifi.txt"\nfi') < failed
    # The country it passes is the region profile's own.
    program = re.search(r"COUNTRY=\$\(python3 -c '([^']+)'", text)
    assert program
    said = subprocess.run(  # noqa: S603
        [
            *(sys.executable, "-c", program[1], str(HAT.parent)),
            str(HAT.parent / "examples" / "deployment.yml"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    profile = yaml.safe_load((ROOT / "regions/us-915/profile.yml").read_text())
    assert said.stdout.strip() == profile["region"]["country_code"]
