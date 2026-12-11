"""Fault-inject a disposable isolated container, not the live TAK stack.

TBR-HA-01 / FML-ADR-035 prototype settings from prototype-recovery.conf.

Usage: python3 test/bench/prototype_recovery.py sha256:IMAGE [--baseline-no-restart].
The image is already installed and provides Python and test/touch commands.
This proves native supervision for a synthetic workload only.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

NAME = "fml-recovery-isolated-probe"
UNIT = NAME + ".service"
unit_path = Path(os.environ["XDG_RUNTIME_DIR"]) / "systemd/user" / UNIT
image = sys.argv[1]
assert re.fullmatch(r"sha256:[0-9a-f]{64}", image)
assert not unit_path.exists()
assert subprocess.run(["/usr/bin/podman", "container", "exists", NAME]).returncode == 1  # noqa: S603
recovery = Path(__file__).with_name("prototype-recovery.conf").read_text()
if "--baseline-no-restart" in sys.argv:
    recovery = recovery.replace("Restart=always", "Restart=no")
workload = (
    "import os,time; exec(\"while not os.path.exists('/tmp/exit-clean'): "
    'time.sleep(0.1)")'
)
command = [
    "/usr/bin/podman",
    "run",
    "--rm",
    "--replace",
    "--name",
    NAME,
    "--network",
    "none",
    "--read-only",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--tmpfs",
    "/tmp:rw,noexec,nosuid,size=1m",  # noqa: S108 (private container tmpfs)
    "--health-cmd",
    "test ! -e /tmp/unhealthy",
    "--health-interval",
    "1s",
    "--health-retries",
    "1",
    "--health-on-failure",
    "kill",
    "--sdnotify",
    "healthy",
    "--entrypoint",
    "python",
    image,
    "-c",
    workload,
]
# systemd consumes C-style quoted arguments directly; this is not a shell.
unit_text = (
    recovery
    + "\nType=notify\nNotifyAccess=all\nTimeoutStartSec=30\nTimeoutStopSec=10"
    + "\nExecStop=/usr/bin/podman stop --ignore --time 2 "
    + NAME
    + "\nExecStart="
    + " ".join(json.dumps(argument) for argument in command)
    + "\n"
)
results = []


def state() -> dict[str, str]:
    """Read the native supervisor state."""
    output = subprocess.check_output(  # noqa: S603 (fixed commands, digest input, no shell)
        [
            "/usr/bin/systemctl",
            "--user",
            "show",
            UNIT,
            "-p",
            "ActiveState",
            "-p",
            "SubState",
            "-p",
            "Result",
            "-p",
            "NRestarts",
        ],
        text=True,
    )
    return dict(line.split("=", 1) for line in output.splitlines())


def identity() -> str:
    """Return the disposable container identity and health."""
    result = subprocess.run(  # noqa: S603 (fixed commands, digest input, no shell)
        [
            "/usr/bin/podman",
            "inspect",
            "--format",
            "{{.Id}} {{.State.Health.Status}}",
            NAME,
        ],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def wait_recovery(previous: str) -> tuple[float, str]:
    """Require a new healthy instance before the observation deadline."""
    started = time.monotonic()
    while time.monotonic() - started < 60:
        current = identity()
        if (
            state()["ActiveState"] == "active"
            and current.endswith(" healthy")
            and current != previous
        ):
            return round(time.monotonic() - started, 3), current
        time.sleep(0.5)
    raise AssertionError({"recovery_timeout": state()})


try:
    unit_path.parent.mkdir(parents=True, exist_ok=True)
    unit_path.write_text(unit_text)
    subprocess.run(["/usr/bin/systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["/usr/bin/systemd-analyze", "--user", "verify", UNIT], check=True)  # noqa: S603
    subprocess.run(["/usr/bin/systemctl", "--user", "start", UNIT], check=True)  # noqa: S603
    previous = identity()
    assert previous.endswith(" healthy"), previous
    for fault in ("crash", "clean_exit", "unhealthy", "crash"):
        if fault == "crash":
            subprocess.run(  # noqa: S603 (fixed commands, digest input, no shell)
                ["/usr/bin/podman", "kill", "--signal", "KILL", NAME],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        else:
            marker = "/tmp/exit-clean" if fault == "clean_exit" else "/tmp/unhealthy"  # noqa: S108 (private container tmpfs)  # noqa: S108 (private container tmpfs)
            subprocess.run(  # noqa: S603 (fixed argv, digest input, no shell)
                ["/usr/bin/podman", "exec", NAME, "touch", marker], check=True
            )
        elapsed, previous = wait_recovery(previous)
        result = {
            "fault": fault,
            "recovered_healthy": True,
            "elapsed_s": elapsed,
            "state": state(),
        }
        results.append(result)
        print(json.dumps(result), flush=True)
    subprocess.run(  # noqa: S603 (fixed commands, digest input, no shell)
        ["/usr/bin/podman", "kill", "--signal", "KILL", NAME],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline and state()["ActiveState"] != "failed":
        time.sleep(0.5)
    limited = state()
    configured_cap = int(
        subprocess.check_output(  # noqa: S603 (fixed commands, digest input, no shell)
            [
                "/usr/bin/systemctl",
                "--user",
                "show",
                UNIT,
                "-p",
                "StartLimitBurst",
                "--value",
            ],
            text=True,
        ).strip()
    )
    # Direct restart mode preserves the original failure Result at exhaustion
    # on this systemd build. Assert termination of retrying, not a label.
    assert (
        limited["ActiveState"] == "failed"
        and int(limited["NRestarts"]) == configured_cap
    ), limited
    time.sleep(12)
    assert state() == limited, (limited, state())
    assert (
        subprocess.run(["/usr/bin/podman", "container", "exists", NAME]).returncode == 1  # noqa: S603 (fixed argv, digest input, no shell)
    )
    print(
        json.dumps(
            {"start_limit_stops_retrying": True, "stable_after_s": 12, "state": limited}
        ),
        flush=True,
    )
    subprocess.run(["/usr/bin/systemctl", "--user", "reset-failed", UNIT], check=True)  # noqa: S603
    subprocess.run(["/usr/bin/systemctl", "--user", "start", UNIT], check=True)  # noqa: S603
    assert identity().endswith(" healthy")
    print(
        json.dumps(
            {
                "explicit_administrative_recovery": True,
                "scope": "disposable network-none container",
            }
        ),
        flush=True,
    )
finally:
    subprocess.run(["/usr/bin/systemctl", "--user", "stop", UNIT], check=False)  # noqa: S603
    subprocess.run(  # noqa: S603 (fixed commands, digest input, no shell)
        ["/usr/bin/podman", "rm", "-f", NAME],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    unit_path.unlink(missing_ok=True)
    subprocess.run(["/usr/bin/systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(  # noqa: S603 (fixed commands, digest input, no shell)
        ["/usr/bin/systemctl", "--user", "reset-failed", UNIT],
        check=False,
        stderr=subprocess.DEVNULL,
    )
