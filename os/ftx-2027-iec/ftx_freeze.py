#!/usr/bin/env python3
"""Make the exercise freeze's offline rebuild kit and software bill of materials.

Usage: ftx_freeze.py packages [--pg VERSION]
       ftx_freeze.py kit --out DIR [--arch aarch64|x86_64] [--debs] [--halow DIR]
       ftx_freeze.py sbom --out FILE [--venv DIR ...] [--dpkg-status FILE]

FTX 2027 only. Program Owner, 2026-12-18: pinned TAK packages, an offline
rebuild kit and an SBOM at the freeze (2027-01-19), so a node that dies can be
rebuilt with no internet from exactly what the rehearsal ran, and what ran is
on record.

- ``packages`` lists the Debian packages bootstrap.sh and install.sh install,
  read from those scripts so the list cannot drift from them.
- ``kit`` downloads, into DIR: the TAK host's Python packages for the Pis'
  architecture, each checked against its hash in requirements-ots.txt
  (``wheels/``); the LoRa gateway's (requirements-lora.txt and pytak, pinned
  by version); a git bundle of this repository at HEAD; with ``--debs``, run as
  root on a Debian 13 Pi, the Debian packages and their dependencies
  (``debs/``); with ``--halow``, the HaLow files install.sh takes
  (``halow/``); and SHA256SUMS over all of it.
- ``sbom`` writes a CycloneDX 1.5 JSON inventory of what is installed on the
  node it runs on: the Python packages in each virtual environment and the
  Debian packages dpkg records, with this repository's commit.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import uuid
from datetime import UTC, datetime
from email.parser import Parser
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
INSTALL_SH = HERE / "install.sh"
BOOTSTRAP_SH = HERE / "bootstrap.sh"
OTS_LOCK = HERE / "requirements-ots.txt"
BUILD_LOCK = HERE / "requirements-ots-build.txt"
LORA_LOCK = REPO / "tools" / "requirements-lora.txt"
#: install.sh installs pytak on top of requirements-lora.txt by this name.
PYTAK_VARIABLE = "PYTAK_VERSION"
#: Debian 13's PostgreSQL major version, for install.sh's
#: "postgresql-$PG-postgis-3" when it is not read from the machine.
DEFAULT_PG = "17"
#: Debian 13's Python, which the lock was resolved for (requirements-ots.txt).
PYTHON_VERSION = "3.13"
#: pip download takes exact platform tags, so every glibc level a wheel for a
#: Debian 13 Pi (glibc 2.41) may be tagged with is named.
GLIBC_MINORS = (17, 24, 26, 27, 28, 31, 34, 35, 36, 38, 39, 41)
VENVS = (Path("/opt/fml-ftx/ots-venv"), Path("/opt/fml-ftx/gw-venv"))
DPKG_STATUS = Path("/var/lib/dpkg/status")
COMMIT_FILE = Path("/opt/fml-ftx/repo/COMMIT")
GIT = "/usr/bin/git"
#: What halow-hat/install-on-pi.sh --folder needs, one of each.
HALOW_FILES = ("halow-hat-bundle-*.tar.gz", "halow-programs.tar.gz", "bcf_*.bin")


def scripts() -> str:
    """Return the text of the scripts that install Debian packages."""
    return BOOTSTRAP_SH.read_text() + "\n" + INSTALL_SH.read_text()


def apt_packages(install_sh: str, pg: str = DEFAULT_PG) -> list[str]:
    """Return the packages named on a script's ``apt-get install`` lines."""
    names: list[str] = []
    logical = re.sub(r"\\\n\s*", " ", install_sh)
    for line in logical.splitlines():
        m = re.search(r"apt-get install (.*)", line)
        if not m:
            continue
        for word in m.group(1).split():
            word = word.strip("\"'")
            if word.startswith("-") or not word:
                continue
            if word in {"&&", "||", ";"}:
                break
            names.append(word.replace("$PG", pg))
    return sorted(set(names))


def lock_requirements(lock: str) -> list[str]:
    """Split a hash-pinned requirements file into one requirement per entry."""
    out: list[str] = []
    for entry in re.sub(r"\\\n\s*", " ", lock).splitlines():
        entry = entry.strip()
        if entry and not entry.startswith("#"):
            out.append(entry)
    return out


def platform_args(arch: str) -> list[str]:
    """Pip's ``--platform`` arguments for a Debian 13 machine of ``arch``."""
    args: list[str] = []
    for minor in GLIBC_MINORS:
        args += ["--platform", f"manylinux_2_{minor}_{arch}"]
    return [
        *args,
        "--platform",
        f"manylinux2014_{arch}",
        "--platform",
        f"linux_{arch}",
        "--platform",
        "any",
        "--implementation",
        "cp",
        "--python-version",
        PYTHON_VERSION,
    ]


