"""Lab twin: handing the TAK host over on purpose, end to end (backlog B-26).

Two simulated meshtasticd 2.7.26 radios linked by UDP, as failover-twin.py has
them. On the host side: the gateway's own heartbeat loop, the setup wizard's own
web server with the standby's copy behind it, and ftx_handover.hand_over with its
real waits. On the standby side: ftx_replica.py's pull, asking as its timer does,
and ftx_failover.py's check.

Two runs. In the first the standby takes over, and must hold an account made
seconds before the handover. In the second the standby's check is not running: the
host must go on, say "up" on LoRa again and say why, and the standby must then not
take over.

SIMULATED: no RF, no Pi, no real HaLow link, no TAK server. The database is a
short text, HTTP stands in for HTTPS, the role change is recorded and not run, and
this node's own step-down is what a person playing the new host would cause.

Usage: as failover-twin.py. Takes about 4 minutes, of which 2 are the time a host
waits for a standby that does nothing. OUT names the record to write.
"""

from __future__ import annotations

import asyncio
import http.server
import io
import json
import logging
import os
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "os" / "ftx-2027-iec")]

import ftx_failover as fo  # noqa: E402
import ftx_handover as ho  # noqa: E402
import ftx_replica as rp  # noqa: E402
import ftx_setup as su  # noqa: E402
import ftx_uploads  # noqa: E402

DEP = {"lan": {"prefix": "10.77.0.0/16", "authority_address": "10.77.0.1"}}
TOKEN = "lab-token"  # noqa: S105 - this run's own
#: The nodes' timers (units/ftx-replica-pull.timer, ftx-failover.timer).
PULL_S, CHECK_S = 30.0, 15.0


class Lab:
    """The two nodes' files, the wizard and the standby's two timers."""

    def __init__(self, tmp: Path, sides: dict[str, Any]) -> None:
        """Set up the host's files, its wizard and an empty standby."""
        self.sides = sides
        self.accounts = ["alpha"]
        self.host = sides["host"].state / "replica"
        self.held = sides["standby"].state / "replica"
        self.conf, self.ots = tmp / "conf", tmp / "ots"
        self.conf.mkdir()
        self.ots.mkdir()
        (self.conf / su.JOIN_SECRETS).write_text(f"REPLICA_TOKEN={TOKEN}\n")
        (tmp / "maps").mkdir()
        self.wiz = su.Wizard(
            su.Gate(lambda _pw: True),
            su.tools_module(ROOT / "tools"),
            sides["host"].state / "setup" / "staging",
            tmp / "maps",
            admin_password=lambda: "",
            # No TAK server here: nothing answers on the discard port.
            api=lambda: su.OtsApi("http://127.0.0.1:9"),
            conf=self.conf,
            replica_dir=self.host,
        )
        self.wiz.holds = tmp / "standby.json"
        self.wiz.handover_state = tmp / "handover.json"
        self.changing = tmp / "changing"
        self.wiz.changes = ho.Changes(self.changing, self.wiz.handover_state)
        web = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), su.make_handler(self.wiz)
        )
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{web.server_address[1]}/setup/replica/"
        self.said: list[tuple[float, str, str]] = []
        self.promoted: list[tuple[float, list[str]]] = []
        self.checking = True
        self.stop = threading.Event()

    def copy(self) -> None:
        """Write the host's copy, as ftx-replica-export.service does."""
        rp.export(
            self.host,
            self.ots,
            self.conf,
            self.sides["host"].state,
            dump=lambda: "\n".join(self.accounts).encode(),
        )

    def _fetch(self, name: str) -> bytes:
        # What ftx_replica._asker sends, without its HTTPS.
        req = urllib.request.Request(self.url + name)  # noqa: S310 - this lab
        req.add_header(rp.TOKEN_HEADER, TOKEN)
        if name == rp.MANIFEST:
            held = ho.held(self.held / rp.MANIFEST, self.held / rp.SNAPSHOT)
            req.add_header(ho.HOLDS_HEADER, held)
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - as above
            return r.read()

    def _open(self, name: str) -> io.BytesIO:
        return io.BytesIO(self._fetch(name))

    def pull_timer(self) -> None:
        """Ask for the host's copy every PULL_S until this node takes over."""
        while not self.stop.is_set() and not self.promoted:
            if rp.pull(self.url, TOKEN, self.held, self._fetch).startswith("pulled"):
                listing = self._fetch(ftx_uploads.LIST)
                ftx_uploads.pull(listing, self.held, self._open, lambda: None)
                self._fetch(rp.MANIFEST)
            self.stop.wait(PULL_S)

    def _promote(self, number: int) -> int:
        with tarfile.open(self.held / rp.SNAPSHOT) as tar:
            dump = tar.extractfile("ots.dump")
            assert dump is not None
            accounts = dump.read().decode().split()
        # Saved first, as ftx_replica.promote does: hand_over returns on the next line.
        rp.write_epoch(number + 1, self.sides["standby"].state)
        self.promoted.append((time.monotonic(), accounts))
        return number + 1

    def check(self) -> dict[str, Any]:
        """Run the standby's check once; the host still answers over IP."""
        side = self.sides["standby"]
        return fo.step(
            time.monotonic(),
            {"role": "access", "index": 2},
            DEP,
            probe=lambda _a: True,
            rp=rp,
            promote=self._promote,
            step_down=lambda _h: None,
            state=side.state,
            heartbeat_file=side.heard,
            outage_file=side.state / "failover.json",
        )

    def check_timer(self) -> None:
        """Run the standby's check every CHECK_S, unless it is switched off."""
        while not self.stop.is_set() and not self.promoted:
            if self.checking:
                self.check()
            self.stop.wait(CHECK_S)

    def hand_over(self, handover: Path) -> str:
        """Run the host's side; return why it did not work, or nothing."""

        def newest() -> tuple[str, str]:
            record = json.loads((self.host / rp.MANIFEST).read_text())
            return record["sha256"], ho.list_digest(self.host)

        def say(on: bool) -> None:
            handover.write_text("") if on else handover.unlink(missing_ok=True)

        def report(phase: str, why: str) -> None:
            self.said.append((time.monotonic(), phase, why))
            record = {"phase": phase, "why": why, "monotonic": time.monotonic()}
            self.wiz.handover_state.write_text(json.dumps(record))

        host = ho.Host(
            radio=lambda: True,
            changing=self.changing.exists,
            copy=self.copy,
            newest=newest,
            standby=lambda: ho.standby(self.wiz.holds),
            say=say,
            stepping_down=lambda: bool(self.promoted),
            report=report,
        )
        try:
            ho.hand_over(host)
        except ho.HandoverError as e:
            return str(e)
        return ""


