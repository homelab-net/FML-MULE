#!/usr/bin/env python3
"""Run, watch and report the FTX 2027 validation test (VALIDATION-TEST.md).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Test tooling, never a
decision a node makes. It reads the steps from VALIDATION-TEST.md, so the guide
and the program cannot drift apart; a unit test checks that every step the
program names is in the guide (test/unit/test_validate.py).

- ``sim`` runs what needs no hardware: the unit tests and script tests of each
  part of the final sprint, each reported PASS, FAIL or NOT RUN with the reason.
  A skipped test is counted as skipped, never as passed. ``--long`` adds the
  twins that need simulated radios or a downloaded program.
- ``mule`` is a read-only check of one real node, over SSH or on the node itself:
  service states, unit settings, files and the status page. Every command it
  sends passes ``read_only()`` first, which refuses anything that could change
  the node.
- ``watch V-NN`` watches one step while a person does it, and says PASS or FAIL.
  Only one step writes anything: V-32 makes test accounts on the TAK server and
  removes every one of them, also when the step fails or is stopped.
- ``record V-NN PASS|FAIL|NOT-RUN`` notes the result of a step done by hand.
- ``report`` makes one markdown page: every step, what passed, failed and was
  not run, with the version (git commit) and the date.

Nothing it prints holds a password or a position: every line goes through
``redact()``. Results are ``SIMULATED`` (sim) or bench notes (mule, watch);
neither is hardware evidence under docs/evidence/README.md.

Usage:
  validate.py sim [--only NAME] [--long] [--venv DIR] [--lora-venv DIR]
  validate.py mule (--host HOST | --local) [--sudo] [--step V-10|V-31|V-65]
  validate.py watch V-NN (--host HOST | --local) [--sudo] [--minutes N]
                   [--expect N] [--ots URL]
  validate.py record V-NN PASS|FAIL|NOT-RUN [--note TEXT]
  validate.py report [--out FILE]
Every subcommand takes --results FILE (default ./ftx-validation-results.jsonl).
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import http.cookiejar
import json
import os
import re
import secrets
import shlex
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
GUIDE = ROOT / "docs" / "experiments" / "ftx-2027-iec" / "VALIDATION-TEST.md"
#: Voice (final sprint part 5) is in this version only if its module is.
VOICE_MODULE = FTX / "ftx_voice.py"
RESULTS = Path("ftx-validation-results.jsonl")
PASS, FAIL, NOT_RUN = "PASS", "FAIL", "NOT RUN"
STATUSES = (PASS, FAIL, NOT_RUN)

# --- Keeping passwords and positions out of everything it prints -------------

#: A key whose value is a secret, in JSON, a config file or a log line.
_SECRET_KEY = (
    r"(?:password|passwd|passphrase|wpa_passphrase|sae_password|psk|secret|"  # noqa: S105
    r"token|api_key|apikey|private_key|nodes_key|key)"
)
_SECRET_JSON = re.compile(rf'("[^"]*{_SECRET_KEY}[^"]*"\s*:\s*)"[^"]*"', re.I)
_SECRET_KV = re.compile(rf"(\b\w*{_SECRET_KEY}\w*\s*[=:]\s*)(\S+)", re.I)
#: A position in JSON, in CoT or in a query string.
_POS_JSON = re.compile(
    r'("(?:lat|lon|lng|latitude|longitude|alt|hae|altitude)"\s*:\s*)-?[\d.]+(?:e-?\d+)?',
    re.I,
)
_POS_ATTR = re.compile(
    r"\b((?:lat|lon|lng|latitude|longitude|hae)\s*=\s*)[\"']?-?[\d.]+[\"']?", re.I
)
#: Two decimal numbers that could be a latitude and a longitude: at least two
#: decimals each, within range. A version such as 2.7.26 has no comma and space.
_POS_PAIR = re.compile(
    r"(?<![\d.])(-?\d{1,2}\.\d{2,})\s*,\s*(-?\d{1,3}\.\d{2,})(?![\d.])"
)


def _pair(m: re.Match[str]) -> str:
    lat, lon = float(m.group(1)), float(m.group(2))
    return "[position]" if abs(lat) <= 90 and abs(lon) <= 180 else m.group(0)


def redact(text: str, known: Iterable[str] = ()) -> str:
    """Return text with passwords, keys and positions taken out."""
    for value in sorted({k for k in known if k}, key=len, reverse=True):
        text = text.replace(value, "[secret]")
    text = _SECRET_JSON.sub(r'\1"[secret]"', text)
    text = _SECRET_KV.sub(r"\1[secret]", text)
    text = _POS_JSON.sub(r'\1"[position]"', text)
    text = _POS_ATTR.sub(r"\1[position]", text)
    return _POS_PAIR.sub(_pair, text)


#: Values this run has learned are secret (the administrator password, test
#: accounts' passwords), taken out of every line wherever they appear.
SECRETS: set[str] = set()


def say(*parts: object, out: Any = None) -> None:  # noqa: ANN401 (a stream)
    """Print one line, with passwords and positions taken out."""
    print(redact(" ".join(str(p) for p in parts), SECRETS), file=out or sys.stdout)


# --- Steps, read from the guide ------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One numbered step of VALIDATION-TEST.md."""

    id: str
    part: str
    title: str
    needs: frozenset[str] = frozenset()


_PART = re.compile(r"^## Part ([A-G])\. (.+)$")
_STEP = re.compile(r"^### (V-\d+)\. (.+)$")
_NEEDS = re.compile(r"^- \*\*Needs:\*\* (.+)$")


def parse_steps(text: str) -> list[Step]:
    """Return the guide's steps in order, each with its part and what it needs."""
    steps: list[Step] = []
    part = ""
    for line in text.splitlines():
        if m := _PART.match(line):
            part = m.group(1)
        elif m := _STEP.match(line):
            steps.append(Step(m.group(1), part, m.group(2)))
        elif (m := _NEEDS.match(line)) and steps:
            last = steps[-1]
            words = {w.strip(" .").lower() for w in m.group(1).split(",")}
            steps[-1] = Step(last.id, last.part, last.title, frozenset(words))
    return steps


def load_steps(path: Path = GUIDE) -> dict[str, Step]:
    """Every step of the guide by its number."""
    return {s.id: s for s in parse_steps(path.read_text("utf-8"))}


