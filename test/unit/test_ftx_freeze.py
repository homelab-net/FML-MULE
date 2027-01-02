"""Tests for the freeze kit and SBOM (os/ftx-2027-iec/ftx_freeze.py)."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import re
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
spec = importlib.util.spec_from_file_location("ftx_freeze", FTX / "ftx_freeze.py")
assert spec is not None and spec.loader is not None
fz = importlib.util.module_from_spec(spec)
sys.modules["ftx_freeze"] = fz
spec.loader.exec_module(fz)

INSTALL = (FTX / "install.sh").read_text()


def test_the_package_list_is_read_from_the_install_scripts() -> None:
    names = fz.apt_packages(fz.scripts(), pg="17")
    for wanted in ("chrony", "git", "rabbitmq-server", "postgresql-17-postgis-3"):
        assert wanted in names
    assert not [n for n in names if n.startswith("-") or "$" in n or "\\" in n]
    # A package added to an install line is in the kit without editing this.
    extra = "apt-get install -y -q hostapd \\\n    newpkg\n"
    assert "newpkg" in fz.apt_packages(extra)


def test_the_tak_host_installs_a_lock_with_every_package_hash_pinned() -> None:
    entries = fz.lock_requirements(fz.OTS_LOCK.read_text())
    assert len(entries) > 100
    assert all("==" in e and "--hash=sha256:" in e for e in entries)
    version = re.search(r"^OTS_VERSION=(\S+)$", INSTALL, re.M).group(1)
    assert any(e.lower().startswith(f"opentakserver=={version} ") for e in entries)
    assert '-r "$HERE/requirements-ots.txt"' in INSTALL
    assert 'install -q "opentakserver==' not in INSTALL
    for e in fz.lock_requirements(fz.BUILD_LOCK.read_text()):
        assert "--hash=sha256:" in e


def test_the_kit_holds_what_install_sh_reads_from_it() -> None:
    for arch in ("aarch64", "x86_64"):
        files = fz.release_files(INSTALL, arch)
        names = [name for name, _url, _digest in files]
        for name, url, digest in files:
            assert url.startswith("https://github.com/") and url.endswith(name)
            assert re.fullmatch(r"[0-9a-f]{64}", digest) and digest in INSTALL
        assert f"martin-{arch}-unknown-linux-gnu.tar.gz" in names
    assert '"$KIT/martin-$ARCH-unknown-linux-gnu.tar.gz"' in INSTALL
    assert '"$KIT/iconsets.sqlite"' in INSTALL and "iconsets.sqlite" in names
    assert '"$KIT/$FTX_UI.zip"' in INSTALL
    assert '--find-links "$KIT/wheels"' in INSTALL
    assert '--find-links "$KIT/wheels-lora"' in INSTALL


def test_the_published_browser_map_was_built_from_this_source() -> None:
    """Changing the map without a new build would leave nodes on the old one."""
    pins = dict(re.findall(r"^(FTX_UI\w*)=(\S+)$", INSTALL, re.M))
    source = b"".join(
        (FTX / name).read_bytes()
        for name in (
            "patch-ots-map.mjs",
            "ftx-participant.css",
            "ftx-map-tools.ts",
            "ftx-live-video.ts",
        )
    )
    assert hashlib.sha256(source).hexdigest() == pins["FTX_UI_INPUTS"], (
        "publish a new browser map: see tools/build-ftx-ui.sh"
    )
    assert f'"{pins["FTX_UI_SOURCE"]}"' in (FTX / "patch-ots-map.mjs").read_text()


def ui_step(tmp_path: Path, installed: str, *, offline: int, kit: str = "") -> str:
    """Run install.sh's browser map step with every command it calls replaced."""
    start = INSTALL.index('  say "browser map $FTX_UI"')
    step = INSTALL[start : INSTALL.index('  if [ -n "$LORA" ]; then', start)]
    ui = tmp_path / "ui"
    ui.mkdir()
    if installed:
        (ui / "index.html").write_text("")
        (ui / ".fml-ui-version").write_text(installed + "\n")
    step = step.replace("/var/www/html/opentakserver", str(ui))
    script = (
        'set -eu\nsay() { echo "$*"; }\ndie() { echo "DIE $*"; exit 1; }\n'
        'install_ui() { echo "INSTALL $1"; }\ndownload() { echo CURL; }\n'
        f"FTX_UI=map-9 FTX_UI_SHA256=x FTX_UI_URL=u BROWSER_UI= BROWSER_UI_SHA256= "
        f"KIT={kit} OFFLINE={offline} tmp=/t\n{step}"
    )
    run = subprocess.run(  # noqa: S603 - our own script
        ["/bin/sh", "-c", script], capture_output=True, text=True, check=False
    )
    return run.stdout


def test_a_node_gets_the_offline_map_without_being_asked(tmp_path: Path) -> None:
    out = ui_step(tmp_path, "1.8.2", offline=0)
    assert "CURL" in out and "INSTALL /t/ui.zip" in out


