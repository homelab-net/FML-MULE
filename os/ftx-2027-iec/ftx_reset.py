#!/usr/bin/env python3
"""Start the exercise again with new secrets after a mule is lost.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Program Owner's sprint plan,
2026-12-28, item 3. Whoever has a lost host or standby can read its card: the
Wi-Fi password, the mesh and LoRa keys, the administrator password and the key
that signs every TAK account. This replaces all of them on the host that is left.

Usage, as root, on the TAK host:

  ftx_reset.py plan          say what changes, change nothing
  ftx_reset.py run --yes     ask for a new administrator password, save the
                             exercise record, then change it all and restart

The administrator page offers the same under "A mule is lost" (begin_from_page).

It keeps the maps, the software, the exercise's name and its settings. Everyone
joins again: phones get a new file, radios scan a new code, other mules a new
join code. What is on the lost card stays readable.

Losing power: before the new settings are stored in JOURNAL nothing has changed,
and the mule starts as it was. From then on fml-reset.service finishes the work at
each start, before any Wi-Fi, mesh, LoRa or TAK service, and tries again until it
succeeds. So no service ever runs on a mix of old and new.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftx_record  # noqa: E402
import ftx_setup  # noqa: E402
import ftx_teardown  # noqa: E402
from ftx_durable import publish_record, sync_directory  # noqa: E402

CONF = Path("/etc/fml-ftx")
#: Outside CONF, which is emptied. install.sh deletes it once the new settings
#: are installed, just before it restarts the node.
JOURNAL = Path("/etc/fml-ftx-reset/wanted.json")
#: Not named ftx-*: the cleanup stops every unit with such a name.
UNIT = "fml-reset.service"
RECORDS = Path("/root")
#: RabbitMQ's data and nothing else (Debian's package; its cookie is one level up).
QUEUES = Path("/var/lib/rabbitmq/mnesia")
BROKER = "rabbitmq-server.service"
#: Between two tries of a step that failed, such as a database not up yet.
RETRY_S = 30.0
Run = Callable[[list[str]], None]


class ResetError(Exception):
    """Something to tell the administrator; nothing was changed."""


def new_settings(conf: Path, admin_password: str, wifi: str = "") -> dict[str, Any]:
    """Return this exercise's settings with every secret made again.

    ``wifi`` is the new Wi-Fi password when the setup page has already shown it.
    """
    import yaml

    deployment, node = (
        yaml.safe_load((conf / name).read_text("utf-8"))
        for name in ("deployment.yml", "node.yml")
    )
    if node.get("role") != "authority" or (conf / ftx_setup.SETUP_MARKER).exists():
        raise ResetError("run this on the TAK host of an exercise")
    old = ftx_setup.read_env_file(conf / "ots-admin.env").get("OTS_ADMIN_PASSWORD")
    if admin_password == old:
        raise ResetError(
            "choose a different administrator password: the lost one has it"
        )
    try:
        fresh, _, secrets = ftx_setup.host_config(
            deployment["name"], deployment["wifi"]["ssid"], admin_password
        )
    except ftx_setup.SetupError as e:
        raise ResetError(str(e)) from e
    if wifi:
        if not re.fullmatch(rf"[A-Za-z0-9]{{{ftx_setup.WIFI_PSK_LENGTH}}}", wifi):
            raise ResetError("the new Wi-Fi password is not one this page made")
        secrets = {**secrets, "WIFI_PSK": wifi}
    # Joining nodes are told apart by it, so a lost one's code means nothing now.
    return {
        "deployment": {**deployment, "mesh_id": fresh["mesh_id"]},
        "node": node,
        "secrets": secrets,
    }


def begin(
    admin_password: str,
    conf: Path = CONF,
    journal: Path = JOURNAL,
    records: Path = RECORDS,
    save: Callable[[Path], object] = ftx_record.export,
    wifi: str = "",
) -> tuple[Path, str]:
    """Save the record, then store the new settings; return record and Wi-Fi password.

    Storing them is the point of no return, and one rename does it.
    """
    if journal.exists():
        raise ResetError("a reset is already under way")
    wanted = new_settings(conf, admin_password, wifi)
    record = records / time.strftime("ftx-record-%Y%m%d-%H%M%S-lost", time.gmtime())
    try:
        save(record)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise ResetError(
            f"the exercise record could not be saved ({type(e).__name__})"
        ) from e
    journal.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    publish_record(journal, json.dumps(wanted))
    sync_directory(journal.parent)
    return record, wanted["secrets"]["WIFI_PSK"]


def start_unit() -> None:
    """Start the service that does the work; it outlives whoever asked."""
    subprocess.run(  # noqa: S603 (fixed arguments)
        ["/usr/bin/systemctl", "start", "--no-block", UNIT], check=True
    )


def begin_from_page(
    conf: Path,
    asked: dict[str, Any],
    begin: Callable[..., tuple[Path, str]] = begin,
    start: Callable[[], None] = start_unit,
) -> str | None:
    """Do what the setup page asked for; return why nothing changed, or None."""
    try:
        record, _ = begin(str(asked["password"]), conf, wifi=str(asked["wifi"]))
    except ResetError as e:
        return f"nothing changed, {e}"
    except (OSError, KeyError, TypeError) as e:
        why = f"the new settings could not be stored ({type(e).__name__})"
        return f"nothing changed, {why}"
    print(f"reset: record saved in {record}; starting again")
    try:
        start()
    except (OSError, subprocess.CalledProcessError):
        # Past the point of no return: the next start does the work.
        return "it is under way, and goes on when this mule is switched off and on"
    return None


def leftovers(plan: Callable[..., ftx_teardown.Plan] = ftx_teardown.plan) -> Any:  # noqa: ANN401
    """Return what the end-of-exercise cleanup deletes, less the record and places."""
    full = plan(records=Path("/nonexistent"))
    keep = tuple(p for p in full.delete if p.name != "points")
    return ftx_teardown.Plan(keep, full.truncate, full.ots_installed)


def finish(
    conf: Path = CONF,
    journal: Path = JOURNAL,
    run: Run = ftx_teardown.run_cmd,
    plan: Callable[[], Any] = leftovers,
    queues: Path = QUEUES,
) -> None:
    """Clear the old exercise and install the stored settings. Safe to repeat."""
    wanted = json.loads(journal.read_text("utf-8"))
    run(["systemctl", "stop", *ftx_teardown.UNITS, "wpa_supplicant@*", BROKER])
    found = plan()
    run(["runuser", "-u", "postgres", "--", "dropdb", "--if-exists", "ots"])
    # Not "rabbitmqctl reset", which needs a broker that runs. A power cut just
    # after one left empty files, and the broker never started again on them
    # (virtual node, 2026-12-29).
    for path in queues.iterdir() if queues.is_dir() else ():
        ftx_teardown._remove(path)
    run(["systemctl", "start", BROKER])
    run([str(HERE / "queue-limit.sh")])
    for path in found.delete:
        ftx_teardown._remove(path)
    ftx_setup.write_conf(conf, wanted["deployment"], wanted["node"], wanted["secrets"])
    sync_directory(conf)
    # Ends by deleting the journal and restarting the node.
    run([str(HERE / "install.sh"), "--configure"])


def finish_until_done(
    journal: Path = JOURNAL,
    once: Callable[[], None] = finish,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Keep at it: ending with an error would let the waiting services start."""
    while journal.exists():
        try:
            once()
        except Exception as e:  # any failure, and none may end this
            # The kind only: a command's own words could hold a secret.
            print(
                f"reset step failed ({type(e).__name__}); again soon", file=sys.stderr
            )
            sleep(RETRY_S)