def voice_in_version(module: Path = VOICE_MODULE) -> bool:
    """Whether push-to-talk voice (final sprint part 5) is in this version."""
    return module.is_file()


# --- Results -------------------------------------------------------------------


def version(root: Path = ROOT) -> str:
    """Return the git commit this copy of the program runs from, or "unknown"."""
    try:
        out = subprocess.run(  # noqa: S603 (fixed argv)
            ["git", "-C", str(root), "rev-parse", "--short=10", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return out.stdout.strip() or "unknown"


def now_iso() -> str:
    """Return the time now, in UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def record(path: Path, rid: str, status: str, detail: str, where: str) -> dict:
    """Append one result, redacted, to the results file and return it."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    row = {
        "id": redact(rid, SECRETS),
        "status": status,
        "detail": redact(detail, SECRETS),
        "where": redact(where, SECRETS),
        "at": now_iso(),
        "version": version(),
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def read_results(path: Path) -> list[dict]:
    """Every result recorded so far, oldest first; a damaged line is skipped."""
    rows = []
    with contextlib.suppress(OSError):
        for line in path.read_text("utf-8").splitlines():
            with contextlib.suppress(ValueError):
                row = json.loads(line)
                if isinstance(row, dict) and row.get("status") in STATUSES:
                    rows.append(row)
    return rows


# --- sim: what needs no hardware ---------------------------------------------


@dataclass(frozen=True)
class Suite:
    """A group of automatic tests for one step of part A."""

    name: str
    step: str
    kind: str  # "pytest", "node" or "script"
    files: tuple[str, ...]
    venv: str = "dev"  # "dev" or "lora": which environment runs it
    needs: str = ""  # "voice" or "long": run only when that is there or asked


def _u(*names: str) -> tuple[str, ...]:
    return tuple(f"test/unit/{n}" for n in names)


def _t(*names: str) -> tuple[str, ...]:
    return tuple(f"test/ftx-2027-iec/{n}" for n in names)


#: Each part of the final sprint, by the tests that exercise it. The gateway's
#: tests need the Meshtastic client (.venv-lora) or pytest skips them.
SUITES: tuple[Suite, ...] = (
    Suite(
        "lora-gateway",
        "V-1",
        "pytest",
        _u(
            "test_fml_lora_gw.py",
            "test_lora_freeze.py",
            "test_tak_alerts.py",
            "test_lora_load.py",
            "test_medevac.py",
            "test_remote_users.py",
            "test_atak_forwarder.py",
        ),
        venv="lora",
    ),
    Suite("status-rows", "V-1", "pytest", _u("test_ftx_status.py")),
    Suite(
        "joining",
        "V-2",
        "pytest",
        _u(
            "test_ftx_person.py",
            "test_ftx_go.py",
            "test_ftx_places.py",
            "test_ftx_wan.py",
            "test_ftx_presence.py",
            "test_ftx_chats.py",
            "test_ftx_people.py",
            "test_ftx_nginx_pages.py",
        ),
    ),
    Suite(
        "page-scripts",
        "V-2",
        "node",
        _t("phone-check.test.mjs", "patch-ots-map.test.mjs", "portal-status.test.mjs"),
    ),
    Suite(
        "recordings", "V-3", "pytest", _u("test_ftx_recordings.py", "test_ftx_video.py")
    ),
    Suite(
        "small-items",
        "V-4",
        "pytest",
        _u("test_ftx_own_package.py", "test_ftx_render.py", "test_dev_lock.py"),
    ),
    Suite("setup-page", "V-4", "pytest", _u("test_ftx_setup.py")),
    Suite("voice", "V-5", "pytest", _u("test_ftx_voice.py"), needs="voice"),
    Suite(
        "self-repair",
        "V-6",
        "pytest",
        _u("test_ftx_ap_health.py", "test_ftx_ap_left.py", "test_ftx_heal.py"),
    ),
    Suite("radio-setup", "V-6", "pytest", _u("test_ftx_radio.py"), venv="lora"),
    Suite(
        "takeover",
        "V-7",
        "pytest",
        _u("test_ftx_failover.py", "test_ftx_replica.py", "test_ftx_handover.py"),
    ),
    Suite("this-program", "V-8", "pytest", _u("test_validate.py")),
    Suite(
        "radio-twins",
        "V-9",
        "script",
        _t("alert-twin.py", "radio-full-twin.py", "remote-twin.py"),
        venv="lora",
        needs="long",
    ),
    Suite("recording-run", "V-9", "script", _t("recording_run.py"), needs="long"),
)


@dataclass
class Outcome:
    """What one suite did."""

    status: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    detail: str = ""
    failures: list[str] = field(default_factory=list)

    def line(self) -> str:
        """One line for the screen and the results file."""
        counts = f"{self.passed} passed, {self.failed} failed, {self.skipped} skipped"
        extra = f"; {self.detail}" if self.detail else ""
        return f"{counts}{extra}"


_PYTEST_COUNT = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed)")


def judge(passed: int, failed: int, skipped: int, rc: int) -> str:
    """PASS only when something passed and nothing failed; skipped is not passed."""
    if failed or (rc not in (0, 5) and not passed):
        return FAIL
    if not passed:
        return NOT_RUN
    return PASS


def parse_pytest(output: str, rc: int) -> Outcome:
    """Read pytest's summary: counts, and the names of the tests that failed."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "error": 0, "xpassed": 0}
    summary = [
        ln
        for ln in output.splitlines()
        if re.search(r"(passed|failed|skipped|errors?|no tests ran).* in [\d.]+s", ln)
    ]
    for kind_line in summary[-1:]:
        for n, kind in _PYTEST_COUNT.findall(kind_line):
            key = "error" if kind.startswith("error") else kind
            counts[key] = counts.get(key, 0) + int(n)
    failures = [
        ln.split(" ", 1)[1].split(" - ")[0]
        for ln in output.splitlines()
        if ln.startswith(("FAILED ", "ERROR "))
    ]
    failed = counts["failed"] + counts["error"] + counts["xpassed"]
    if rc not in (0, 1, 5) and not failed:
        failed = 1  # pytest itself could not run: an error, not a pass
    status = judge(counts["passed"], failed, counts["skipped"], rc)
    detail = ""
    if status == NOT_RUN:
        detail = "nothing ran" if not counts["skipped"] else "every test was skipped"
    return Outcome(
        status, counts["passed"], failed, counts["skipped"], detail, failures
    )


def parse_node(output: str, rc: int) -> Outcome:
    """Read node --test's closing counts."""

    def count(word: str) -> int:
        m = re.search(rf"^# {word} (\d+)$", output, re.M)
        return int(m.group(1)) if m else 0

    passed, failed = count("pass"), count("fail") + count("cancelled")
    skipped = count("skipped") + count("todo")
    if rc and not failed:
        failed = 1
    failures = re.findall(r"^not ok \d+ - (.+)$", output, re.M)
    return Outcome(
        judge(passed, failed, skipped, rc), passed, failed, skipped, "", failures
    )


Run = Callable[[list[str], dict[str, str], float], tuple[int, str]]


def run_local(argv: list[str], env: dict[str, str], timeout: float) -> tuple[int, str]:
    """Run a test command in the repository; (exit code, output)."""
    try:
        out = subprocess.run(  # noqa: S603 (argv built from SUITES, no shell)
            argv,
            cwd=ROOT,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout:.0f} s"
    except OSError as e:
        return 127, str(e)
    return out.returncode, out.stdout + out.stderr


def run_suite(
    suite: Suite,
    pythons: dict[str, Path],
    long: bool,
    run: Run = run_local,
    voice: Callable[[], bool] = voice_in_version,
    root: Path = ROOT,
) -> Outcome:
    """Run one suite, or say why it was not run."""
    if suite.needs == "voice" and not voice():
        return Outcome(NOT_RUN, detail="voice is not in this version (no ftx_voice.py)")
    if suite.needs == "long" and not long:
        return Outcome(
            NOT_RUN, detail="needs simulated radios or a download; add --long"
        )
    missing = [f for f in suite.files if not (root / f).is_file()]
    if missing:
        return Outcome(
            FAIL, failed=len(missing), detail="missing: " + ", ".join(missing)
        )
    env = {"PYTHONPATH": f"{root / 'os' / 'ftx-2027-iec'}{os.pathsep}{root}"}
    if suite.kind == "node":
        rc, output = run(["node", "--test", *suite.files], env, 900)
        if rc == 127:
            return Outcome(NOT_RUN, detail="node is not installed")
        return parse_node(output, rc)
    python = pythons.get(suite.venv)
    if python is None or not python.is_file():
        hint = (
            "tools/install-deps.sh --only lora"
            if suite.venv == "lora"
            else ("tools/install-deps.sh")
        )
        return Outcome(NOT_RUN, detail=f"no {suite.venv} environment: run {hint}")
    if suite.kind == "pytest":
        argv = [str(python), "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider"]
        rc, output = run([*argv, *suite.files], env, 3600)
        return parse_pytest(output, rc)
    outcomes = [run([str(python), f], env, 1800) for f in suite.files]
    bad = [f for f, (rc, _) in zip(suite.files, outcomes, strict=True) if rc]
    good = len(suite.files) - len(bad)
    return Outcome(FAIL if bad else PASS, good, len(bad), 0, "", bad)


def step_status(outcomes: list[Outcome]) -> str:
    """Pass a step only if every suite of it passed."""
    if any(o.status == FAIL for o in outcomes):
        return FAIL
    if outcomes and all(o.status == PASS for o in outcomes):
        return PASS
    return NOT_RUN


def cmd_sim(a: argparse.Namespace) -> int:
    """Run part A; record each suite and each step."""
    pythons = {
        "dev": Path(a.venv) / "bin" / "python",
        "lora": Path(a.lora_venv) / "bin" / "python",
    }
    chosen = [s for s in SUITES if not a.only or s.name in a.only]
    by_step: dict[str, list[tuple[str, Outcome]]] = {}
    totals = [0, 0, 0]
    for suite in chosen:
        o = run_suite(suite, pythons, a.long)
        by_step.setdefault(suite.step, []).append((suite.name, o))
        totals = [totals[0] + o.passed, totals[1] + o.failed, totals[2] + o.skipped]
        say(f"{o.status:8} {suite.step:5} {suite.name}: {o.line()}")
        for name in o.failures[:10]:
            say(f"         failed: {name}")
        record(a.results, f"sim:{suite.name}", o.status, o.line(), "sim")
    for step, named in by_step.items():
        status = step_status([o for _, o in named])
        detail = "; ".join(f"{name} {o.status}" for name, o in named)
        record(a.results, step, status, detail, "sim")
    say(f"Tests: {totals[0]} passed, {totals[1]} failed, {totals[2]} skipped.")
    say("SIMULATED: fakes and recorded fixtures only, nothing about radios or power.")
    return 1 if totals[1] else 0


# --- Reading a node without changing it --------------------------------------


class ReadOnlyError(RuntimeError):
    """A command that could change the node was refused before it was sent."""


#: The only commands sent to a node, by their first word, and what else they
#: may be given. Each reads; none writes, starts, stops or sets anything.
SYSTEMCTL_READS = frozenset({"show", "is-active", "is-enabled", "cat", "list-units"})
JOURNAL_WRITES = frozenset(
    {
        "--vacuum-size",
        "--vacuum-time",
        "--vacuum-files",
        "--rotate",
        "--flush",
        "--sync",
        "--relinquish-var",
        "--smart-relinquish-var",
        "--setup-keys",
        "--update-catalog",
        "--verify-key",
    }
)
PLAIN_READS = frozenset({"cat", "test", "readlink", "stat", "wdctl"})


def read_only(argv: list[str]) -> list[str]:
    """Return argv if it only reads; raise ReadOnlyError otherwise.

    ``sudo -n`` in front is allowed: it changes who reads, not what is done.
    """
    words = list(argv)
    if words[:2] == ["sudo", "-n"]:
        words = words[2:]
    if not words:
        raise ReadOnlyError("empty command")
    head, rest = os.path.basename(words[0]), words[1:]
    if any(c in w for w in words for c in ";|&><`$\n"):
        raise ReadOnlyError(f"shell characters in {head}")
    if head == "systemctl" and rest and rest[0] in SYSTEMCTL_READS:
        return argv
    if head == "journalctl" and not any(
        w.split("=")[0] in JOURNAL_WRITES for w in rest
    ):
        return argv
    if head in PLAIN_READS:
        return argv
    if head == "date" and rest == ["+%s"]:
        return argv
    if (
        head == "git"
        and len(rest) >= 3
        and rest[0] == "-C"
        and rest[2] in ("rev-parse", "log", "describe")
    ):
        return argv
    raise ReadOnlyError(f"not a read-only command: {head} {' '.join(rest[:1])}")


class Runner(Protocol):
    """Something that runs a read-only command on a node."""

    where: str

    def __call__(self, argv: list[str], timeout: float = 15) -> tuple[int, str]:
        """Run argv; (exit code, standard output)."""
        ...


class NodeRunner:
    """Runs read-only commands on this machine or over SSH."""

    def __init__(self, host: str | None, sudo: bool) -> None:
        """Remember where; nothing is run yet."""
        self.host, self.sudo = host, sudo
        self.where = host or "local"

    def __call__(self, argv: list[str], timeout: float = 15) -> tuple[int, str]:
        """Check argv is read-only, then run it; (exit code, output)."""
        cmd = read_only((["sudo", "-n"] if self.sudo else []) + argv)
        if self.host:
            # ssh joins its arguments with spaces for the remote shell, so each
            # word is quoted; BatchMode never waits for a password on a prompt.
            cmd = ["ssh", "-o", "BatchMode=yes", self.host, shlex.join(cmd)]
        try:
            out = subprocess.run(  # noqa: S603 (read_only() checked it)
                cmd, capture_output=True, text=True, timeout=timeout, check=False
            )
        except subprocess.TimeoutExpired:
            return 124, ""
        except OSError:
            return 127, ""
        return out.returncode, out.stdout


@dataclass
class Finding:
    """One result of a read-only check."""

    name: str
    status: str
    detail: str = ""


def show(run: Runner, unit: str | None, *props: str) -> dict[str, str]:
    """Return systemctl show's properties of a unit (or of systemd itself)."""
    argv = ["systemctl", "show", *([unit] if unit else [])]
    for p in props:
        argv += ["-p", p]
    rc, out = run(argv)
    if rc:
        return {}
    return dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)