def main() -> int:
    """Run both handovers and write the record."""
    twin = _twin()
    gw = twin.load("fml_lora_gw", ROOT / "test" / "bench" / "fml-lora-gw.py")
    fr = twin.load("ftx_radio", ROOT / "os" / "ftx-2027-iec" / "ftx_radio.py")
    logging.disable(logging.CRITICAL)
    results: dict[str, bool] = {}
    times: dict[str, float] = {}

    def check(name: str, ok: object) -> None:
        results[name] = bool(ok)
        print(("PASS " if ok else "FAIL ") + name, flush=True)

    tmp = Path(tempfile.mkdtemp(prefix="handover-twin-"))
    sides, radios, _key = twin.pair(tmp, gw, fr)
    handover = Path(sides["host"].gw.a.handover_file)
    heard = sides["standby"].heard

    def heard_state() -> str:
        try:
            return json.loads(heard.read_text())["state"]
        except (OSError, ValueError, KeyError):
            return ""

    loop = threading.Thread(
        target=lambda: asyncio.run(sides["host"].gw.heartbeat()), daemon=True
    )
    loop.start()
    lab = Lab(tmp, sides)
    lab.copy()
    pulls = threading.Thread(target=lab.pull_timer, daemon=True)
    pulls.start()
    check(
        "the standby hears the host and says which copy it holds",
        twin.wait(lambda: heard_state() == "up" and ho.standby(lab.wiz.holds).age < 9),
    )

    # Run 2 first: the same standby must still be a standby afterwards.
    lab.checking = False
    began = time.monotonic()
    why = lab.hand_over(handover)
    times["given up after (s)"] = round(time.monotonic() - began, 1)
    check("a standby that does nothing: the host says so", "did not take over" in why)
    check("the page says it too", lab.wiz.home("x").decode().count("Not handed over"))
    check(
        "the host is up on LoRa again",
        twin.wait(lambda: heard_state() == "up", 60),
    )
    check("and the standby then waits", lab.check()["action"] == "wait")
    check("nobody took over", not lab.promoted)

    # Run 1: someone is being added when the button is pressed.
    lab.checking = True
    checks = threading.Thread(target=lab.check_timer, daemon=True)
    checks.start()
    lab.said.clear()

    def join_late() -> None:
        # As the page adds a person: the account is there some seconds later.
        with lab.wiz.changes.one() as allowed:
            begun.append(allowed)
            time.sleep(8)
            if allowed:
                lab.accounts.append("bravo")

    # The page's answer, not only its mark: a handover that starts between the two
    # refuses the change, and says so, instead of waiting for it (ftx_handover.Changes).
    begun: list[bool] = []
    threading.Thread(target=join_late, daemon=True).start()
    twin.wait(lambda: begun)
    check("a person can be added until the button is pressed", begun == [True])
    began = time.monotonic()
    why = lab.hand_over(handover)
    check("the standby takes over", lab.promoted and not why)
    if lab.promoted:
        at, accounts = lab.promoted[0]
        times["from the button to the takeover (s)"] = round(at - began, 1)
        check(
            "with the account that was being made when it began",
            accounts == ["alpha", "bravo"],
        )
        told = next((t for t, phase, _ in lab.said if phase == "sent"), None)
        check("only after the host had told it to", told is not None and told < at)
    check("its takeover number is one higher", rp.epoch(sides["standby"].state) == 1)

    lab.stop.set()
    for r in radios.values():
        r.close()
    record = {
        "tier": "SIMULATED",
        "radios": "two meshtasticd 2.7.26 (pinned image), simulated, linked by UDP",
        "not_simulated_here": "RF, HaLow, a Pi, a TAK server, the role change itself",
        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "times": times,
        "results": results,
    }
    Path(os.environ.get("OUT", "handover-twin.json")).write_text(
        json.dumps(record, indent=1) + "\n"
    )
    print(times)
    print("ALL PASS" if all(results.values()) else "SOME CHECKS FAILED")
    sys.stdout.flush()
    os._exit(0 if all(results.values()) else 1)  # the gateway's loop never ends


def _twin() -> Any:  # noqa: ANN401 - a module loaded from a path
    import importlib.util

    spec = importlib.util.spec_from_file_location("twin", HERE / "failover-twin.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    sys.exit(main())