CHANGES = """This starts the exercise again on this mule. It cannot be undone.

New: the Wi-Fi password, the key between mules, the LoRa channel key, the join
     code, the administrator password and every TAK account.
Deleted here: positions, chat, pins and accounts. They are saved first in /root.
Kept: maps, places, the exercise's name and settings.
Everyone joins again, and TAK is off for several minutes.
What is on the lost mule can still be read by whoever has it."""


def main(argv: list[str] | None = None) -> int:
    """Command line: plan, run --yes, or finish (the service)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="say what changes")
    r = sub.add_parser("run", help="change it all and restart")
    r.add_argument("--yes", action="store_true", help="confirm")
    sub.add_parser("finish", help="for fml-reset.service")
    a = ap.parse_args(argv)
    if a.cmd == "finish":
        finish_until_done()
        return 0
    print(CHANGES)
    if a.cmd == "plan":
        return 0
    if not a.yes:
        print("ftx_reset: nothing done; add --yes", file=sys.stderr)
        return 2
    if os.geteuid() != 0:
        raise SystemExit("run as root on the TAK host")
    try:
        password = getpass.getpass("New administrator password: ")
        if password != getpass.getpass("The same again: "):
            raise ResetError("the two passwords do not match")
        if input("Type RESET to go on: ") != "RESET":
            raise ResetError("stopped")
        record, wifi = begin(password)
    except ResetError as e:
        print(f"ftx_reset: nothing changed: {e}", file=sys.stderr)
        return 1
    print(f"Record saved in {record}. Copy it off this mule later.")
    print(f"NEW WI-FI PASSWORD, write it down now: {wifi}")
    input("Press Enter once you have it. This connection then drops. ")
    start_unit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