def read_json(run: Runner, path: str) -> Any:  # noqa: ANN401 (any JSON)
    """Return a JSON file on the node, or None when it cannot be read."""
    rc, out = run(["cat", path])
    if rc:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def node_facts(run: Runner) -> dict[str, Any]:
    """Return the few facts of node.json the checks need; never the rest."""
    doc = read_json(run, "/etc/fml-ftx/node.json")
    if not isinstance(doc, dict):
        return {}
    return {
        "node": str(doc.get("node", "")),
        "role": str(doc.get("role", "")),
        "lora": bool(doc.get("lora")),
        "ap_interface": str(doc.get("ap_interface", "")),
    }


def installed_units(install: Path = FTX / "install.sh") -> dict[str, list[str]]:
    """Return the units install.sh starts: every node's, the host's, the others'.

    Read from install.sh itself, so a unit added there is checked here too. The
    standby's copy timers, the gateway and the sprint's units are added by
    ``check_mule``, as install.sh adds them under conditions of their own.
    """
    lines = [ln.strip() for ln in install.read_text("utf-8").splitlines()]
    first = next(
        i for i, ln in enumerate(lines) if ln.startswith('units="systemd-networkd')
    )

    def words(line: str) -> list[str]:
        m = re.match(r'^units="(?:\$units )?([^"$]+)"$', line)
        if not m:
            raise ValueError(f"install.sh changed its units list: {line[:60]}")
        return m.group(1).split()

    if (
        lines[first + 1] != 'if [ "$ROLE" = authority ]; then'
        or lines[first + 3] != "else"
    ):
        raise ValueError("install.sh changed the shape of its units list")
    return {
        "all": words(lines[first]),
        "authority": words(lines[first + 2]),
        "client": words(lines[first + 4]),
    }


