"""Tests for the validation program (test/ftx-2027-iec/validate.py, sprint part 7).

The program is tested as its guide asks: it says FAIL when something is broken on
purpose, it removes every test account it makes, it never prints a password or a
position, and ``mule`` only reads (every command goes to a fake node that refuses
anything else). The guide's trace table is checked too: every open backlog item
and every gap of 2026-12-30 has a row, and every file, test and step it names
exists.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "validate", ROOT / "test" / "ftx-2027-iec" / "validate.py"
)
assert _spec is not None and _spec.loader is not None
v = importlib.util.module_from_spec(_spec)
sys.modules["validate"] = v
_spec.loader.exec_module(v)

DOCS = ROOT / "docs" / "experiments" / "ftx-2027-iec"
GUIDE_TEXT = v.GUIDE.read_text("utf-8")
#: Made-up values only: the test place of the handoff, a password nobody uses.
LAT, LON = "39.2000", "-98.4000"
PASSWORD = "not-a-real-pw-7Qx"  # noqa: S105 (a made-up value the output must not show)


# --- A node that only answers reads --------------------------------------------


class WriteAttempted(AssertionError):
    """The program sent a command that was not a read."""


#: Words that change a node. The fake refuses any command holding one, on top of
#: the program's own check, so a mistake in read_only() cannot hide here.
WRITES = re.compile(
    r"(?:^|\s)(start|stop|restart|reload|kill|enable|disable|mask|rm|mv|cp|tee|dd|"
    r"reboot|poweroff|\S*sysrq-trigger|hostapd_cli|--vacuum\S*|-s)(?=\s|=|$)"
)


class FakeNode:
    """A MULE as the program sees it: files, units, a journal and a clock."""

    def __init__(self) -> None:
        """Start as a healthy host with a LoRa radio, at time 0."""
        self.t = 0.0
        self.where = "fake"
        self.seen: list[list[str]] = []
        self.node = {
            "node": "mule-1",
            "role": "authority",
            "lora": True,
            "ap_interface": "wlan0",
            "admin_password": PASSWORD,
            "lat": float(LAT),
        }
        self.units: dict[str, dict[str, str]] = {}
        self.gateway = {
            "WatchdogUSec": "35s",
            "RestartUSec": "10s",
            "Restart": "always",
            "TimeoutAbortUSec": "10s",
            "MainPID": "100",
            "NRestarts": "0",
        }
        self.runtime_watchdog = "15s"
        self.ap = {"ok": True, "why": "taking phones", "checked": 0, "restarts": []}
        self.rows = [
            {"label": "Wi-Fi taking phones", "state": "ok"},
            {"label": "TAK server process", "state": "ok"},
            {"label": "Storage", "state": "ok", "note": f"near {LAT}, {LON}"},
        ]
        self.status_age = 20
        self.files: dict[str, str] = {}
        self.journal: list[dict[str, Any]] = []
        self.boot_id = "boot-a"
        self.answering = True
        self.hook: Callable[[FakeNode], None] = lambda node: None

    # The clock the watchers use.
    def clock(self) -> float:
        """Return the fake monotonic time."""
        return self.t

    def sleep(self, s: float) -> None:
        """Let time pass, and let the scenario change the node."""
        self.t += s
        self.hook(self)

    def status_json(self) -> str:
        """Return the status page as ftx_status.write makes it."""
        written = 1_800_000_000 - self.status_age
        stamp = v.datetime.fromtimestamp(written, v.UTC).isoformat(timespec="seconds")
        return json.dumps({"node": "mule-1", "checked_at": stamp, "checks": self.rows})

    def __call__(self, argv: list[str], timeout: float = 15) -> tuple[int, str]:
        """Answer one command, refusing every one that is not a read."""
        v.read_only(argv)
        if WRITES.search(" ".join(argv)):
            raise WriteAttempted(argv)
        self.seen.append(list(argv))
        if argv[:2] == ["sudo", "-n"]:
            argv = argv[2:]
        if not self.answering:
            return 255, ""
        head, rest = argv[0], argv[1:]
        if head == "cat":
            return self.cat(rest[0])
        if head == "date":
            return 0, "1800000000\n"
        if head == "test":
            path = rest[-1]
            return (
                (0, "") if path in ("/dev/watchdog0", "/usr/sbin/usbmuxd") else (1, "")
            )
        if head == "git":
            return 128, ""  # the installed copy has no .git (install.sh)
        if head == "journalctl":
            return 0, "".join(json.dumps(r) + "\n" for r in self.journal)
        if head == "systemctl":
            return self.systemctl(rest)
        return 1, ""

    def cat(self, path: str) -> tuple[int, str]:
        """Return a file the program reads."""
        files = {
            "/etc/fml-ftx/node.json": json.dumps(self.node),
            v.STATUS_JSON: self.status_json(),
            v.AP_STATE: json.dumps(self.ap),
            "/proc/sys/kernel/random/boot_id": self.boot_id + "\n",
            f"{v.REPO}/COMMIT": "abc1234567" + "0" * 30 + "\n",
            **self.files,
        }
        return (0, files[path]) if path in files else (1, "")

    def systemctl(self, rest: list[str]) -> tuple[int, str]:
        """Answer show, cat and list-units."""
        verb = rest[0]
        if verb == "cat":
            return 0, "[Timer]\nOnBootSec=60s\nOnUnitActiveSec=30s\n"
        if verb == "list-units":
            return 0, ""
        props = [rest[i + 1] for i, w in enumerate(rest) if w == "-p"]
        target = rest[1] if len(rest) > 1 and rest[1] != "-p" else None
        if target is None:
            values = {"RuntimeWatchdogUSec": self.runtime_watchdog}
        elif target == "ftx-lora-gw":
            values = {"ActiveState": "active", "Result": "success", **self.gateway}
        else:
            values = self.units.get(
                target, {"ActiveState": "active", "Result": "success", "Type": "simple"}
            )
            values = {"LoadState": "loaded", **values}
        return 0, "".join(f"{p}={values[p]}\n" for p in props if p in values)


def watch(node: FakeNode, minutes: float = 5, **kw: Any) -> Any:  # noqa: ANN401
    """Return a Watch on the fake node with its fake clock, telling nobody."""
    return v.Watch(
        run=node, minutes=minutes, clock=node.clock, sleep=node.sleep,
        tell=lambda s: None, **kw,
    )  # fmt: skip


def failed(findings: list[Any]) -> set[str]:
    """Return the names of the findings that failed."""
    return {f.name for f in findings if f.status == v.FAIL}


# --- mule: read-only, and FAIL when something is broken ------------------------


def test_a_healthy_node_passes_and_every_command_only_reads() -> None:
    node = FakeNode()
    found = v.check_mule(node, voice_here=False)
    assert failed(found) == set()
    assert {f.name for f in found} >= {
        "gateway WatchdogUSec",
        "hardware watchdog",
        "Wi-Fi check every 30 s",
        "row Wi-Fi taking phones",
        "unit ftx-hostapd",
        "unit opentakserver",
        "unit avahi-daemon",
    }
    assert node.seen, "the fake saw no commands"
    # BB-191: the report names the version the node really runs.
    assert [f.detail for f in found if f.name == "version"] == ["abc1234567"]


@pytest.mark.parametrize(
    ("break_it", "expected"),
    [
        (lambda n: n.gateway.update(WatchdogUSec="3min"), "gateway WatchdogUSec"),
        (lambda n: n.files.update({f"{v.REPO}/COMMIT": "unknown\n"}), "version"),
        (lambda n: setattr(n, "runtime_watchdog", "0"), "hardware watchdog"),
        (lambda n: n.rows.append({"label": "Meshtastic gateway", "state": "bad"}),
         "row Meshtastic gateway"),
        (lambda n: n.rows.append({"label": "Node clock", "state": "unknown"}),
         "row Node clock"),
        (lambda n: setattr(n, "status_age", 600), "status page is fresh"),
        (lambda n: n.ap.update(ok=False), "Wi-Fi taking phones"),
        (lambda n: n.units.update(
            {"ftx-hostapd": {"ActiveState": "failed", "Result": "exit-code"}}),
         "unit ftx-hostapd"),
        (lambda n: n.units.update({"nginx": {"LoadState": "not-found"}}), "unit nginx"),
    ],
)  # fmt: skip
def test_mule_fails_what_was_broken_on_purpose(
    break_it: Callable[[FakeNode], None], expected: str
) -> None:
    node = FakeNode()
    break_it(node)
    assert expected in failed(v.check_mule(node, voice_here=False))


def test_a_node_without_a_radio_is_not_held_to_the_gateway_settings() -> None:
    node = FakeNode()
    node.node["lora"] = False
    found = {f.name: f.status for f in v.check_mule(node, voice_here=False)}
    assert found["gateway settings"] == v.NOT_RUN
    assert "unit ftx-lora-gw" not in found


def test_voice_is_not_run_when_it_is_not_in_the_version() -> None:
    found = {f.name: f for f in v.check_mule(FakeNode(), voice_here=False)}
    assert found["voice"].status == v.NOT_RUN


@pytest.mark.parametrize(
    "argv",
    [
        ["systemctl", "restart", "ftx-hostapd"],
        ["systemctl", "stop", "ftx-lora-gw"],
        ["systemctl", "kill", "ftx-lora-gw"],
        ["systemctl", "enable", "x"],
        ["sudo", "-n", "systemctl", "start", "x"],
        ["kill", "-STOP", "100"],
        ["rm", "-f", "/run/fml-ftx-ap.json"],
        ["tee", "/proc/sysrq-trigger"],
        ["sh", "-c", "cat /etc/fml-ftx/node.json"],
        ["cat", "/etc/passwd;reboot"],
        ["date", "-s", "2027-01-23"],
        ["journalctl", "--vacuum-time=1s"],
        ["hostapd_cli", "-i", "wlan0", "disable"],
        ["git", "-C", "/opt/fml-ftx/repo", "checkout", "main"],
        ["sudo", "systemctl", "show"],
        [],
    ],
)
def test_read_only_refuses_anything_that_could_change_the_node(argv: list[str]) -> None:
    with pytest.raises(v.ReadOnlyError):
        v.read_only(argv)


def test_the_node_runner_refuses_before_anything_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[list[str]] = []

    def fake_run(cmd: list[str], **_: Any) -> Any:  # noqa: ANN401
        sent.append(cmd)
        return type("Done", (), {"returncode": 0, "stdout": "ok"})()

    monkeypatch.setattr(v.subprocess, "run", fake_run)
    runner = v.NodeRunner("mule-test", sudo=True)
    with pytest.raises(v.ReadOnlyError):
        runner(["systemctl", "restart", "nginx"])
    assert sent == []
    assert runner(["systemctl", "show", "nginx", "-p", "ActiveState"]) == (0, "ok")
    assert sent[0][:3] == ["ssh", "-o", "BatchMode=yes"]
    assert sent[0][-1] == "sudo -n systemctl show nginx -p ActiveState"


def test_the_units_are_read_from_install_sh() -> None:
    units = v.installed_units()
    assert "ftx-hostapd" in units["all"]
    assert "ftx-ap-health.timer" in units["all"]
    assert "opentakserver" in units["authority"]
    assert "ftx-map-sync.timer" in units["client"]
    assert "opentakserver" not in units["client"]


def test_the_gateway_settings_match_its_unit_file() -> None:
    unit = (v.FTX / "templates" / "units" / "ftx-lora-gw.service").read_text("utf-8")
    assert "\nWatchdogSec=35s\n" in unit
    assert "\nRestartSec=10s\n" in unit
    assert "\nRestart=always\n" in unit
    assert "\nTimeoutAbortSec=10s\n" in unit
    conf = (v.FTX / "templates" / "system-watchdog.conf").read_text("utf-8")
    assert f"\nRuntimeWatchdogSec={v.RUNTIME_WATCHDOG}\n" in conf


# --- Never a password or a position ---------------------------------------------


def test_redact_takes_out_passwords_and_positions_and_leaves_the_rest() -> None:
    text = (
        f'{{"admin_password": "{PASSWORD}", "lat": {LAT}, "lon": {LON}}} '
        f'wpa_passphrase={PASSWORD} <point lat="{LAT}" lon="{LON}" hae="9.0"/> '
        f"near {LAT}, {LON}; firmware 2.7.26, watchdog 35s, 21 of 40 packets"
    )
    out = v.redact(text)
    assert PASSWORD not in out
    assert LAT not in out and LON not in out
    assert "2.7.26" in out and "35s" in out and "21 of 40" in out
    assert v.redact("hello sekrit123", ["sekrit123"]) == "hello [secret]"


def test_mule_never_prints_a_password_or_a_position(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    node = FakeNode()
    node.rows.append({"label": f"Near {LAT}, {LON}", "state": "bad"})
    monkeypatch.setattr(v, "NodeRunner", lambda host, sudo: node)
    results = tmp_path / "r.jsonl"
    assert v.main(["--results", str(results), "mule", "--host", "mule-test"]) == 1
    printed = capsys.readouterr().out + results.read_text()
    report = v.report(v.read_results(results), v.load_steps(), False, "2027-01-03")
    for text in (printed, report):
        assert PASSWORD not in text
        assert LAT not in text and LON not in text
    assert "FAIL" in printed


# --- watch: PASS when the step worked, FAIL when it did not ---------------------


def freeze_scenario(stop_at: float, back_after: float | None) -> FakeNode:
    """Stop the gateway at stop_at and start it again back_after seconds later."""
    node = FakeNode()

    def hook(n: FakeNode) -> None:
        if n.t >= stop_at:
            n.files["/proc/100/stat"] = "100 (python) T 1 100"
        if back_after is not None and n.t >= stop_at + back_after:
            n.gateway.update(MainPID="200", NRestarts="1")
            n.files[v.GW_STOPPED] = json.dumps({"why": "the gateway stood still"})

    node.files["/proc/100/stat"] = "100 (python) S 1 100"
    node.hook = hook
    return node


def test_the_freeze_drill_passes_when_the_gateway_is_back_in_about_a_minute() -> None:
    f = v.watch_gateway_freeze(watch(freeze_scenario(10, 56)))
    assert f.status == v.PASS, f.detail
    assert "the gateway stood still" in f.detail


@pytest.mark.parametrize("back_after", [None, 80])
def test_the_freeze_drill_fails_when_the_gateway_is_late_or_never_back(
    back_after: float | None,
) -> None:
    f = v.watch_gateway_freeze(watch(freeze_scenario(10, back_after), minutes=3))
    assert f.status == v.FAIL


def test_the_overnight_run_fails_on_any_stop_and_names_where_it_waited() -> None:
    node = FakeNode()

    def hook(n: FakeNode) -> None:
        if n.t >= 600:
            n.gateway["NRestarts"] = "1"
            n.journal = [{"ev": "radio stuck", "where": ["mesh_interface.py:1234"]}]

    node.hook = hook
    f = v.watch_gateway_overnight(watch(node, minutes=20))
    assert f.status == v.FAIL
    assert "mesh_interface.py:1234" in f.detail
    assert v.watch_gateway_overnight(watch(FakeNode(), minutes=20)).status == v.PASS


def ap_scenario(off_at: float, back_at: float | None, restarted: bool) -> FakeNode:
    """Turn the access point off at off_at; it takes phones again at back_at."""
    node = FakeNode()

    def hook(n: FakeNode) -> None:
        if n.t >= off_at:
            n.ap.update(ok=False, why="the access point is DISABLED")
        if back_at is not None and n.t >= back_at:
            n.ap.update(ok=True, why="taking phones")
            if restarted:
                n.ap["restarts"] = [n.t]

    node.hook = hook
    return node


def test_the_wifi_self_repair_passes_when_it_restarts_the_access_point() -> None:
    f = v.watch_ap_repair(watch(ap_scenario(10, 75, restarted=True)))
    assert f.status == v.PASS, f.detail


@pytest.mark.parametrize(
    ("back_at", "restarted"), [(None, False), (75, False), (400, True)]
)
def test_the_wifi_self_repair_fails_without_a_restart_or_when_late(
    back_at: float | None, restarted: bool
) -> None:
    f = v.watch_ap_repair(watch(ap_scenario(10, back_at, restarted), minutes=8))
    assert f.status == v.FAIL


def test_the_hardware_watchdog_passes_on_a_new_start_of_the_same_node() -> None:
    node = FakeNode()

    def hook(n: FakeNode) -> None:
        n.answering = not 10 <= n.t < 70
        if n.t >= 70:
            n.boot_id = "boot-b"

    node.hook = hook
    assert v.watch_hardware_watchdog(watch(node)).status == v.PASS
    never = FakeNode()
    never.hook = lambda n: setattr(n, "answering", n.t < 10)
    assert v.watch_hardware_watchdog(watch(never)).status == v.FAIL


def answers(count: int) -> list[dict[str, Any]]:
    """Return log lines for count answers, with callsigns it must not print."""
    answer = {"ev": "tak->lora", "kind": "chat", "sender": "mule-1", "to": "ALPHA"}
    chat = {"ev": "tak->lora", "kind": "chat", "sender": "mule-1", "to": "All Chat"}
    return [{**answer, "answer": True}] * count + [
        chat,
        {"ev": "lora->tak", "kind": "cot", "sender": "ALPHA"},
    ]


@pytest.mark.parametrize(("sent", "status"), [(20, "PASS"), (19, "FAIL"), (21, "FAIL")])
def test_every_emergency_and_end_gets_one_answer(sent: int, status: str) -> None:
    node = FakeNode()
    node.journal = answers(sent)
    f = v.watch_emergency_answers(watch(node, minutes=2, expect=20))
    assert f.status == status
    assert "ALPHA" not in f.detail


# --- People it makes, it removes -----------------------------------------------


class FakeOts:
    """OpenTAKServer's account API, in memory."""

    def __init__(self, refuse_delete: bool = False, list_fails_after: int = 99) -> None:
        """Start with one real person the program must leave alone."""
        self.users = {"ALPHA"}
        self.refuse_delete = refuse_delete
        self.lists_left = list_fails_after
        self.passwords: list[str] = []

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        """Sign in, add or delete."""
        if path == "/api/login":
            return (200 if body["password"] == PASSWORD else 401), {}
        if path == "/api/user/add":
            self.users.add(body["username"])
            self.passwords.append(body["password"])
            return 200, {}
        if path == "/api/user/delete" and not self.refuse_delete:
            self.users.discard(body["username"])
            return 200, {}
        return 403, {}

    def get(self, path: str) -> Any:  # noqa: ANN401
        """List every account, until told to fail."""
        self.lists_left -= 1
        if self.lists_left < 0:
            raise OSError("the server stopped answering")
        return [{"username": u, "active": True} for u in sorted(self.users)]


