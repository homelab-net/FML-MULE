"""Run a compressed exercise day on the lab host, breaking it on a schedule.

Usage: inside the dedicated PID and network namespaces, as the CI job does:
  unshare --mount --net --pid --fork --mount-proc --kill-child \
    /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/soak.py \
    --secrets /etc/fml-ftx/ots-admin.env --out /tmp/ftx-soak.json

Synthetic phones stay connected for the whole run, send a position every
--position-seconds and take turns sending All Chat. On a schedule the run
kills one part of the TAK host, or cuts every phone's connection at once.
After RESTART_S it re-runs lab-up.sh, which starts whatever is missing and is
this lab's stand-in for systemd's Restart= (the lab has no service manager).
A phone that loses its connection reconnects after RECONNECT_S, as ATAK and
iTAK do.

It records, for each fault, how long until every phone again sees every other
phone's position; chat sent outside a fault and its recovery, which must all
arrive; any service that stopped when no fault was running; and memory, the
database and the logs every minute, projected to a 12-hour exercise day.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
OS_DIR = HERE.parents[1] / "os" / "ftx-2027-iec"

#: The units' RestartSec (templates/units/*.service: 5s) plus the time
#: lab-up.sh takes to notice; a node's systemd would restart sooner.
RESTART_S = 10
#: ftx-heal.timer's interval on the TAK host; the stand-in waits this long,
#: the worst case, before doing what ftx_heal.py would.
HEAL_INTERVAL_S = 30
#: Seconds a phone waits before reconnecting.
RECONNECT_S = 5
#: A fault not recovered within this many seconds fails the run. Chosen so a
#: participant would see the gap as a pause, not as the system being down.
RECOVERY_LIMIT_S = 180
#: The exercise day the growth figures are projected to, in hours.
DAY_HOURS = 12

#: Process names as `ps -o args` shows them, for memory and crash checks.
SERVICES = {
    "opentakserver": "ots-venv/bin/opentakserver",
    "cot_parser": "ots-venv/bin/cot_parser",
    "eud_handler": "ots-venv/bin/eud_handler",
    "rabbitmq": "beam.smp",
    "postgresql": "postgres -D",
    "nginx": "nginx: master",
}

FAULTS = (
    "eud_handler",
    "cot_parser",
    "opentakserver",
    "rabbitmq",
    "postgresql",
    "phones",
)


# --- decision: what the observations mean (unit-tested) ----------------------


@dataclass
class Log:
    """What the phones saw, as times in seconds from the start."""

    #: (receiver, sender, time) for each position a phone received.
    positions: list[tuple[str, str, float]] = field(default_factory=list)
    #: message id -> (sender, time sent).
    chats_sent: dict[str, tuple[str, float]] = field(default_factory=dict)
    #: (receiver, message id) for each chat a phone received.
    chats_got: list[tuple[str, str]] = field(default_factory=list)
    #: (fault name, time injected).
    faults: list[tuple[str, float]] = field(default_factory=list)
    #: (service, time) for each service found stopped at a sample.
    stopped: list[tuple[str, float]] = field(default_factory=list)
    #: Faults after which lab-up.sh could not start everything again.
    restart_failed: set[str] = field(default_factory=set)


def unseen(log: Log, phones: list[str], after: float) -> list[str]:
    """Pairs, as "receiver<-sender", with no position after the given time."""
    seen = {(r, s) for r, s, at in log.positions if at > after}
    return [
        f"{r}<-{s}" for r in phones for s in phones if r != s and (r, s) not in seen
    ]


def settle_s(fault: str) -> float:
    """Seconds after a fault before a position proves recovery.

    Cut phones, and phones whose connection service was killed, notice within
    a second and reconnect RECONNECT_S later; positions already read from the
    old connections until then prove nothing (a local run scored 0.0 s).
    """
    return RECONNECT_S + 1.0 if fault in ("phones", "eud_handler") else 0.0


def recovery(
    log: Log, phones: list[str], fault_at: float, settle: float = 0.0
) -> float | None:
    """Seconds after fault_at until every phone saw every other one, or None."""
    first: dict[tuple[str, str], float] = {}
    for receiver, sender, at in log.positions:
        if at > fault_at + settle and (receiver, sender) not in first:
            first[(receiver, sender)] = at
    pairs = [(r, s) for r in phones for s in phones if r != s]
    if any(p not in first for p in pairs):
        return None
    return max(first[p] for p in pairs) - fault_at


def analyse(log: Log, phones: list[str], end: float) -> dict[str, Any]:
    """Turn the observations into per-fault results and a verdict."""
    faults = []
    windows = []
    for name, at in sorted(log.faults, key=lambda f: f[1]):
        took = recovery(log, phones, at, settle_s(name))
        faults.append(
            {
                "fault": name,
                "at_s": round(at, 1),
                "recovered_s": None if took is None else round(took, 1),
                "restarted": name not in log.restart_failed,
                "unseen_pairs": [] if took is not None else unseen(log, phones, at),
                "ok": took is not None
                and took <= RECOVERY_LIMIT_S
                and name not in log.restart_failed,
            }
        )
        windows.append((at, at + (took if took is not None else end)))

    def disturbed(t: float) -> bool:
        return any(a <= t <= b for a, b in windows)

    got: dict[str, set[str]] = {}
    for receiver, message in log.chats_got:
        got.setdefault(message, set()).add(receiver)
    clean = {m: s for m, s in log.chats_sent.items() if not disturbed(s[1])}
    missing = {
        m: sorted(set(phones) - {sender} - got.get(m, set()))
        for m, (sender, _at) in clean.items()
    }
    missing = {m: who for m, who in missing.items() if who}
    crashes = [
        {"service": s, "at_s": round(t, 1)} for s, t in log.stopped if not disturbed(t)
    ]
    return {
        "faults": faults,
        "chat": {
            "sent": len(log.chats_sent),
            "sent_outside_faults": len(clean),
            "missing_outside_faults": len(missing),
            # When it was sent says whether a fault caught it on its way.
            "examples": {
                m: {
                    "from": clean[m][0],
                    "at_s": round(clean[m][1], 1),
                    "not_got_by": who,
                }
                for m, who in list(missing.items())[:5]
            },
        },
        "stopped_outside_faults": crashes,
        "ok": bool(faults)
        and all(f["ok"] for f in faults)
        and not missing
        and not crashes
        and len(clean) > 0,
    }


def growth(samples: list[dict[str, Any]], hours: float = DAY_HOURS) -> dict[str, Any]:
    """First and last sample of each figure, and a straight-line day projection."""
    if len(samples) < 2:
        return {}
    first, last = samples[0], samples[-1]
    span_h = (last["at_s"] - first["at_s"]) / 3600
    out = {}
    for key in first:
        if key == "at_s" or key not in last:
            continue
        start, now = first[key], last[key]
        per_h = (now - start) / span_h if span_h else 0
        out[key] = {
            "start": start,
            "end": now,
            "per_hour": round(per_h),
            f"projected_{int(hours)}h": round(start + per_h * hours),
        }
    return out


# --- the lab: phones, faults and samples --------------------------------------


def schedule(minutes: float, faults: tuple[str, ...] = FAULTS) -> list[float]:
    """Spread the faults evenly, leaving a quiet start and end."""
    span = minutes * 60
    step = span / (len(faults) + 1)
    return [step * (i + 1) for i in range(len(faults))]


class Phone(threading.Thread):
    """One synthetic phone: positions, its turn at chat, and reconnection."""

    def __init__(
        self,
        smoke: Any,  # noqa: ANN401 - the lab_smoke module
        host: str,
        cred: tuple[Path, Path],
        name: str,
        run: Run,
    ) -> None:
        """Hold its identity; start() connects."""
        super().__init__(daemon=True)
        self.smoke, self.host, self.cred = smoke, host, cred
        self.name, self.run_ = name, run
        self.uid = str(uuid.uuid4())
        # OTS keeps one device per callsign (UNIQUE), so a callsign from an
        # earlier run on the same database would drop this phone.
        self.callsign = f"SOAK-{name}-{run.run_id}"
        self.cut = threading.Event()
        self.chats: list[str] = []
        self.reconnects = 0

    def run(self) -> None:
        """Stay connected until the run ends."""
        r = self.run_
        while not r.done.is_set():
            try:
                stream = self.smoke.cot_connect(self.host, *self.cred)
            except OSError:
                r.done.wait(RECONNECT_S)
                continue
            reader = self.smoke.EventReader(stream)
            next_position = 0.0
            try:
                while not r.done.is_set() and not reader.closed:
                    if self.cut.is_set():
                        self.cut.clear()
                        break
                    if r.clock() >= next_position:
                        stream.sendall(self.smoke.sa(self.uid, self.callsign, 0.5, 0.5))
                        next_position = r.clock() + r.position_s
                    while self.chats:
                        message = self.chats.pop()
                        stream.sendall(
                            self.smoke.geochat(self.uid, self.callsign, "soak", message)
                        )
                        r.sent(message, self.name)
                    for event in reader.read(1.0):
                        r.observe(self.name, event)
            except OSError:
                pass
            with suppress(OSError):
                stream.close()
            self.reconnects += 1
            r.done.wait(RECONNECT_S)


class Run:
    """The shared clock and log for one soak."""

    def __init__(self, position_s: float, run_id: str = "") -> None:
        """Start the clock."""
        self.run_id = run_id
        self.start = time.monotonic()
        self.position_s = position_s
        self.log = Log()
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.uids: dict[str, str] = {}

    def clock(self) -> float:
        """Seconds since the start."""
        return time.monotonic() - self.start

    def sent(self, message: str, sender: str) -> None:
        """Record a chat as it leaves a phone."""
        with self.lock:
            self.log.chats_sent[message] = (sender, self.clock())

    def observe(self, receiver: str, event: Any) -> None:  # noqa: ANN401
        """Record a position or a chat a phone received."""
        now = self.clock()
        with self.lock:
            if event.get("type") == "a-f-G-U-C":
                sender = self.uids.get(event.get("uid", ""))
                if sender and sender != receiver:
                    self.log.positions.append((receiver, sender, now))
            elif event.get("type") == "b-t-f":
                chat = event.find("detail/__chat")
                if chat is not None and chat.get("messageId"):
                    self.log.chats_got.append((receiver, chat.get("messageId")))


def pids(pattern: str) -> list[int]:
    """Process ids whose full command line contains pattern."""
    out = subprocess.run(  # noqa: S603
        ["pgrep", "-f", "--", pattern],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    return [int(p) for p in out if int(p) != os.getpid()]


def rss_kib(pattern: str) -> int:
    """Resident memory of every matching process, in KiB."""
    total = 0
    for pid in pids(pattern):
        with suppress(OSError):
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1])
    return total


def du_kib(path: str) -> int:
    """Disk use under path, in KiB."""
    out = subprocess.run(  # noqa: S603
        ["du", "-sk", path],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    return int(out[0]) if out else 0


def db_bytes() -> int:
    """Size of the ots database, or -1 while PostgreSQL is down."""
    out = subprocess.run(
        [  # noqa: S607
            "runuser",
            "-u",
            "postgres",
            "--",
            "psql",
            "-Atc",
            "select pg_database_size('ots')",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return int(out) if out.isdigit() else -1


def sample(run: Run) -> dict[str, Any]:
    """One row of memory, database and log figures; note stopped services."""
    row: dict[str, Any] = {"at_s": round(run.clock(), 1)}
    for name, pattern in SERVICES.items():
        kib = rss_kib(pattern)
        row[f"{name}_rss_kib"] = kib
        if kib == 0:
            with run.lock:
                run.log.stopped.append((name, run.clock()))
    row["db_bytes"] = db_bytes()
    row["ots_data_kib"] = du_kib("/var/lib/ots")
    row["logs_kib"] = du_kib("/var/log")
    return row


def inject(name: str, phones: list[Phone]) -> None:
    """Break one part of the host the way a crash or power blip would."""
    if name == "phones":
        for phone in phones:
            phone.cut.set()
        return
    if name == "postgresql":
        cluster = subprocess.run(
            ["pg_lsclusters", "-h"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()[0]
        # pg_ctl --help: "immediate   quit without complete shutdown; will
        # lead to recovery on restart", as a power cut would. pg_ctlcluster
        # passes -m on; --skip-systemctl-redirect as lab-up.sh uses it.
        subprocess.run(  # noqa: S603
            [  # noqa: S607
                "pg_ctlcluster",
                "--skip-systemctl-redirect",
                cluster,
                "main",
                "stop",
                "-m",
                "immediate",
            ],
            check=False,
        )
        return
    for pid in pids(SERVICES[name]):
        with suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        # This run is PID 1 of its namespace, so a daemon that detached
        # (RabbitMQ's beam.smp) is its child once killed, and stays a zombie
        # until reaped. lab-up.sh's `pgrep -x beam.smp` then still finds it
        # and never starts RabbitMQ again (first CI run, 2026-12-18). On a
        # node, systemd is PID 1 and reaps. Not our child: nothing to do.
        with suppress(ChildProcessError):
            os.waitpid(pid, 0)


def lab_up(address: str, domain: str, first: bool) -> bool:
    """Start what is missing; the first run also makes the private names."""
    env = {**os.environ, "FTX_MANAGED_LISTENER": "0"}
    if first:
        env["FTX_PRIVATE_HOSTS"] = "1"
    else:
        env.pop("FTX_PRIVATE_HOSTS", None)
    return (
        subprocess.run(  # noqa: S603
            ["bash", str(HERE / "lab-up.sh"), address, domain],  # noqa: S607
            env=env,
            check=first,
            stdout=subprocess.DEVNULL,
        ).returncode
        == 0
    )


#: Logs shown when a restart fails, so the CI record says why.
DIAGNOSTIC_LOGS = ("/var/log/rabbitmq", "/var/log/fml-ftx-lab", "/var/log/postgresql")


def diagnose() -> None:
    """Print the processes and the end of each service log."""
    ps = subprocess.run(
        ["ps", "-eo", "pid,stat,args"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    keep = ("beam", "epmd", "erl_child", "postgres", "ots-venv", "rabbit")
    print("\n".join(line for line in ps.splitlines() if any(k in line for k in keep)))
    for directory in DIAGNOSTIC_LOGS:
        for log in sorted(Path(directory).glob("*.log")):
            lines = log.read_text("utf-8", "replace").splitlines()[-15:]
            print(f"--- {log}", *lines, sep="\n")


def up_for(pattern: str) -> float | None:
    """Seconds the oldest matching process has run, as systemd's active time."""
    ticks = os.sysconf("SC_CLK_TCK")
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    ages = []
    for pid in pids(pattern):
        with suppress(OSError, IndexError, ValueError):
            stat = Path(f"/proc/{pid}/stat").read_text()
            # proc(5): field 22, starttime, in clock ticks after boot; the
            # fields after the command name in parentheses start at 3.
            start = int(stat.rsplit(")", 1)[1].split()[19]) / ticks
            ages.append(uptime - start)
    return max(ages) if ages else None