#: Units added by the final sprint that install.sh starts outside its units list.
SPRINT_UNITS = ("avahi-daemon", "ftx-bridge-filter")
#: The LoRa gateway's settings that BB-121 set (templates/units/ftx-lora-gw.service).
GATEWAY_SETTINGS = {
    "WatchdogUSec": "35s",
    "RestartUSec": "10s",
    "Restart": "always",
    "TimeoutAbortUSec": "10s",
}
#: templates/system-watchdog.conf, B-22.
RUNTIME_WATCHDOG = "15s"
STATUS_JSON = "/var/lib/fml-ftx/www/status.json"
AP_STATE = "/run/fml-ftx-ap.json"
GW_STOPPED = "/var/lib/fml-ftx/gw/stopped.json"
REPO = "/opt/fml-ftx/repo"
#: Installed only on the standby (install.sh).
STANDBY_TIMER = "/etc/systemd/system/ftx-replica-pull.timer"
#: The status page is written every 30 s (ftx-status.timer).
STATUS_FRESH_S = 120


def unit_state(run: Runner, unit: str) -> Finding:
    """Pass a unit that runs, or a oneshot that finished well."""
    p = show(run, unit, "ActiveState", "Result", "Type", "LoadState")
    state = p.get("ActiveState", "")
    name = f"unit {unit}"
    if not p:
        return Finding(name, FAIL, "systemctl gave no answer")
    if p.get("LoadState") == "not-found":
        return Finding(name, FAIL, "not installed")
    if state == "active":
        return Finding(name, PASS, "active")
    if (
        p.get("Type") == "oneshot"
        and state == "inactive"
        and p.get("Result") == "success"
    ):
        return Finding(name, PASS, "ran and finished")
    return Finding(name, FAIL, f"{state or 'unknown'}, result {p.get('Result', '?')}")