def account_watch() -> Any:  # noqa: ANN401
    return watch(FakeNode(), minutes=1, admin_password=lambda: PASSWORD)


def test_the_account_step_removes_every_account_it_made(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ots = FakeOts()
    f = v.watch_accounts(account_watch(), api=ots)
    assert f.status == v.PASS, f.detail
    assert ots.users == {"ALPHA"}
    assert len(ots.passwords) == 2
    out = capsys.readouterr()
    for pw in [PASSWORD, *ots.passwords]:
        assert pw not in out.out + out.err + f.detail


def test_accounts_are_removed_even_when_the_step_breaks_half_way() -> None:
    ots = FakeOts(list_fails_after=0)  # the listing fails; removal still runs
    with pytest.raises(OSError):
        v.watch_accounts(account_watch(), api=ots)
    assert ots.users == {"ALPHA"}


def test_a_test_account_that_could_not_be_removed_is_a_failure_by_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ots = FakeOts(refuse_delete=True)
    f = v.watch_accounts(account_watch(), api=ots)
    assert f.status == v.FAIL
    left = ots.users - {"ALPHA"}
    assert len(left) == 2 and all(n.startswith(v.TEST_PREFIX) for n in left)
    printed = capsys.readouterr().err
    assert all(n in printed for n in left)
    assert not any(pw in printed for pw in ots.passwords)


def test_a_refused_administrator_sign_in_makes_no_account() -> None:
    ots = FakeOts()
    w = watch(FakeNode(), minutes=1, admin_password=lambda: "wrong")
    assert v.watch_accounts(w, api=ots).status == v.FAIL
    assert ots.users == {"ALPHA"}


# --- sim: skipped is never passed -----------------------------------------------


@pytest.mark.parametrize(
    ("output", "rc", "status", "counts"),
    [
        ("12 passed in 1.0s", 0, "PASS", (12, 0, 0)),
        ("===== 12 passed, 3 skipped in 1.0s =====", 0, "PASS", (12, 0, 3)),
        ("===== 40 skipped in 1.0s =====", 0, "NOT RUN", (0, 0, 40)),
        ("FAILED a.py::t - x\n== 1 failed, 9 passed in 1s ==", 1, "FAIL", (9, 1, 0)),
        ("===== 1 error in 1s =====", 2, "FAIL", (0, 1, 0)),
        ("ERROR collecting", 4, "FAIL", (0, 1, 0)),
        ("===== no tests ran in 0.1s =====", 5, "NOT RUN", (0, 0, 0)),
    ],
)  # fmt: skip
def test_pytest_results_are_read_without_counting_a_skip_as_a_pass(
    output: str, rc: int, status: str, counts: tuple[int, int, int]
) -> None:
    o = v.parse_pytest(output, rc)
    assert (o.status, (o.passed, o.failed, o.skipped)) == (status, counts)


def test_node_test_results_are_read() -> None:
    o = v.parse_node("# pass 5\n# fail 1\n# skipped 2\nnot ok 3 - draws\n", 1)
    assert (o.status, o.passed, o.failed, o.skipped, o.failures) == (
        v.FAIL, 5, 1, 2, ["draws"]
    )  # fmt: skip


def test_a_suite_is_not_run_without_its_environment_or_voice(tmp_path: Path) -> None:
    def never(*_: object) -> tuple[int, str]:
        raise AssertionError("nothing should run")

    gw = next(s for s in v.SUITES if s.venv == "lora" and s.kind == "pytest")
    o = v.run_suite(gw, {"lora": tmp_path / "none" / "python"}, False, run=never)
    assert o.status == v.NOT_RUN and "install-deps.sh --only lora" in o.detail
    voice = next(s for s in v.SUITES if s.needs == "voice")
    o = v.run_suite(voice, {}, False, run=never, voice=lambda: False)
    assert o.status == v.NOT_RUN and "voice" in o.detail
    long = next(s for s in v.SUITES if s.needs == "long")
    assert v.run_suite(long, {}, False, run=never).status == v.NOT_RUN


def test_a_suite_that_fails_is_reported_as_failed_with_its_tests(
    tmp_path: Path,
) -> None:
    python = tmp_path / "python"
    python.write_text("")
    suite = next(s for s in v.SUITES if s.name == "status-rows")

    def run(argv: list[str], env: dict[str, str], timeout: float) -> tuple[int, str]:
        assert "os/ftx-2027-iec" in env["PYTHONPATH"]
        return (
            1,
            "FAILED test/unit/test_ftx_status.py::test_x - boom\n= 1 failed in 1s =",
        )

    o = v.run_suite(suite, {"dev": python}, False, run=run)
    assert o.status == v.FAIL
    assert o.failures == ["test/unit/test_ftx_status.py::test_x"]
    assert v.step_status([o, v.Outcome(v.PASS, 3)]) == v.FAIL
    assert v.step_status([v.Outcome(v.PASS, 3), v.Outcome(v.NOT_RUN)]) == v.NOT_RUN


# --- The guide and the program agree --------------------------------------------


STEPS = v.parse_steps(GUIDE_TEXT)


def test_the_steps_are_numbered_once_in_order_in_parts_a_to_g() -> None:
    ids = [s.id for s in STEPS]
    assert ids == [f"V-{n}" for n in range(1, len(ids) + 1)]
    assert sorted({s.part for s in STEPS}) == list("ABCDEFG")


def test_every_step_says_what_to_do_what_happens_its_pass_mark_and_result() -> None:
    blocks = re.split(r"^### ", GUIDE_TEXT, flags=re.M)[1:]
    assert len(blocks) == len(STEPS)
    for block in blocks:
        name = block.split("\n", 1)[0]
        for field in ("- **Do:**", "- **Expect:**", "- **Pass:**", "- **Result:**"):
            assert field in block, f"{name} has no {field}"


def test_every_step_the_program_names_is_in_the_guide() -> None:
    ids = {s.id for s in STEPS}
    named = {*v.WATCHERS, *v.MULE_STEPS, *(s.step for s in v.SUITES)}
    assert named <= ids
    assert set(v.WATCH_MINUTES) == set(v.WATCHERS)
    for sid, watcher in v.WATCHERS.items():
        title = next(s.title for s in STEPS if s.id == sid)
        assert f"validate.py watch {sid}" in GUIDE_TEXT, f"{sid} {title}"
        assert watcher.__doc__ and watcher.__doc__.startswith(sid)
    for sid in v.MULE_STEPS:
        assert (
            "validate.py mule" in GUIDE_TEXT.split(f"### {sid}. ", 1)[1].split("###")[0]
        )


def test_the_voice_steps_are_marked_so_they_are_skipped_without_voice() -> None:
    voice = [s for s in STEPS if "voice" in s.needs]
    assert voice, "no step is marked as needing voice"
    assert all("voice" in s.title.lower() or "Vx" in s.title for s in voice)
    page = v.report([], {s.id: s for s in STEPS}, False, "2027-01-03")
    for s in voice:
        assert (
            f"| {s.id} {s.title} | NOT RUN |  | voice is not in this version |" in page
        )


def test_every_file_a_suite_runs_exists() -> None:
    for suite in v.SUITES:
        if suite.needs == "voice":
            continue
        for f in suite.files:
            assert (ROOT / f).is_file(), f"{suite.name}: {f}"


def test_the_report_has_the_version_the_date_and_every_step(tmp_path: Path) -> None:
    results = tmp_path / "r.jsonl"
    v.record(results, "V-1", v.PASS, "sim suites", "sim")
    v.record(results, "V-45", v.FAIL, f"back after 90 s near {LAT}, {LON}", "mule-1")
    page = v.report(v.read_results(results), v.load_steps(), False, "2027-01-03")
    assert "- Made: 2027-01-03" in page
    assert f"- Versions the results were recorded with: {v.version()}" in page
    assert "| V-1 " in page and "| PASS |" in page
    assert "| V-45 " in page and "| FAIL |" in page
    assert LAT not in page
    assert f"{len(STEPS) - 2} not run" in page


# --- The trace table ------------------------------------------------------------


def trace_rows() -> dict[str, list[str]]:
    """Return the trace table of the guide, by its first cell."""
    part = GUIDE_TEXT.split("## What each step covers", 1)[1]
    rows = {}
    for line in part.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 4 and not cells[0].startswith("-"):
            rows[cells[0]] = cells[1:]
    rows.pop("Item", None)
    return rows


def open_backlog() -> set[str]:
    """Every backlog item that no row of the register strikes out or closes."""
    rows: dict[str, list[tuple[str, str]]] = {}
    text = (DOCS / "VERIFICATION-AND-BACKLOG.md").read_text("utf-8")
    for line in text.splitlines():
        m = re.match(r"^\| (B-\d+) \| (.*)\|([^|]*)\|([^|]*)\|\s*$", line)
        if m:
            rows.setdefault(m.group(1), []).append(
                (m.group(2).strip(), m.group(3).strip())
            )
    return {
        b
        for b, found in rows.items()
        if not any(desc.startswith("~~") or prio == "Closed" for desc, prio in found)
    }


def gaps() -> list[str]:
    """Return the first cells of the gap table of 2026-12-30 in the handoff."""
    text = (DOCS / "FINAL-SPRINT-HANDOFF.md").read_text("utf-8")
    table = text.split("| Gap | What was seen | Part |", 1)[1].split("\n\n", 1)[0]
    return [
        ln.split("|")[1].strip() for ln in table.splitlines()[2:] if ln.startswith("|")
    ]


def test_every_open_backlog_item_and_every_gap_has_a_row() -> None:
    rows = trace_rows()
    items = {cell.split(" ", 1)[0] for cell in rows if cell.startswith("B-")}
    assert open_backlog() - items == set()
    for gap in gaps():
        assert f"Gap: {gap}" in rows, gap


_REF = re.compile(r"`([^`]+)`")


def test_every_file_test_and_step_in_the_table_resolves() -> None:
    ids = {s.id for s in STEPS}
    for item, (code, tests, steps) in trace_rows().items():
        for cell in (code, tests, steps):
            assert cell, f"{item}: an empty cell"
        for cell in (code, tests):
            if cell.startswith("None"):
                continue
            refs = _REF.findall(cell)
            assert refs, f"{item}: no file named in {cell!r}"
            for ref in refs:
                path, _, name = ref.partition("::")
                assert (ROOT / path).is_file(), f"{item}: {path} does not exist"
                if name:
                    source = (ROOT / path).read_text("utf-8")
                    assert re.search(
                        rf"^\s*(async )?def {re.escape(name)}\b", source, re.M
                    ) or (re.search(rf"test\(['\"]{re.escape(name)}", source)), (
                        f"{item}: {name} is not in {path}"
                    )
        if not steps.startswith("None"):
            named = set(re.findall(r"V-\d+", steps))
            assert named and named <= ids, f"{item}: {steps}"