#: A requirement whose marker names one of these platforms is never installed
#: on a Debian node (the lock is universal; requirements-ots.txt).
OTHER_PLATFORMS = re.compile(r"sys_platform == '(darwin|win32|emscripten|cygwin)'")


def pip_python(venv: Path = VENVS[0]) -> str:
    """Return a Python that has pip: the installed TAK host's, else this one.

    Debian's own python3 ships without pip (python3-pip is a separate
    package), and an installed node always has the TAK host's environment.
    """
    candidate = venv / "bin" / "python"
    return str(candidate) if candidate.exists() else sys.executable


def download_one(requirement: str, dest: Path, arch: str) -> str:
    """Fetch one hash-pinned requirement: a wheel for ``arch``, else its source.

    pip install --help: "--require-hashes  Require a hash to check each
    requirement against". A source package is accepted only by its own hash
    too, and built on the node (install.sh installs gcc and python3-dev on the
    TAK host for exactly these).
    """
    marker = requirement.partition(";")[2].split("--hash")[0]
    if OTHER_PLATFORMS.search(marker) and "linux" not in marker:
        return "other platform"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(requirement + "\n")
        one = f.name
    base = [pip_python(), "-m", "pip", "download", "-q", "--no-deps"]
    base += ["--require-hashes", "-r", one, "-d", str(dest)]
    wheel = subprocess.run(  # noqa: S603 - this interpreter's pip
        [*base, "--only-binary=:all:", *platform_args(arch)],
        capture_output=True,
        check=False,
    )
    if wheel.returncode == 0:
        Path(one).unlink()
        return "wheel"
    source = subprocess.run(  # noqa: S603 - this interpreter's pip
        [*base, "--no-binary=:all:"], capture_output=True, check=False
    )
    Path(one).unlink()
    if source.returncode == 0:
        return "source"
    raise SystemExit(f"cannot download {requirement.split()[0]}")


def release_files(install_sh: str, arch: str) -> list[tuple[str, str, str]]:
    """Return install.sh's pinned release downloads: name, address, SHA-256."""
    v = dict(re.findall(r"^([A-Z0-9_]+)=(\S+)$", install_sh, re.M))
    martin = f"martin-{arch}-unknown-linux-gnu.tar.gz"
    ui = f"{v['FTX_UI']}.zip"
    machine = {"aarch64": "arm64", "x86_64": "amd64"}[arch]
    video = f"mediamtx_v{v['MEDIAMTX_VERSION']}_linux_{machine}.tar.gz"
    return [
        (
            martin,
            "https://github.com/maplibre/martin/releases/download/"
            f"martin-v{v['MARTIN_VERSION']}/{martin}",
            v[f"MARTIN_SHA256_{arch.upper()}"],
        ),
        (
            ui,
            f"{v['FTX_UI_URL']}/{v['FTX_UI']}/{ui}",
            v["FTX_UI_SHA256"],
        ),
        (
            video,
            "https://github.com/bluenviron/mediamtx/releases/download/"
            f"v{v['MEDIAMTX_VERSION']}/{video}",
            v[f"MEDIAMTX_SHA256_{arch.upper()}"],
        ),
        (
            "iconsets.sqlite",
            "https://github.com/brian7704/OpenTAKServer-Installer/raw/"
            f"{v['ICONS_COMMIT']}/iconsets.sqlite",
            v["ICONS_SHA256"],
        ),
    ]


def fetch_checked(url: str, dest: Path, digest: str) -> None:
    """Download ``url`` to ``dest`` and refuse it unless its SHA-256 matches."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:  # noqa: S310 - fixed https release address
        shutil.copyfileobj(r, f)
    if sha256(tmp) != digest:
        tmp.unlink()
        raise SystemExit(f"{dest.name} does not match install.sh's SHA-256")
    tmp.replace(dest)


def deb_download_command(debs: Path, packages: list[str]) -> list[str]:
    """Prepare ``debs`` and return the apt command that fills it.

    With the machine's own package list, apt downloads only what is not
    installed yet, which on a used node is almost nothing. An empty list
    makes it fetch each package and everything it depends on. apt.conf(5):
    "status is the name of the dpkg(1) status file", and Dir::Cache::archives
    is "the location to place downloaded archives". Without the first, the
    kit misses every package already installed.
    """
    (debs / "partial").mkdir(parents=True)
    empty = debs / "partial" / "status"
    empty.write_text("")
    return [
        *("/usr/bin/apt-get", "-q", "-y", "install", "--download-only"),
        *("-o", f"Dir::State::status={empty}"),
        *("-o", f"Dir::Cache::archives={debs}"),
        *packages,
    ]


def sha256(path: Path) -> str:
    """Return a file's SHA-256 as hex."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_sums(root: Path) -> Path:
    """Write SHA256SUMS over every file under ``root``, in sha256sum's format."""
    lines = [
        f"{sha256(p)}  {p.relative_to(root).as_posix()}"
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != "SHA256SUMS"
    ]
    out = root / "SHA256SUMS"
    out.write_text("\n".join(lines) + "\n", "utf-8")
    return out