def status_page(run: Runner) -> list[Finding]:
    """Each row of the node's status page; only its label and state are shown."""
    doc = read_json(run, STATUS_JSON)
    if not isinstance(doc, dict) or not isinstance(doc.get("checks"), list):
        return [Finding("status page", FAIL, "status.json missing or unreadable")]
    out = []
    rc, now = run(["date", "+%s"])
    try:
        written = datetime.fromisoformat(str(doc.get("checked_at"))).timestamp()
        age = float(now.strip()) - written if not rc else None
    except ValueError:
        age = None
    if age is None or not 0 <= age <= STATUS_FRESH_S:
        out.append(
            Finding("status page is fresh", FAIL, "older than 2 minutes or undated")
        )
    else:
        out.append(Finding("status page is fresh", PASS, f"{age:.0f} s old"))
    for row in doc["checks"]:
        if not isinstance(row, dict):
            continue
        state = row.get("state")
        label = str(row.get("label", "?"))[:80]
        status = PASS if state == "ok" else FAIL
        why = "ok" if state == "ok" else f"{state}: see the note on the status page"
        out.append(Finding(f"row {label}", status, why))
    return out


def check_mule(run: Runner, voice_here: bool | None = None) -> list[Finding]:
    """Every read-only check of one node, in order."""
    facts = node_facts(run)
    if not facts:
        return [Finding("node.json", FAIL, "not readable: is this a MULE? try --sudo")]
    out = [Finding("node", PASS, f"{facts['node']}, role {facts['role']}")]
    # install.sh copies the version without its .git and writes the commit here.
    rc, rev = run(["cat", f"{REPO}/COMMIT"])
    known = not rc and re.fullmatch(r"[0-9a-f]{40}", rev.strip())
    version_row = Finding("version", PASS, rev.strip()[:10])
    out.append(version_row if known else Finding("version", FAIL, "no COMMIT file"))
    units = installed_units()
    role = "authority" if facts["role"] == "authority" else "client"
    names = [*units["all"], *units[role], *SPRINT_UNITS]
    if role == "client" and run(["test", "-e", STANDBY_TIMER])[0] == 0:
        names += ["ftx-replica-pull.timer", "ftx-failover.timer"]
    if facts["lora"]:
        names.append("ftx-lora-gw")
    out += [unit_state(run, u) for u in dict.fromkeys(names)]
    if facts["lora"]:
        got = show(run, "ftx-lora-gw", *GATEWAY_SETTINGS)
        for prop, want in GATEWAY_SETTINGS.items():
            have = got.get(prop, "unknown")
            out.append(
                Finding(
                    f"gateway {prop}",
                    PASS if have == want else FAIL,
                    f"{have}, want {want}",
                )
            )
    else:
        out.append(Finding("gateway settings", NOT_RUN, "this node has no LoRa radio"))
    have = show(run, None, "RuntimeWatchdogUSec").get("RuntimeWatchdogUSec", "unknown")
    status = PASS if have == RUNTIME_WATCHDOG else FAIL
    out.append(Finding("hardware watchdog", status, f"{have}, want {RUNTIME_WATCHDOG}"))
    rc, _ = run(["test", "-e", "/dev/watchdog0"])
    out.append(Finding("watchdog device", FAIL if rc else PASS, "/dev/watchdog0"))
    rc, text = run(["systemctl", "cat", "ftx-ap-health.timer"])
    every = "OnUnitActiveSec=30s" in text
    out.append(
        Finding(
            "Wi-Fi check every 30 s", PASS if every else FAIL, "ftx-ap-health.timer"
        )
    )
    ap = read_json(run, AP_STATE)
    if isinstance(ap, dict):
        ok = ap.get("ok") is True
        restarts = len(ap.get("restarts", []))
        out.append(
            Finding(
                "Wi-Fi taking phones",
                PASS if ok else FAIL,
                f"restarts in 15 min: {restarts}",
            )
        )
    else:
        out.append(Finding("Wi-Fi taking phones", FAIL, f"{AP_STATE} not readable"))
    rc, _ = run(["test", "-x", "/usr/sbin/usbmuxd"])
    out.append(Finding("usbmuxd for iPhones", FAIL if rc else PASS, "BB-135"))
    out += status_page(run)
    if voice_here is None:
        voice_here = run(["test", "-e", f"{REPO}/os/ftx-2027-iec/ftx_voice.py"])[0] == 0
    if voice_here:
        rc, listed = run(
            ["systemctl", "list-units", "--all", "--plain", "--no-legend", "ftx-voice*"]
        )
        units_seen = [ln.split()[0] for ln in listed.splitlines() if ln.strip()]
        out += [unit_state(run, u) for u in units_seen] or [
            Finding("voice units", FAIL, "ftx_voice.py is there but no ftx-voice unit")
        ]
    else:
        out.append(Finding("voice", NOT_RUN, "voice is not in this version"))
    return out


#: The steps that are the read-only check of a node: the host before part B,
#: both nodes before part C, and a fresh install in part D. V-31 is the default.
MULE_STEPS = ("V-10", "V-31", "V-65")
MULE_STEP = "V-31"


def cmd_mule(a: argparse.Namespace) -> int:
    """Check one node without changing it; record every finding."""
    if a.step not in MULE_STEPS:
        say(f"The read-only check is step {', '.join(MULE_STEPS)}, not {a.step}.")
        return 2
    run = NodeRunner(a.host, a.sudo)
    found = check_mule(run)
    for f in found:
        say(f"{f.status:8} {f.name}: {f.detail}")
        record(a.results, f"mule:{run.where}:{f.name}", f.status, f.detail, run.where)
    bad = [f for f in found if f.status == FAIL]
    status = FAIL if bad else PASS
    record(a.results, a.step, status, f"{run.where}: {len(bad)} failed", run.where)
    skipped = sum(1 for f in found if f.status == NOT_RUN)
    say(f"{status}: {len(bad)} of {len(found)} checks failed, {skipped} not run.")
    return 1 if bad else 0


# --- watch: one step, while a person does it ---------------------------------


Clock = Callable[[], float]
Sleep = Callable[[float], None]


@dataclass
class Watch:
    """What a watcher needs: the node, the time, and how long to wait."""

    run: Runner
    minutes: float
    expect: int | None = None
    clock: Clock = time.monotonic
    sleep: Sleep = time.sleep
    tell: Callable[[str], None] = say
    ots: str = "http://127.0.0.1:8081"
    admin_password: Callable[[], str] = lambda: ""


def _poll(w: Watch, every: float) -> Iterator[float]:
    """Yield the seconds since the start, every few seconds, until time is up."""
    start = w.clock()
    while (t := w.clock() - start) <= w.minutes * 60:
        yield t
        w.sleep(every)