def test_the_kit_supplies_the_map_with_no_internet(tmp_path: Path) -> None:
    out = ui_step(tmp_path, "", offline=0, kit="/k")
    assert "INSTALL /k/map-9.zip" in out and "CURL" not in out


def test_a_takeover_never_stops_for_the_browser_map(tmp_path: Path) -> None:
    out = ui_step(tmp_path, "1.8.2", offline=1)
    assert "keeping the browser map" in out
    assert not {"CURL", "INSTALL", "DIE"} & set(out.split())


def test_the_map_already_there_is_left_alone(tmp_path: Path) -> None:
    out = ui_step(tmp_path, "map-9", offline=0)
    assert not {"CURL", "INSTALL", "DIE"} & set(out.split())


@pytest.mark.parametrize("given", ["/m/map-9.zip", ""])
def test_a_standby_takes_the_map_it_is_given(tmp_path: Path, given: str) -> None:
    """BB-190: a takeover serves the standby's own pages and brings no newer ones."""
    start = INSTALL.index('if [ "$SOFT_ROLE" = authority ]; then\n  say "OpenTAKServer')
    end = INSTALL.index("# --- LoRa gateway ---", start)
    # The host's own part is not run here: only what a standby does.
    script = (
        'set -eu\nsay() { echo "$*"; }\ninstall_ui() { echo "INSTALL $1 $2"; }\n'
        f"SOFT_ROLE=access FTX_UI=map-9 BROWSER_UI={given} BROWSER_UI_SHA256=x\n"
        f"{INSTALL[start:end]}"
    )
    run = subprocess.run(  # noqa: S603 - our own script
        ["/bin/bash", "-c", script], capture_output=True, text=True, check=True
    )
    assert ("INSTALL /m/map-9.zip x" in run.stdout) == bool(given), run.stdout


def test_packages_for_other_operating_systems_are_not_downloaded(
    tmp_path: Path,
) -> None:
    req = "pywin32-ctypes==0.2.3 ; sys_platform == 'win32' --hash=sha256:" + "0" * 64
    assert fz.download_one(req, tmp_path, "aarch64") == "other platform"
    assert list(tmp_path.iterdir()) == []


def test_sums_cover_every_file_in_sha256sums_format(tmp_path: Path) -> None:
    (tmp_path / "wheels").mkdir()
    (tmp_path / "wheels" / "a.whl").write_bytes(b"a")
    (tmp_path / "README.txt").write_text("r")
    lines = fz.write_sums(tmp_path).read_text().splitlines()
    assert lines == [
        f"{fz.sha256(tmp_path / 'README.txt')}  README.txt",
        f"{fz.sha256(tmp_path / 'wheels' / 'a.whl')}  wheels/a.whl",
    ]


def test_the_sbom_lists_python_and_debian_packages(tmp_path: Path) -> None:
    dist = tmp_path / "venv/lib/python3.13/site-packages/Flask_Login-0.6.3.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: Flask-Login\nVersion: 0.6.3\n\nlong text\n"
    )
    status = tmp_path / "status"
    status.write_text(
        "Package: chrony\nStatus: install ok installed\nVersion: 4.6.1-3\n"
        "Architecture: arm64\nDescription: x\n continued\n\n"
        "Package: gone\nStatus: deinstall ok config-files\nVersion: 1\n"
    )
    doc = fz.sbom(
        [tmp_path / "venv"], status, "abc123", datetime(2027, 1, 19, tzinfo=UTC)
    )
    assert doc["bomFormat"] == "CycloneDX" and doc["specVersion"] == "1.5"
    assert doc["metadata"]["component"]["version"] == "abc123"
    assert doc["metadata"]["timestamp"] == "2027-01-19T00:00:00Z"
    purls = [c["purl"] for c in doc["components"]]
    assert purls == [
        "pkg:pypi/flask-login@0.6.3",
        "pkg:deb/debian/chrony@4.6.1-3?arch=arm64",
    ]


def test_the_kit_downloads_debian_packages_even_when_installed(tmp_path: Path) -> None:
    cmd = fz.deb_download_command(tmp_path / "debs", ["chrony"])
    status = tmp_path / "debs" / "partial" / "status"
    assert status.read_text() == ""
    assert f"Dir::State::status={status}" in cmd
    assert f"Dir::Cache::archives={tmp_path / 'debs'}" in cmd
    assert cmd[-1] == "chrony" and "--download-only" in cmd


def test_the_kit_uses_the_tak_hosts_pip_when_installed(tmp_path: Path) -> None:
    assert fz.pip_python(tmp_path / "none") == sys.executable
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "python").write_text("")
    assert fz.pip_python(tmp_path / "venv") == str(tmp_path / "venv/bin/python")


def _halow_folder(at: Path, bundle: str = "driver_patches=0001.patch\n") -> Path:
    at.mkdir()
    for name in ("halow-programs.tar.gz", "bcf_t.bin"):
        (at / name).write_text(name)
    with tarfile.open(at / "halow-hat-bundle-1.tar.gz", "w:gz") as tar:
        told = tarfile.TarInfo("./BUNDLE")
        told.size = len(bundle)
        tar.addfile(told, io.BytesIO(bundle.encode()))
    fz.write_sums(at)
    return at


