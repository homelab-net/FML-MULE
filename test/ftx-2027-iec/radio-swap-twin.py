"""Lab twin for FTX backlog B-22: the LoRa gateway's radio is unplugged and swapped.

What it shows, against two simulated meshtasticd 2.7.26 radios reached through
socat pseudo-terminals named like USB radios: the gateway's unit start command
(ftx_radio.py ensure, then the gateway with a systemd notify socket) finds the
radio; pulling the radio ends the gateway with its "radio lost" status instead
of leaving it running deaf; a second radio plugged in its place is set up to the
exercise's channel and named the node's radio; and the gateway starts again on
it. SIMULATED: no USB, no RF, no systemd (this script plays systemd's part with
a notify socket and the unit's command lines), no TAK server.

Usage (as root, for /dev/serial/by-id): start two meshtasticd containers with
their TCP API on 127.0.0.1:R1 and R2 (default 4403 and 4404), then
  CONF=/path/to/conf OUT=record.json python3 radio-swap-twin.py
with the radio libraries installed (tools/requirements-lora.txt). CONF is a
setup-page configuration directory (deployment.yml, node.yml, secrets.env) for
an access node, so the gateway runs on ATAK multicast with no TAK server; its
node.yml lora_device is set by this script.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BY_ID = Path("/dev/serial/by-id")
RADIO_A = BY_ID / "usb-FTX_swapA-if00"
RADIO_B = BY_ID / "usb-FTX_swapB-if00"
R1, R2 = int(os.environ.get("R1", "4403")), int(os.environ.get("R2", "4404"))
CONF = Path(os.environ["CONF"])
OUT = Path(os.environ.get("OUT", "radio-swap-twin.json"))
WORK = Path(os.environ.get("WORK", "radio-swap-twin"))
LINK = WORK / "radio"
PY = sys.executable
RADIO_TOOL = ROOT / "os/ftx-2027-iec/ftx_radio.py"


def plug(path: Path, port: int) -> subprocess.Popen:
    """Plug in a simulated radio: a pseudo-terminal at path to a meshtasticd.

    socat ends when the simulated radio restarts (a settings change reboots
    it), so it runs in a loop: the device goes away and comes back, as a USB
    radio does when it reboots.
    """
    loop = (
        f"while :; do socat pty,raw,echo=0,link={path} tcp:127.0.0.1:{port}; "
        "sleep 1; done"
    )
    proc = subprocess.Popen(  # noqa: S603 - fixed programs, lab only
        ["/bin/sh", "-c", loop], start_new_session=True
    )
    for _ in range(50):
        if path.exists():
            return proc
        time.sleep(0.1)
    raise SystemExit(f"socat did not create {path}")


def settle(path: Path) -> None:
    """Wait until the radio's device has been present for two seconds.

    socat drops the device for a second whenever a program closes it, which a
    USB radio does not; this keeps that lab artifact out of the result.
    """
    since = None
    for _ in range(300):
        if path.exists():
            since = since or time.monotonic()
            if time.monotonic() - since >= 2:
                return
        else:
            since = None
        time.sleep(0.1)
    raise SystemExit(f"{path} did not settle")


def factory_channel(port: int) -> None:
    """Put a simulated radio back on the stock public channel, as from the box."""
    from meshtastic.tcp_interface import TCPInterface

    iface = TCPInterface("127.0.0.1", portNumber=port, timeout=30)
    try:
        node = iface.localNode
        node.ensureSessionKey()
        time.sleep(2)
        ch = node.channels[0]
        ch.settings.name = ""
        ch.settings.psk = b"\x01"  # the firmware's default key
        node.writeChannel(0)
        time.sleep(3)
    finally:
        iface.close()


def unplug(proc: subprocess.Popen, path: Path) -> None:
    """Pull a simulated radio out."""
    os.killpg(proc.pid, signal.SIGTERM)
    proc.wait(10)
    path.unlink(missing_ok=True)


def ensure() -> subprocess.CompletedProcess:
    """Run the unit's ExecStartPre line."""
    return subprocess.run(  # noqa: S603 - fixed programs, lab only
        [PY, str(RADIO_TOOL), "ensure", "--conf", str(CONF), "--link", str(LINK)],
        capture_output=True,
        text=True,
        timeout=300,
    )


def configure(dev: Path) -> subprocess.CompletedProcess:
    """Do what the setup page does when the radio is first plugged in."""
    return subprocess.run(  # noqa: S603 - fixed programs, lab only
        [PY, str(RADIO_TOOL), "configure", "--conf", str(CONF), "--dev", str(dev)],
        capture_output=True,
        text=True,
        timeout=300,
    )