#: A stopped process cannot act on systemd's SIGABRT, so it is ended by SIGKILL
#: TimeoutAbortSec= later: 35 s watchdog, 10 s to end it, 10 s before the start,
#: about 55 s (O-21). The pass mark leaves room for the 2 s poll and the last ping.
FREEZE_PASS_S = 75


def watch_gateway_freeze(w: Watch) -> Finding:
    """V-45: a gateway stopped with SIGSTOP is running again in about a minute."""
    props = ("MainPID", "NRestarts", "ActiveState", "WatchdogUSec")
    first = show(w.run, "ftx-lora-gw", *props)
    pid, restarts = first.get("MainPID", "0"), first.get("NRestarts", "")
    if first.get("ActiveState") != "active" or pid in ("", "0"):
        return Finding(
            "gateway freeze", FAIL, "ftx-lora-gw is not running to start with"
        )
    w.tell(f"Watching ftx-lora-gw (pid {pid}). Now stop it: sudo kill -STOP {pid}")
    stopped_at = None
    for t in _poll(w, 2):
        rc, stat = w.run(["cat", f"/proc/{pid}/stat"])
        if stopped_at is None and not rc and re.match(r"^\d+ \(.*\) T ", stat):
            stopped_at = t
            w.tell(f"Stopped at {t:.0f} s; the watchdog should end it within 35 s.")
        now = show(w.run, "ftx-lora-gw", *props)
        if (
            now.get("MainPID", pid) not in (pid, "0")
            and now.get("ActiveState") == "active"
        ):
            if stopped_at is None:
                return Finding(
                    "gateway freeze", FAIL, "restarted, but never seen stopped"
                )
            took = t - stopped_at
            counted = now.get("NRestarts", "") != restarts
            why = read_json(w.run, GW_STOPPED) or {}
            said = why.get("why", "nothing") if isinstance(why, dict) else "nothing"
            ok = took <= FREEZE_PASS_S and counted
            detail = f"running again {took:.0f} s after the stop; recorded as: {said}"
            return Finding("gateway freeze", PASS if ok else FAIL, detail)
    where = "never seen stopped" if stopped_at is None else "not running again in time"
    return Finding("gateway freeze", FAIL, where)


def _journal(w: Watch, unit: str, since_s: float) -> list[dict]:
    """Return the unit's JSON log lines of the last since_s seconds."""
    rc, out = w.run(
        [
            "journalctl",
            "-u",
            unit,
            "--since",
            f"-{int(since_s)}s",
            "-o",
            "cat",
            "--no-pager",
        ],
        timeout=60,
    )
    rows = []
    for line in out.splitlines() if not rc else []:
        with contextlib.suppress(ValueError):
            doc = json.loads(line)
            if isinstance(doc, dict):
                rows.append(doc)
    return rows


def watch_gateway_overnight(w: Watch) -> Finding:
    """V-47: the gateway ran the whole window without a stop; any stop is named."""
    first = show(w.run, "ftx-lora-gw", "NRestarts", "ActiveState")
    if first.get("ActiveState") != "active":
        return Finding(
            "gateway overnight", FAIL, "ftx-lora-gw is not running to start with"
        )
    w.tell(f"Watching ftx-lora-gw for {w.minutes:.0f} minutes. Leave it alone.")
    last = 0.0
    for t in _poll(w, 60):
        last = t
    rows = _journal(w, "ftx-lora-gw", max(last, 60) + 60)
    stuck = [r for r in rows if r.get("ev") == "radio stuck"]
    now = show(w.run, "ftx-lora-gw", "NRestarts", "ActiveState")
    stops = int(now.get("NRestarts", "0") or 0) - int(first.get("NRestarts", "0") or 0)
    wheres = "; ".join(str((r.get("where") or ["?"])[-1])[:120] for r in stuck[-3:])
    if stops == 0 and not stuck and now.get("ActiveState") == "active":
        return Finding("gateway overnight", PASS, f"no stop in {last / 60:.0f} minutes")
    detail = f"{stops} restarts, {len(stuck)} 'radio stuck' lines"
    return Finding(
        "gateway overnight", FAIL, detail + (f"; waited at: {wheres}" if wheres else "")
    )


def watch_ap_repair(w: Watch) -> Finding:
    """V-48: the Wi-Fi check restarts an access point that stopped taking phones."""
    first = read_json(w.run, AP_STATE)
    if not isinstance(first, dict) or first.get("ok") is not True:
        return Finding(
            "Wi-Fi self-repair", FAIL, "the Wi-Fi was not taking phones to start with"
        )
    before = len(first.get("restarts", []))
    iface = node_facts(w.run).get("ap_interface") or "<ap interface>"
    w.tell(
        "Now turn the access point off: "
        f"sudo hostapd_cli -p /run/hostapd -i {iface} disable"
    )
    bad_at = None
    for t in _poll(w, 5):
        state = read_json(w.run, AP_STATE)
        if not isinstance(state, dict):
            continue
        if bad_at is None and state.get("ok") is False:
            bad_at = t
            w.tell(f"Seen not taking phones at {t:.0f} s ({state.get('why', '?')}).")
        if bad_at is not None and state.get("ok") is True:
            restarted = len(state.get("restarts", [])) > before
            took = t - bad_at
            ok = restarted and took <= 150
            detail = f"taking phones again {took:.0f} s after it was seen off"
            if not restarted:
                detail += ", with no restart recorded"
            return Finding("Wi-Fi self-repair", PASS if ok else FAIL, detail)
    return Finding(
        "Wi-Fi self-repair", FAIL, "never seen off" if bad_at is None else "not back"
    )