KIT_README = """FTX 2027 offline rebuild kit, made {made} from commit {commit}.

wheels/      the TAK host's Python packages for {arch}, each checked against
             requirements-ots.txt's hash when it was downloaded
wheels-lora/ the LoRa gateway's Python packages (pinned by version)
debs/        Debian packages and dependencies, when made with --debs on a Pi
halow/       the HaLow kernel, programs and board file, when made with --halow
ftx.bundle   this repository at that commit (git clone ftx.bundle src)
SHA256SUMS   check with: sha256sum -c SHA256SUMS

It holds no keys, passwords or exercise data. Rebuild steps are in
DEPLOYMENT-GUIDE.md section 4, "At the freeze".
"""


def has_driver_fix(bundle: Path) -> bool:
    """Say whether build-bundle.sh patched the driver, as install-on-pi.sh asks."""
    try:
        with tarfile.open(bundle) as tar:
            told = tar.extractfile("./BUNDLE")
            text = told.read().decode() if told else ""
    except (tarfile.TarError, KeyError) as e:
        raise SystemExit(f"{bundle} is not a HaLow bundle: {e}") from e
    return re.search(r"^driver_patches=.", text, re.M) is not None


def copy_halow(source: Path, dest: Path) -> int:
    """Copy the HaLow files ``source``'s SHA256SUMS names; return how many.

    Refuses what install-on-pi.sh --folder would refuse on the day of a rebuild: a
    set that is not complete, or a file that is not as listed.
    """
    sums = source / "SHA256SUMS"
    if not sums.is_file():
        raise SystemExit(f"no SHA256SUMS in {source}")
    listed = [line.split(maxsplit=1) for line in sums.read_text().splitlines() if line]
    names = [(digest, name.lstrip("*")) for digest, name in listed]
    for digest, name in names:
        path = source / name
        if Path(name).name != name or not path.is_file() or sha256(path) != digest:
            raise SystemExit(f"{name} in {source} is missing or changed")
    for wanted in HALOW_FILES:
        if len([n for _digest, n in names if fnmatch.fnmatch(n, wanted)]) != 1:
            raise SystemExit(f"SHA256SUMS in {source} must name one {wanted}")
    bundle = next(n for _digest, n in names if fnmatch.fnmatch(n, HALOW_FILES[0]))
    if not has_driver_fix(source / bundle):
        raise SystemExit(f"{bundle} was built before the driver fix: build it again")
    dest.mkdir()
    for _digest, name in names:
        shutil.copyfile(source / name, dest / name)
    shutil.copyfile(sums, dest / "SHA256SUMS")
    return len(names)