def said(r: subprocess.CompletedProcess) -> str:
    """Return the last line a command printed, for the record."""
    return (
        (r.stdout + r.stderr).strip().splitlines()[-1:][0]
        if (r.stdout + r.stderr).strip()
        else ""
    )


def start_gateway(notify: str, channel: str, log: Path) -> subprocess.Popen:
    """Run the unit's ExecStart line, in multicast mode as on an access node."""
    env = {**os.environ, "NOTIFY_SOCKET": notify}
    return subprocess.Popen(  # noqa: S603 - fixed programs, lab only
        [
            PY,
            str(ROOT / "test/bench/fml-lora-gw.py"),
            *("--dev", str(LINK), "--channel", channel, "--allow-primary"),
            *("--tak", "multicast", "--multicast-if", "127.0.0.1"),
            *("--callsign", "GW-TWIN"),
        ],
        env=env,
        stdout=log.open("w"),
        stderr=subprocess.STDOUT,
    )


def notices(sock: socket.socket, secs: float) -> list[str]:
    """Collect notify messages for up to secs seconds."""
    got: list[str] = []
    end = time.monotonic() + secs
    while time.monotonic() < end:
        sock.settimeout(max(0.1, end - time.monotonic()))
        try:
            got.append(sock.recv(256).decode())
        except TimeoutError:
            break
        if "READY=1" in got:
            break
    return got


def main() -> int:
    """Run the twin and write the record."""
    WORK.mkdir(parents=True, exist_ok=True)
    dep = yaml.safe_load((CONF / "deployment.yml").read_text())
    channel = dep["meshtastic"]["channel_name"]
    node = yaml.safe_load((CONF / "node.yml").read_text())
    node["lora_device"] = str(RADIO_A)
    (CONF / "node.yml").write_text(yaml.safe_dump(node, sort_keys=False))
    notify = str(WORK / "notify")
    Path(notify).unlink(missing_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.bind(notify)
    steps: list[dict] = []

    def step(name: str, ok: bool, **kw: object) -> None:
        steps.append({"step": name, "pass": ok, **kw})
        print(json.dumps(steps[-1]), flush=True)

    a = plug(RADIO_A, R1)
    r = configure(RADIO_A)
    step("setup page sets up radio A", r.returncode == 0, out=said(r))
    settle(RADIO_A)
    r = ensure()
    step(
        "ensure uses the named radio when plugged in",
        r.returncode == 0 and LINK.readlink() == RADIO_A,
        out=said(r),
    )
    gw = start_gateway(notify, channel, WORK / "gw-1.log")
    got = notices(sock, 60)
    step("gateway reports ready on radio A", "READY=1" in got, notices=got)
    time.sleep(3)
    t0 = time.monotonic()
    unplug(a, RADIO_A)
    try:
        code = gw.wait(30)
    except subprocess.TimeoutExpired:
        code = None
        gw.kill()
    step(
        "pulling radio A ends the gateway with the radio-lost status",
        code == 75,
        exit=code,
        seconds=round(time.monotonic() - t0, 1),
    )
    r = ensure()
    step(
        "with no radio plugged in, ensure fails so the gateway does not start",
        r.returncode == 1,
        out=said(r),
    )
    factory_channel(R2)
    time.sleep(5)
    b = plug(RADIO_B, R2)
    t0 = time.monotonic()
    r = ensure()
    saved = yaml.safe_load((CONF / "node.yml").read_text())["lora_device"]
    step(
        "ensure sets up radio B and names it the node's radio",
        r.returncode == 0 and LINK.readlink() == RADIO_B and saved == str(RADIO_B),
        out=said(r),
        seconds=round(time.monotonic() - t0, 1),
    )
    settle(RADIO_B)
    gw = start_gateway(notify, channel, WORK / "gw-2.log")
    got = notices(sock, 60)
    step("gateway reports ready on radio B", "READY=1" in got, notices=got)
    time.sleep(35)
    pings = notices(sock, 2)
    step("gateway keeps pinging the watchdog", "WATCHDOG=1" in pings, notices=pings)
    gw.terminate()
    gw.wait(10)
    unplug(b, RADIO_B)
    sock.close()
    ok = all(s["pass"] for s in steps)
    OUT.write_text(
        json.dumps(
            {
                "twin": "radio-swap",
                "backlog": "B-22",
                "status": "SIMULATED",
                "date": time.strftime("%Y-%m-%d"),
                "radios": "two simulated meshtasticd 2.7.26, through socat",
                "result": "ALL PASS" if ok else "FAIL",
                "steps": steps,
            },
            indent=2,
        )
        + "\n"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