def watch_hardware_watchdog(w: Watch) -> Finding:
    """V-49: a node whose kernel is stopped on purpose starts again by itself.

    Run from another computer: the node cannot watch itself crash. The person
    times the 15 s from the freeze to the restart by the screen or the LEDs.
    """
    rc, boot = w.run(["cat", "/proc/sys/kernel/random/boot_id"])
    if rc or not boot.strip():
        return Finding(
            "hardware watchdog", FAIL, "the node does not answer to start with"
        )
    name = node_facts(w.run).get("node", "")
    w.tell("Now stop the kernel on the node, as the step says, and time it.")
    lost_at = None
    for t in _poll(w, 3):
        rc, now = w.run(["cat", "/proc/sys/kernel/random/boot_id"], timeout=5)
        if rc and lost_at is None:
            lost_at = t
            w.tell(f"No answer since {t:.0f} s.")
        if not rc and now.strip() and now.strip() != boot.strip():
            same = node_facts(w.run).get("node", "") == name
            wd = show(w.run, None, "RuntimeWatchdogUSec").get("RuntimeWatchdogUSec")
            gap = t - (lost_at if lost_at is not None else t)
            ok = same and wd == RUNTIME_WATCHDOG
            detail = f"started again, answering {gap:.0f} s after it went silent"
            detail += f"; same node: {'yes' if same else 'no'}; watchdog {wd}"
            return Finding("hardware watchdog", PASS if ok else FAIL, detail)
    return Finding("hardware watchdog", FAIL, "no new start seen in time")


def watch_emergency_answers(w: Watch) -> Finding:
    """V-17: each emergency and each end heard on LoRa got one answer from this node."""
    if w.expect is None:
        return Finding(
            "emergency answers", NOT_RUN, "give --expect N: emergencies plus ends"
        )
    w.tell(f"Watching for {w.minutes:.0f} minutes. Send the emergencies and ends now.")
    last = 0.0
    for t in _poll(w, 30):
        last = t
    rows = _journal(w, "ftx-lora-gw", max(last, 60) + 60)
    # The gateway marks each answer it sends (BB-171); other chats are not counted.
    answers = sum(1 for r in rows if r.get("ev") == "tak->lora" and r.get("answer"))
    repeats = sum(
        1 for r in rows if "repeat of an emergency" in str(r.get("reason", ""))
    )
    ok = answers == w.expect
    detail = (
        f"{answers} answers sent, {w.expect} expected; {repeats} repeats not answered"
    )
    return Finding("emergency answers", PASS if ok else FAIL, detail)


# People: the one place this program writes, and it cleans up after itself.


class Api(Protocol):
    """OpenTAKServer's web API, as far as the account step needs it."""

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        """POST JSON; (status, decoded body)."""
        ...

    def get(self, path: str) -> Any:  # noqa: ANN401 (any JSON)
        """GET JSON."""
        ...


class OtsApi:
    """A cookie-holding JSON client for OpenTAKServer's web API."""

    def __init__(self, base: str) -> None:
        """Remember the base URL; nothing connects yet."""
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        """POST JSON; (status, decoded body)."""
        req = urllib.request.Request(  # noqa: S310 (the administrator's own URL)
            self.base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=15) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, {}

    def get(self, path: str) -> Any:  # noqa: ANN401 (any JSON)
        """GET JSON."""
        with self.opener.open(self.base + path, timeout=15) as r:
            return json.loads(r.read() or b"null")


#: Test accounts start with this, so a person can tell them apart and find any
#: that a killed run left behind (the step says how).
TEST_PREFIX = "VALTEST"


class People:
    """Test accounts made for one step, every one removed on the way out."""

    def __init__(self, api: Api) -> None:
        """Nothing is made yet."""
        self.api = api
        self.made: list[str] = []

    def __enter__(self) -> People:
        """Start the step."""
        return self

    def add(self) -> str:
        """Make one test account with a random password nobody is shown."""
        name = f"{TEST_PREFIX}{secrets.token_hex(3).upper()}"
        password = secrets.token_urlsafe(12)
        SECRETS.add(password)
        self.made.append(name)  # before the call: it may exist if the call fails
        status, _ = self.api.post(
            "/api/user/add",
            {
                "username": name,
                "password": password,
                "confirm_password": password,
                "roles": ["user"],
            },
        )
        if status != 200:
            raise RuntimeError(f"the TAK server refused a test account (HTTP {status})")
        return name

    def names(self) -> set[str]:
        """Every account name the TAK server lists."""
        roster = self.api.get("/api/users/all")
        if not isinstance(roster, list):
            raise RuntimeError("the TAK server gave no account list")
        return {str(u.get("username")) for u in roster if isinstance(u, dict)}

    def remove_all(self) -> list[str]:
        """Remove every account this run made; return any still there."""
        for name in list(self.made):
            with contextlib.suppress(OSError, ValueError, RuntimeError):
                self.api.post("/api/user/delete", {"username": name})
        try:
            left = sorted(set(self.made) & self.names())
        except (OSError, ValueError, RuntimeError):
            left = list(self.made)
        self.made = left
        return left

    def __exit__(self, *_: object) -> None:
        """Remove what was made, whatever happened in the step."""
        left = self.remove_all()
        if left:
            say("Could not remove test accounts: " + ", ".join(left), out=sys.stderr)
            say(
                "Remove them on the setup page, or run this step again.", out=sys.stderr
            )


def watch_accounts(w: Watch, api: Api | None = None) -> Finding:
    """V-32: the TAK host takes a new account, lists it, and removes it."""
    api = api or OtsApi(w.ots)
    password = w.admin_password()
    SECRETS.add(password)
    status, _ = api.post(
        "/api/login", {"username": "administrator", "password": password}
    )
    if status != 200:
        return Finding(
            "accounts", FAIL, f"the administrator sign-in was refused (HTTP {status})"
        )
    with People(api) as people:
        made = [people.add() for _ in range(2)]
        listed = set(made) <= people.names()
    left = people.made
    if left:
        return Finding(
            "accounts", FAIL, "test accounts left behind: " + ", ".join(left)
        )
    ok = listed
    detail = (
        "two test accounts made, listed and removed" if ok else "made but not listed"
    )
    return Finding("accounts", PASS if ok else FAIL, detail)


WATCHERS: dict[str, Callable[[Watch], Finding]] = {
    "V-17": watch_emergency_answers,
    "V-32": watch_accounts,
    "V-45": watch_gateway_freeze,
    "V-47": watch_gateway_overnight,
    "V-48": watch_ap_repair,
    "V-49": watch_hardware_watchdog,
}
#: Minutes each watcher waits by default.
WATCH_MINUTES = {"V-17": 20, "V-32": 1, "V-45": 3, "V-47": 480, "V-48": 5, "V-49": 5}