def source_commit(repo: Path) -> str:
    """Return the commit the kit is made from, or say where to run it instead."""
    found = subprocess.run(  # noqa: S603 - fixed program
        [GIT, "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if found.returncode:
        # install.sh copies only the files into /opt/fml-ftx/repo.
        raise SystemExit(
            f"{repo} is not a git copy, so it cannot go into the kit. Run "
            "/opt/fml-ftx/src/os/ftx-2027-iec/ftx_freeze.py instead."
        )
    return found.stdout.strip()


def kit(out: Path, arch: str, debs: bool, halow: Path | None = None) -> dict[str, int]:
    """Download the offline rebuild kit into ``out``; return what it holds."""
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    commit = source_commit(REPO)
    if halow:
        out.mkdir(parents=True, exist_ok=True)
        copy_halow(halow, out / "halow")
    wheels, lora = out / "wheels", out / "wheels-lora"
    wheels.mkdir(parents=True)
    lora.mkdir()
    counts = {"wheel": 0, "source": 0, "other platform": 0}
    for lock in (OTS_LOCK, BUILD_LOCK):
        for req in lock_requirements(lock.read_text("utf-8")):
            counts[download_one(req, wheels, arch)] += 1
    for name, url, digest in release_files(INSTALL_SH.read_text(), arch):
        fetch_checked(url, out / name, digest)
    pytak = re.search(rf"^{PYTAK_VARIABLE}=(\S+)", INSTALL_SH.read_text(), re.M)
    extra = [f"pytak=={pytak.group(1)}"] if pytak else []
    subprocess.run(  # noqa: S603 - this interpreter's pip
        [
            *(pip_python(), "-m", "pip", "download", "-q", "-d", str(lora)),
            *("-r", str(LORA_LOCK), *extra, "--only-binary=:all:"),
            *platform_args(arch),
        ],
        check=True,
    )
    subprocess.run(  # noqa: S603 - fixed program
        [GIT, "-C", str(REPO), "bundle", "create", str(out / "ftx.bundle"), "HEAD"],
        capture_output=True,
        check=True,
    )
    if debs:
        subprocess.run(  # noqa: S603 - fixed program
            deb_download_command(out / "debs", apt_packages(scripts())), check=True
        )
        for leftover in (out / "debs").glob("*"):
            if not leftover.name.endswith(".deb"):
                shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()
    made = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    (out / "README.txt").write_text(
        KIT_README.format(made=made, commit=commit, arch=arch), "utf-8"
    )
    write_sums(out)
    return counts


def venv_packages(venv: Path) -> list[dict[str, str]]:
    """Return name and version of every package installed in a virtual env."""
    found: list[dict[str, str]] = []
    for meta in sorted(venv.glob("lib/python3*/site-packages/*.dist-info/METADATA")):
        msg = Parser().parsestr(meta.read_text("utf-8", "replace"), headersonly=True)
        if msg["Name"] and msg["Version"]:
            found.append({"name": msg["Name"], "version": msg["Version"]})
    return found


def dpkg_packages(status: str) -> list[dict[str, str]]:
    """Return the installed packages in a dpkg status file."""
    found: list[dict[str, str]] = []
    for stanza in status.split("\n\n"):
        fields: dict[str, str] = {}
        for line in stanza.splitlines():
            if line[:1] not in {" ", "\t"} and ":" in line:
                key, _, value = line.partition(":")
                fields[key] = value.strip()
        if fields.get("Status", "").endswith(" installed") and "Package" in fields:
            found.append(
                {
                    "name": fields["Package"],
                    "version": fields.get("Version", ""),
                    "arch": fields.get("Architecture", ""),
                }
            )
    return found


def os_id(os_release: Path = Path("/etc/os-release")) -> str:
    """Return the distribution's ID (debian, ubuntu), for package URLs."""
    try:
        for line in os_release.read_text().splitlines():
            if line.startswith("ID="):
                return line[3:].strip().strip('"') or "debian"
    except OSError:
        pass
    return "debian"


def sbom(
    venvs: list[Path],
    dpkg_status: Path | None,
    commit: str,
    now: datetime,
    distro: str = "debian",
) -> dict:
    """Build a CycloneDX 1.5 document of what is installed."""
    components: list[dict] = []
    for venv in venvs:
        for p in venv_packages(venv):
            name = re.sub(r"[-_.]+", "-", p["name"]).lower()
            components.append(
                {
                    "type": "library",
                    "name": p["name"],
                    "version": p["version"],
                    "purl": f"pkg:pypi/{name}@{p['version']}",
                    "properties": [{"name": "fml:venv", "value": str(venv)}],
                }
            )
    if dpkg_status is not None and dpkg_status.exists():
        for p in dpkg_packages(dpkg_status.read_text("utf-8", "replace")):
            components.append(
                {
                    "type": "application",
                    "name": p["name"],
                    "version": p["version"],
                    "purl": f"pkg:deb/{distro}/{p['name']}@{p['version']}"
                    + (f"?arch={p['arch']}" if p["arch"] else ""),
                }
            )
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "component": {
                "type": "application",
                "name": "fml-mule-ftx-2027-iec",
                "version": commit,
            },
        },
        "components": components,
    }


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["packages", "kit", "sbom"])
    p.add_argument("--pg", default=DEFAULT_PG)
    p.add_argument("--out", type=Path)
    p.add_argument("--arch", default="aarch64", choices=["aarch64", "x86_64"])
    p.add_argument("--debs", action="store_true")
    p.add_argument("--halow", type=Path)
    p.add_argument("--venv", type=Path, action="append")
    p.add_argument("--dpkg-status", type=Path, default=DPKG_STATUS)
    a = p.parse_args(argv)
    if a.command == "packages":
        print("\n".join(apt_packages(scripts(), a.pg)))
        return 0
    if a.out is None:
        p.error(f"{a.command} needs --out")
    if a.command == "kit":
        counts = kit(a.out, a.arch, a.debs, a.halow)
        print(", ".join(f"{v} {k}" for k, v in counts.items()))
        return 0
    commit = COMMIT_FILE.read_text().strip() if COMMIT_FILE.exists() else "unknown"
    doc = sbom(
        [v for v in (a.venv or list(VENVS)) if v.exists()],
        a.dpkg_status,
        commit,
        datetime.now(UTC),
        os_id(),
    )
    a.out.write_text(json.dumps(doc, indent=1) + "\n", "utf-8")
    print(f"{len(doc['components'])} components")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