def heal_stand_in(address: str, domain: str) -> bool:
    """Do what ftx_heal.py's broker rule does on a node, with processes."""
    sys.path.insert(0, str(OS_DIR))
    import ftx_heal

    if not ftx_heal.broker_restarted(
        up_for(SERVICES["rabbitmq"]), up_for(SERVICES["opentakserver"])
    ):
        return False
    # systemctl restart opentakserver.service; PartOf= carries it to these.
    for name in ("opentakserver", "eud_handler", "cot_parser"):
        inject(name, [])
    time.sleep(RESTART_S)
    return restart(address, domain)


def restart(address: str, domain: str, tries: int = 3, wait: float = 30) -> bool:
    """Re-run lab-up.sh as systemd would keep restarting; False if it never ran."""
    for attempt in range(tries):
        if lab_up(address, domain, first=False):
            return True
        print(f"lab-up.sh failed, attempt {attempt + 1} of {tries}", flush=True)
        diagnose()
        time.sleep(wait)
    return False


def main(argv: list[str]) -> int:
    """Run the soak and write its record; exit 1 unless every check passed."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--secrets", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--phones", type=int, default=8)
    p.add_argument("--minutes", type=float, default=30)
    p.add_argument("--position-seconds", type=float, default=10)
    p.add_argument("--chat-seconds", type=float, default=15)
    p.add_argument(
        "--faults",
        default=",".join(FAULTS),
        help="comma-separated subset of " + ",".join(FAULTS),
    )
    p.add_argument("--address", default="10.77.0.1/16")
    p.add_argument("--domain", default="ftx.lan")
    a = p.parse_args(argv)
    if os.getpid() != 1:
        raise RuntimeError("run inside the dedicated PID and network namespaces")
    a.out.unlink(missing_ok=True)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)  # noqa: S607
    lab_up(a.address, a.domain, first=True)
    sys.path.insert(0, str(HERE))
    import lab_smoke as smoke

    host = f"ots.{a.domain}"
    results = smoke.Results()
    api = smoke.ots_bootstrap.Api("http://127.0.0.1:8081")
    password = smoke.ots_bootstrap.read_secret(a.secrets, "OTS_ADMIN_PASSWORD")
    if not api.login("administrator", password):
        raise RuntimeError("administrator login refused")
    run_id = secrets.token_hex(3)
    names = tuple(f"soak{i}" for i in range(a.phones))
    with tempfile.TemporaryDirectory(prefix="ftx-soak-") as tmp:
        creds = smoke.enroll_clients(api, host, names, run_id, Path(tmp), results)
        if len(creds) != a.phones:
            raise RuntimeError("could not enroll every synthetic phone")
        run = Run(a.position_seconds, run_id)
        phones = [Phone(smoke, host, creds[n], n, run) for n in names]
        run.uids = {ph.uid: ph.name for ph in phones}
        for ph in phones:
            ph.start()
        faults = tuple(f for f in a.faults.split(",") if f)
        if not set(faults) <= set(FAULTS):
            p.error(f"--faults takes {','.join(FAULTS)}")
        plan = list(zip(schedule(a.minutes, faults), faults, strict=True))
        samples = [sample(run)]
        next_sample = 60.0
        next_chat = 30.0
        turn = random.Random(run_id)  # noqa: S311 - who chats next, not a secret
        while run.clock() < a.minutes * 60:
            now = run.clock()
            if plan and now >= plan[0][0]:
                _, name = plan.pop(0)
                with run.lock:
                    run.log.faults.append((name, run.clock()))
                print(f"{now:7.1f}s fault: {name}", flush=True)
                inject(name, phones)
                if name != "phones":
                    time.sleep(RESTART_S)
                    if not restart(a.address, a.domain):
                        with run.lock:
                            run.log.restart_failed.add(name)
                    time.sleep(HEAL_INTERVAL_S)
                    if heal_stand_in(a.address, a.domain):
                        print(f"{run.clock():7.1f}s heal: restarted TAK services")
            if now >= next_chat:
                turn.choice(phones).chats.append(str(uuid.uuid4()))
                next_chat = now + a.chat_seconds
            if now >= next_sample:
                samples.append(sample(run))
                next_sample = now + 60
            time.sleep(0.5)
        end = run.clock()
        run.done.set()
        for ph in phones:
            ph.join(10)
        samples.append(sample(run))
    verdict = analyse(run.log, list(names), end)
    record = {
        "tier": "SIMULATED",
        "scenario": "compressed exercise day with injected faults, lab host",
        "phones": a.phones,
        "minutes": a.minutes,
        "position_seconds": a.position_seconds,
        "chat_seconds": a.chat_seconds,
        "restart_after_s": RESTART_S,
        "reconnect_after_s": RECONNECT_S,
        "recovery_limit_s": RECOVERY_LIMIT_S,
        "reconnects": {ph.name: ph.reconnects for ph in phones},
        **verdict,
        "growth": growth(samples),
        "samples": samples,
    }
    a.out.write_text(json.dumps(record, indent=2) + "\n")
    for f in verdict["faults"]:
        state = "PASS" if f["ok"] else "FAIL"
        print(f"{state}  {f['fault']} at {f['at_s']}s, recovered {f['recovered_s']}s")
        if f["unseen_pairs"]:
            print("      never again saw:", " ".join(f["unseen_pairs"][:20]))
    print(json.dumps(verdict["chat"]))
    print("reconnects:", json.dumps(record["reconnects"]))
    if verdict["stopped_outside_faults"]:
        print("FAIL  stopped outside a fault:", verdict["stopped_outside_faults"])
    return 0 if verdict["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