def cmd_watch(a: argparse.Namespace) -> int:
    """Watch one step and record PASS or FAIL."""
    steps = load_steps()
    if a.step not in steps:
        say(f"{a.step} is not a step of {GUIDE.name}.")
        return 2
    if a.step not in WATCHERS:
        say(f"{a.step} is done by hand: 'validate.py record {a.step} PASS' notes it.")
        return 2
    step = steps[a.step]
    if "voice" in step.needs and not voice_in_version():
        record(a.results, a.step, NOT_RUN, "voice is not in this version", "watch")
        say(f"NOT RUN  {a.step}: voice is not in this version.")
        return 0

    def ask_password() -> str:
        return os.environ.get("FTX_ADMIN_PASSWORD") or getpass.getpass(
            "Administrator password (not shown): "
        )

    w = Watch(
        run=NodeRunner(a.host, a.sudo),
        minutes=a.minutes or WATCH_MINUTES[a.step],
        expect=a.expect,
        ots=a.ots,
        admin_password=ask_password,
    )
    say(f"{a.step}. {step.title}")
    f = WATCHERS[a.step](w)
    record(a.results, a.step, f.status, f.detail, w.run.where)
    say(f"{f.status}: {f.detail}")
    return 0 if f.status == PASS else 1


def cmd_record(a: argparse.Namespace) -> int:
    """Note the result of a step done by hand."""
    status = a.status.upper().replace("-", " ")
    steps = load_steps()
    if a.step not in steps:
        say(f"{a.step} is not a step of {GUIDE.name}.")
        return 2
    if status not in STATUSES:
        say("The result is PASS, FAIL or NOT-RUN.")
        return 2
    row = record(a.results, a.step, status, a.note or "", "by hand")
    say(f"{row['status']}  {a.step}: {row['detail']}")
    return 0


# --- report ----------------------------------------------------------------------


def report(rows: list[dict], steps: dict[str, Step], voice: bool, today: str) -> str:
    """One markdown page: every step, its latest result, and the totals."""
    latest: dict[str, dict] = {}
    for row in rows:
        latest[row["id"]] = row
    versions = sorted({r.get("version", "unknown") for r in rows}) or [version()]
    counts = {PASS: 0, FAIL: 0, NOT_RUN: 0}
    lines = [
        "# FTX 2027 validation report",
        "",
        f"- Made: {today}",
        f"- Version of the program: {version()}",
        f"- Versions the results were recorded with: {', '.join(versions)}",
        f"- Voice in this version: {'yes' if voice else 'no, its steps are not run'}",
        "",
        "Results are `SIMULATED` (part A) or bench notes. None is hardware evidence",
        "until it is written up under `docs/evidence/` and accepted by the Program",
        "Owner.",
        "",
    ]
    body = []
    part = None
    for step in steps.values():
        if step.part != part:
            part = step.part
            body += [
                "",
                f"## Part {part}",
                "",
                "| Step | Result | When | Note |",
                "| --- | --- | --- | --- |",
            ]
        row = latest.get(step.id)
        if "voice" in step.needs and not voice:
            status, when, note = NOT_RUN, "", "voice is not in this version"
        elif row is None:
            status, when, note = NOT_RUN, "", ""
        else:
            status, when, note = row["status"], row["at"], row["detail"]
        counts[status] += 1
        note = redact(str(note), SECRETS).replace("|", "/")[:160]
        body.append(f"| {step.id} {step.title} | {status} | {when} | {note} |")
    lines.append(
        f"Steps: {counts[PASS]} passed, {counts[FAIL]} failed, "
        f"{counts[NOT_RUN]} not run."
    )
    sims = [r for r in latest.values() if r["id"].startswith("sim:")]
    if sims:
        body += [
            "",
            "## Automatic suites",
            "",
            "| Suite | Result | Counts |",
            "| --- | --- | --- |",
        ]
        body += [f"| {r['id'][4:]} | {r['status']} | {r['detail']} |" for r in sims]
    mules = [r for r in latest.values() if r["id"].startswith("mule:")]
    if mules:
        body += ["", "## Read-only node checks", ""]
        body += ["| Node | Check | Result | Detail |", "| --- | --- | --- | --- |"]
        for r in mules:
            _, where, name = r["id"].split(":", 2)
            detail = str(r["detail"]).replace("|", "/")
            body.append(f"| {where} | {name} | {r['status']} | {detail} |")
    return redact("\n".join(lines + body) + "\n", SECRETS)


def cmd_report(a: argparse.Namespace) -> int:
    """Write the report page."""
    page = report(
        read_results(a.results), load_steps(), voice_in_version(), now_iso()[:10]
    )
    if a.out:
        Path(a.out).write_text(page, "utf-8")
        say(f"Wrote {a.out}")
    else:
        sys.stdout.write(page)
    return 0


def stop(*_: object) -> None:
    """Turn SIGTERM into KeyboardInterrupt, so every ``with`` block ends."""
    raise KeyboardInterrupt


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--results", type=Path, default=RESULTS)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sim", help="run what needs no hardware")
    s.add_argument("--only", nargs="*", help="suite names")
    s.add_argument("--long", action="store_true", help="also the simulated-radio twins")
    s.add_argument("--venv", default=str(ROOT / ".venv"))
    s.add_argument("--lora-venv", default=str(ROOT / ".venv-lora"))
    for name in ("mule", "watch"):
        m = sub.add_parser(name)
        if name == "watch":
            m.add_argument("step")
            m.add_argument("--minutes", type=float)
            m.add_argument("--expect", type=int)
            m.add_argument("--ots", default="http://127.0.0.1:8081")
        else:
            m.add_argument("--step", default=MULE_STEP, help="V-10, V-31 or V-65")
        where = m.add_mutually_exclusive_group(required=True)
        where.add_argument("--host", help="ssh destination, as in ssh HOST")
        where.add_argument("--local", action="store_true")
        m.add_argument("--sudo", action="store_true", help="read as root with sudo -n")
    r = sub.add_parser("record")
    r.add_argument("step")
    r.add_argument("status")
    r.add_argument("--note")
    o = sub.add_parser("report")
    o.add_argument("--out")
    a = p.parse_args(argv)
    # A stop by the system, as by the keyboard, still runs People.__exit__.
    signal.signal(signal.SIGTERM, stop)
    handler = {
        "sim": cmd_sim,
        "mule": cmd_mule,
        "watch": cmd_watch,
        "record": cmd_record,
        "report": cmd_report,
    }[a.cmd]
    return handler(a)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
