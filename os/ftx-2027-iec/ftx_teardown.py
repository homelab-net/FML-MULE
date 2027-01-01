#!/usr/bin/env python3
"""Clear a node after the exercise and put it back in setup mode.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). The FTX audit of
2026-12-14 found no teardown step: after the exercise nothing rotated the CA,
the Wi-Fi passphrase or the radio key, and the TAK history stayed on the host
(CONOPS sections 55 to 57). The Program Owner asked for one on 2026-12-15.

Usage, as root, on every node once the exercise is over:

  ftx_teardown.py plan              list what would be deleted, change nothing
  ftx_teardown.py run --yes [--lab] delete it and restart in setup mode

What it deletes: the TAK server's database (accounts, positions, chat,
markers, device details), OpenTAKServer's data folder (the CA and every
certificate it issued, its settings, uploads and logs), RabbitMQ's queued
messages, the node's deployment and secrets (Wi-Fi passphrase, radio channel
key, administrator password, replica token, the setup Wi-Fi), the standby copy
and split files, the previous status report, the radios heard, the web
server's logs, the DHCP leases and the system journal. It keeps the
installed software, the map files and
ots.env, which holds only the database login and the CA key's password for the
next CA (the old CA key is deleted with the CA).

It then runs install.sh --standard --configure: the node restarts in setup
mode, with a new setup Wi-Fi, open until its password is set, named in
/etc/fml-ftx/setup-wifi.txt. The next exercise's setup page makes a new CA,
Wi-Fi passphrase, radio channel key and administrator password. Participants'
own radios and phones keep what they hold until they are reset by hand.

Nothing here can be undone. It also deletes the exercise record that
ftx_record.py and section 13 leave in /root, which is kept on the host for 30
days after the exercise (Program Owner, 2026-12-18): run it on the host on
day 30, on other nodes when the exercise ends (DEPLOYMENT-GUIDE.md section 13).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

CONF = Path("/etc/fml-ftx")
STATE = Path("/var/lib/fml-ftx")
OTS_HOME = Path("/var/lib/ots")
#: Kept under /etc/fml-ftx: the database role's password, which install.sh
#: does not change once the role exists, and the next CA key's password.
KEEP_CONF = frozenset({"ots.env"})
#: Kept under /var/lib/fml-ftx: map files and the pages built from them.
KEEP_STATE = frozenset({"maps", "www"})
#: Debian's dnsmasq lease file: phones' MAC addresses and host names.
#: dnsmasq(8): "-l, --dhcp-leasefile=<path> Use the specified file to store
#: DHCP lease information." The Debian package's default is this path, and
#: templates/dnsmasq.conf does not set another.
LEASES = Path("/var/lib/misc/dnsmasq.leases")
NGINX_LOGS = Path("/var/log/nginx")
#: Where ftx_record.py and the guide's section 13 commands leave the exercise
#: record (ftx-record-<time>/, ftx-record.dump, ftx-uploads.tar). It is kept
#: on the host 30 days after the exercise (Program Owner, 2026-12-18), and the
#: host's teardown on day 30 deletes it.
RECORDS = Path("/root")
RECORD_NAMES = ("ftx-record", "ftx-uploads.tar")
#: The live camera's recordings (ftx_recordings.py), part of the same record. They
#: are in ftx-video.service's StateDirectory=, which systemd keeps here for a unit
#: with DynamicUser= (systemd.exec(5)), and makes again when the unit next starts.
VIDEO_STATE = Path("/var/lib/private/ftx-video")
#: The password people type into ATAK's Vx plugin (ftx_voice.py), in the same way.
VOICE_STATE = Path("/var/lib/private/ftx-voice")
#: Every unit that writes what is deleted. systemctl(1): "patterns are
#: matched against the primary names of units currently in memory", so the
#: ftx-* pattern stops the node's own units and timers that are loaded.
#: Every name is a pattern, because ``stop`` fails on a plain name that is not
#: installed (exit 5) and a client node has no TAK units.
UNITS = (
    "ngin[x].service",
    "ftx-*",
    "opentakserve[r].service",
    "cot_parse[r].service",
    "eud_handler_ss[l].service",
    "dnsmas[q].service",
)
INSTALL = Path(__file__).resolve().parent / "install.sh"

Run = Callable[[list[str]], None]


@dataclass(frozen=True)
class Plan:
    """What a teardown deletes: whole paths, and log files emptied in place."""

    delete: tuple[Path, ...]
    truncate: tuple[Path, ...]
    ots_installed: bool


def _children(folder: Path, keep: Iterable[str], hidden: bool = True) -> list[Path]:
    if not folder.is_dir():
        return []
    keep = set(keep)
    return sorted(
        p
        for p in folder.iterdir()
        if p.name not in keep and (hidden or not p.name.startswith("."))
    )


def plan(
    conf: Path = CONF,
    state: Path = STATE,
    ots_home: Path = OTS_HOME,
    leases: Path = LEASES,
    nginx_logs: Path = NGINX_LOGS,
    records: Path = RECORDS,
    video_state: Path = VIDEO_STATE,
    voice_state: Path = VOICE_STATE,
) -> Plan:
    """Return the paths a teardown deletes and the logs it empties.

    OpenTAKServer's home keeps its shell dot-files (the ots user's skeleton);
    everything else there is the server's data folder.
    """
    for root in (conf, state, ots_home, nginx_logs, video_state, voice_state):
        if root.is_symlink():
            raise RuntimeError("refusing a linked cleanup directory")
    delete = [
        *_children(conf, KEEP_CONF),
        *_children(state, KEEP_STATE),
        *_children(ots_home, (), hidden=False),
        *_children(video_state, ()),
        *_children(voice_state, ()),
    ]
    # ftx_status.write publishes via a temporary file. Neither report
    # belongs to the next exercise, even when the map files are kept.
    pages = state / "www"
    if pages.is_symlink():
        raise RuntimeError("refusing a linked portal directory")
    for name in ("status.json", ".status.json.tmp"):
        report = pages / name
        if report.is_symlink() or report.exists():
            delete.append(report)
    # The maps stay for the next exercise; its places are downloaded for its
    # own area, so the old ones would only mislead (TBR-DATA-01).
    places = pages / "points"
    if places.is_symlink():
        raise RuntimeError("refusing a linked places directory")
    if places.exists():
        delete.append(places)
    if leases.exists():
        delete.append(leases)
    if records.is_dir() and not records.is_symlink():
        delete.extend(
            p for p in sorted(records.iterdir()) if p.name.startswith(RECORD_NAMES)
        )
    truncate: list[Path] = []
    if nginx_logs.is_dir():
        for p in sorted(nginx_logs.iterdir()):
            # Keep regular log files empty. Unlink a symlink itself.
            if (
                p.suffix == ".log"
                and not p.is_symlink()
                and p.is_file()
                and p.stat().st_nlink == 1
            ):
                truncate.append(p)
            else:
                delete.append(p)
    # install.sh writes ots.env on a standard install, including a standby.
    installed = (conf / "ots.env").is_file() or (ots_home / "config.yml").is_file()
    return Plan(tuple(delete), tuple(truncate), installed)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def run_cmd(cmd: list[str]) -> None:
    """Run one command; a failure stops the teardown."""
    subprocess.run(cmd, check=True)  # noqa: S603 (fixed argument lists)


def teardown(
    build_plan: Callable[[], Plan], run: Run = run_cmd, lab: bool = False
) -> None:
    """Stop the services, clear what they recorded, return to setup mode.

    The order matters: the services stop first so nothing writes while it is
    deleted, and the database and queues go before the files that name them.
    """
    if not lab:
        run(["systemctl", "stop", *UNITS])
    # Writers may create one last archive or lease as they stop.
    p = build_plan()
    required = ["dropdb", "rabbitmqctl"] if p.ots_installed else []
    if not lab:
        required.append("journalctl")
    for command in required:
        if not shutil.which(command):
            raise RuntimeError(f"missing cleanup command: {command}")
    if p.ots_installed or shutil.which("dropdb"):
        # dropdb(1): "--if-exists Do not throw an error if the database does
        # not exist." install.sh creates it again, empty, with PostGIS.
        run(["runuser", "-u", "postgres", "--", "dropdb", "--if-exists", "ots"])
    if p.ots_installed or shutil.which("rabbitmqctl"):
        # rabbitmqctl(8), reset: "Returns a RabbitMQ node to its virgin state
        # ... deletes all persistent messages." OpenTAKServer keeps messages
        # for a phone that is away for up to a day (OTS_RABBITMQ_TTL).
        run(["rabbitmqctl", "stop_app"])
        run(["rabbitmqctl", "reset"])
        run(["rabbitmqctl", "start_app"])
        # The reset forgot this too, and --configure does not set it.
        run([str(INSTALL.with_name("queue-limit.sh"))])
    for path in p.delete:
        _remove(path)
    for path in p.truncate:
        # Never follow a replaced log link or recreate a vanished log.
        fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW)
        try:
            if os.fstat(fd).st_nlink != 1:
                raise RuntimeError("log link count changed during teardown")
            os.ftruncate(fd, 0)
        finally:
            os.close(fd)
    if not lab:
        # journalctl(1): "--vacuum-time= ... Removes the oldest archived
        # journal files until ... the specified ... time" is reached; "--rotate
        # ... marks the currently active journal files as archived", so the
        # vacuum reaches what was just written too.
        run(["journalctl", "--rotate"])
        run(["journalctl", "--vacuum-time=1s"])
    remaining = build_plan()
    if remaining.delete or any(path.stat().st_size for path in remaining.truncate):
        raise RuntimeError("residual exercise files remain; setup not restarted")
    args = [str(INSTALL), "--standard", "--configure"]
    run([*args, "--lab"] if lab else args)


def main(argv: list[str] | None = None) -> int:
    """Command line: plan, or run --yes."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="list what would be deleted")
    r = sub.add_parser("run", help="delete it and restart in setup mode")
    r.add_argument(
        "--yes",
        action="store_true",
        help="confirm removal of exercise records and keys",
    )
    r.add_argument("--lab", action="store_true", help="no systemd, no restart")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        p = plan()
        for path in p.delete:
            print(f"delete   {path}")
        for path in p.truncate:
            print(f"empty    {path}")
        return 0
    if not a.yes:
        print("ftx_teardown: nothing done; add --yes to delete", file=sys.stderr)
        return 2
    teardown(plan, lab=a.lab)
    return 0


if __name__ == "__main__":
    sys.exit(main())