def test_the_kit_takes_only_halow_files_that_match_their_list(tmp_path: Path) -> None:
    source = _halow_folder(tmp_path / "halow")
    (source / "notes.txt").write_text("not listed")
    assert fz.copy_halow(source, tmp_path / "kit") == len(fz.HALOW_FILES)
    got = {f.name for f in (tmp_path / "kit").iterdir()}
    assert got == {f.name for f in source.iterdir()} - {"notes.txt"}
    listed = (source / "SHA256SUMS").read_text()
    outside = tmp_path / "secret"
    outside.write_text("x")
    for wrong, said in (
        (listed + "0" * 64 + "  gone.bin\n", "missing or changed"),
        (listed + f"{fz.sha256(outside)}  ../secret\n", "missing or changed"),
        # What build-bundle.sh leaves: the bundle alone.
        (next(x for x in listed.splitlines() if "bundle" in x) + "\n", "must name one"),
        ("", "must name one"),
    ):
        (source / "SHA256SUMS").write_text(wrong)
        with pytest.raises(SystemExit, match=said):
            fz.copy_halow(source, tmp_path / "no")
        assert not (tmp_path / "no").exists()
    (source / "SHA256SUMS").unlink()
    with pytest.raises(SystemExit, match="no SHA256SUMS"):
        fz.copy_halow(source, tmp_path / "no")


def test_the_kit_refuses_a_bundle_the_installer_would_refuse(tmp_path: Path) -> None:
    source = _halow_folder(tmp_path / "old", bundle="kernel=6.12\n")
    with pytest.raises(SystemExit, match="before the driver fix"):
        fz.copy_halow(source, tmp_path / "no")
    assert not (tmp_path / "no").exists()


def test_the_kit_command_checks_the_halow_folder_before_any_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _halow_folder(tmp_path / "halow")

    def download(*_: object) -> str:
        raise RuntimeError("downloading")

    monkeypatch.setattr(fz, "download_one", download)
    monkeypatch.setattr(fz, "source_commit", lambda _repo: "0" * 40)
    out = tmp_path / "kit"
    with pytest.raises(RuntimeError, match="downloading"):
        fz.main(["kit", "--out", str(out), "--halow", str(source)])
    assert (out / "halow" / "bcf_t.bin").exists()
    (source / "bcf_t.bin").unlink()
    with pytest.raises(SystemExit, match="missing or changed"):
        fz.main(["kit", "--out", str(tmp_path / "k2"), "--halow", str(source)])


def test_the_kit_stops_before_any_download_without_a_git_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # /opt/fml-ftx/repo, which the guide named, holds the files and no history: the
    # kit downloaded everything and then failed on the bundle (BB-107).
    monkeypatch.setattr(fz, "REPO", tmp_path)
    monkeypatch.setattr(fz, "download_one", lambda *_: pytest.fail("downloading"))
    with pytest.raises(SystemExit, match="/opt/fml-ftx/src"):
        fz.main(["kit", "--out", str(tmp_path / "kit")])
    assert not (tmp_path / "kit").exists()


def test_the_guide_makes_the_kit_from_the_nodes_git_copy() -> None:
    guide = ROOT / "docs/experiments/ftx-2027-iec/DEPLOYMENT-GUIDE.md"
    (command,) = re.findall(r"^sudo python3 (\S+) kit ", guide.read_text("utf-8"), re.M)
    bootstrap = (FTX / "bootstrap.sh").read_text("utf-8")
    (home,) = re.findall(r"^SRC=\$\{FML_FTX_SRC:-(\S+)\}$", bootstrap, re.M)
    assert command == f"{home}/os/ftx-2027-iec/ftx_freeze.py"


def test_every_package_the_real_scripts_name_is_a_package_name() -> None:
    """A brace after a name went into the kit's list, and no kit could be made."""
    named = fz.apt_packages(fz.scripts())
    assert "iw" in named
    assert all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name) for name in named)


def test_the_browser_map_build_writes_no_time_of_its_own() -> None:
    """One source makes one archive only if the build's date is fixed (BB-185).

    OpenTAKServer-UI's "build" script runs ts-appversion, which writes
    `versionDate: '${new Date().toISOString()}'` into src/_versions.ts, so two
    builds of one source made two archives. The script runs the steps itself and
    sets that date from the pinned commit.
    """
    build = (ROOT / "tools" / "build-ftx-ui.sh").read_text()
    assert "yarn-4.12.0.cjs build\n" not in build, (
        "the upstream build script stamps the time of the build"
    )
    assert "ts-appversion --git=." in build
    assert "versionDate" in build and "--date=iso-strict-local" in build
    assert build.index('sed "s/versionDate') < build.index("yarn-4.12.0.cjs vite build")
