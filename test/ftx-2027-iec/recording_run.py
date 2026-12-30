#!/usr/bin/env python3
"""Record the live camera with the real MediaMTX, cut its power, and play what is left.

Nothing here is part of a node. It runs ftx_video.py's own rules (ftx_recordings.py)
against the pinned MediaMTX binary on a computer, with ffmpeg as the person's phone:

    recording_run.py --mediamtx /path/to/mediamtx [--seconds 6]

A browser sends its camera over WebRTC; ffmpeg 6 cannot, so here the phone sends over
RTSP on loopback, a port the node's own settings leave off. Everything else is the
node's: the settings media_config writes, recording turned on and off through the
API, the notes, the limits. It checks, and says PASS or FAIL for each:

  1. two turns give two recordings, each a file that plays;
  2. a power cut (MediaMTX killed with SIGKILL) leaves a file that plays, listed as
     stopped during it;
  3. no room stops the recording while the live video goes on.

With --cost it also says how much processor time MediaMTX used with recording off
and on, on this computer. That is no figure for a Pi 4, only a comparison.

A result is SIMULATED: it says what MediaMTX writes and what this program does with
it, not how a Pi's card behaves when its power really goes. A kill loses what the
process had not written; a power cut can also lose what the kernel had not.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "os" / "ftx-2027-iec"))
import ftx_recordings as rec  # noqa: E402
import ftx_video as v  # noqa: E402

#: The phone's picture: what ftx-live-video.ts asks a browser for, 640x360 at 15/s,
#: about 500 kbit/s, a key frame every 2 s.
PICTURE = ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=15"]
ENCODE = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency"]
RATE = ["-g", "30", "-b:v", "500k", "-maxrate", "500k", "-bufsize", "500k"]
#: A file plays if ffprobe finds this much video in it.
PLAYS_S = 2.0
#: Found on PATH once, so that every command below names its program in full.
TOOLS = {name: shutil.which(name) or name for name in ("ffmpeg", "ffprobe")}


def free_port() -> int:
    """Return a TCP port nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def seconds_in(path: Path) -> float | None:
    """Return how many seconds of video ffprobe and ffmpeg can read, or nothing."""
    try:
        said = subprocess.run(  # noqa: S603 - fixed program, a file of this run
            [
                TOOLS["ffprobe"],
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout.strip()
        subprocess.run(  # noqa: S603 - fixed program, a file of this run
            [
                TOOLS["ffmpeg"],
                "-v",
                "error",
                "-xerror",
                "-i",
                str(path),
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            check=True,
            timeout=60,
        )
        return float(said)
    except (subprocess.SubprocessError, ValueError):
        return None


class Bench:
    """One MediaMTX, ftx_video.py's rules around it, and a phone that sends."""

    def __init__(self, mediamtx: Path, work: Path) -> None:
        """Pick free ports and point the node's settings at them."""
        self.work = work
        self.conf = work / "conf"
        self.conf.mkdir()
        (self.conf / "node.json").write_text('{"role": "authority"}')
        v.write(self.conf, True)
        rec.write(self.conf, True)
        v.MEDIAMTX = str(mediamtx)
        v.API, v.HLS, v.WHIP = free_port(), free_port(), free_port()
        v.MEDIA_UDP = free_port()
        self.rtsp = free_port()
        self.store = rec.Store(work / "store")
        self.phone: subprocess.Popen[bytes] | None = None
        self.video = self.new_video()

    def new_video(self) -> v.Video:
        """Return ftx_video.py's Video, as the service starts it."""
        node_config = v.media_config
        rtsp = self.rtsp

        def config(secret: str, store: Path = rec.STORE) -> str:
            # The phone's way in; the node's own file leaves RTSP off.
            settings = json.loads(node_config(secret, store))
            settings.update(
                rtsp=True, rtspAddress=f"127.0.0.1:{rtsp}", rtspTransports=["tcp"]
            )
            return json.dumps(settings)

        v.media_config = config  # type: ignore[assignment]
        video = v.Video(
            self.conf, self.work / "run", store=self.store, fast=lambda _a: True
        )
        # A browser's offer, as MediaMTX would have answered it.
        video.offer = lambda kind, _offer: (b"answer", f"/{v.STREAM}/{kind}/phone")  # type: ignore[method-assign]
        return video

    def start(self) -> None:
        """Start MediaMTX through the node's own tick, and wait for its API."""
        self.video.tick()
        for _ in range(50):
            try:
                status, _, _ = v.ask(v.API, "GET", "/v3/paths/list")
                if status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise SystemExit("FAIL MediaMTX did not start")

    def share(self, who: str) -> None:
        """One person starts sharing, and their phone starts sending."""
        self.video.share(who, "10.77.1.1", b"offer", told=True)
        self.phone = subprocess.Popen(  # noqa: S603 - fixed program and arguments
            [
                TOOLS["ffmpeg"],
                "-loglevel",
                "error",
                "-re",
                *PICTURE,
                *ENCODE,
                *RATE,
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                f"rtsp://127.0.0.1:{self.rtsp}/{v.STREAM}",
            ],
            stdin=subprocess.DEVNULL,
        )

    def run_for(self, seconds: float) -> None:
        """Let the node keep its rules every TICK_S while the video comes."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(min(v.TICK_S, end - time.monotonic()))
            self.video.tick()

    def stop(self) -> None:
        """End the turn as the person's Stop does, and stop the phone."""
        self.video.finish()
        self.hang_up()

    def hang_up(self) -> None:
        """Stop the phone."""
        if self.phone:
            self.phone.terminate()
            self.phone.wait(10)
            self.phone = None

    def path_state(self) -> dict[str, Any]:
        """Return what MediaMTX says of the stream."""
        status, body, _ = v.ask(v.API, "GET", f"/v3/paths/get/{v.STREAM}")
        return json.loads(body) if status == 200 else {}

    def live_plays(self) -> bool:
        """Say whether a TAK app would still get the live video."""
        status, _, _ = v.ask(
            v.HLS,
            "GET",
            f"/{v.STREAM}/index.m3u8",
            Authorization=f"Bearer {self.video.secret}",
        )
        return status in (200, 302)

    def close(self) -> None:
        """Stop everything this run started."""
        self.hang_up()
        self.video.quit()


def check(results: list[tuple[str, bool, str]], name: str, ok: bool, said: str) -> None:
    """Note one result and print it."""
    results.append((name, ok, said))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {said}", flush=True)


def run(mediamtx: Path, seconds: float) -> list[tuple[str, bool, str]]:
    """Do the three checks and return their results."""
    results: list[tuple[str, bool, str]] = []
    with tempfile.TemporaryDirectory(prefix="ftx-recording-") as tmp:
        bench = Bench(mediamtx, Path(tmp))
        try:
            bench.start()
            for who in ("ALPHA", "BRAVO"):
                bench.share(who)
                bench.run_for(seconds)
                bench.stop()
                time.sleep(1)
            found = bench.store.listing()
            plays = [
                seconds_in(bench.store.files / f) for r in found for f, _, _ in r.files
            ]
            check(
                results,
                "two turns give two recordings",
                [r.who for r in found] == ["ALPHA", "BRAVO"]
                and all(len(r.files) == 1 for r in found)
                and all(p is not None and p >= PLAYS_S for p in plays),
                f"{[(r.who, len(r.files)) for r in found]}, seconds that play {plays}",
            )

            bench.share("ALPHA")
            bench.run_for(seconds)
            # The power goes: MediaMTX gets no chance to finish its file.
            os.kill(bench.video.media.pid, signal.SIGKILL)
            bench.video.media.wait(10)
            bench.hang_up()
            after = rec.Store(bench.store.root).listing()[-1]
            cut = [seconds_in(bench.store.files / f) for f, _, _ in after.files]
            # The node starts again; the turn that was cut is shown as cut.
            bench.video = bench.new_video()
            listed = bench.video.recordings()["list"][-1]
            check(
                results,
                "a power cut leaves a file that plays",
                bool(cut)
                and all(p is not None and p >= PLAYS_S for p in cut)
                and listed["state"] == "cut",
                f"seconds that play {cut}, listed as {listed['state']}",
            )

            bench.start()
            bench.share("BRAVO")
            bench.run_for(seconds)
            # No room: as if the 2 GB were almost used.
            rec.MOST_BYTES = bench.store.used() + rec.PIECE_BYTES
            bench.run_for(v.TICK_S + 1)
            stopped = bench.path_state().get("recording") is False
            sizes = [bench.store.used()]
            bench.run_for(3)
            sizes.append(bench.store.used())
            live = bench.live_plays() and bench.video.stage.turn is not None
            page = bench.video.page("BRAVO", "10.77.1.1")
            bench.stop()
            check(
                results,
                "no room stops recording and the live video goes on",
                stopped and sizes[0] == sizes[1] and live and bool(page["unrecorded"]),
                f"recording {not stopped}, bytes {sizes}, live {live}, "
                f"the person told {page['unrecorded']!r}",
            )
        finally:
            bench.close()
    return results


def cpu_seconds(pid: int) -> float:
    """Return the processor time a process has used, from /proc/<pid>/stat."""
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    # proc(5): utime and stime, fields 14 and 15, "measured in clock ticks".
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def cost(mediamtx: Path, seconds: float) -> None:
    """Print MediaMTX's processor time a minute, recording off and then on."""
    with tempfile.TemporaryDirectory(prefix="ftx-recording-") as tmp:
        bench = Bench(mediamtx, Path(tmp))
        rec.write(bench.conf, False)
        try:
            bench.start()
            bench.share("ALPHA")
            bench.run_for(3)
            for label in ("off", "on"):
                bench.video.set_record(label == "on")
                pid = bench.video.media.pid
                used, size = cpu_seconds(pid), bench.store.used()
                bench.run_for(seconds)
                per_min = (cpu_seconds(pid) - used) * 60 / seconds
                rate = (bench.store.used() - size) / seconds / 1000
                print(
                    f"INFO recording {label}: MediaMTX {per_min:.2f} s of processor "
                    f"a minute, {rate:.0f} kB/s to the card (this computer)"
                )
            bench.stop()
        finally:
            bench.close()


def main() -> int:
    """Run, and say PASS only if every check passed."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--mediamtx", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=6.0)
    parser.add_argument("--cost", action="store_true")
    a = parser.parse_args()
    for tool, found in TOOLS.items():
        if found == tool:
            raise SystemExit(f"FAIL {tool} is not installed")
    if a.cost:
        cost(a.mediamtx, 30.0)
    results = run(a.mediamtx, a.seconds)
    failed = [name for name, ok, _ in results if not ok]
    print(("FAIL " + ", ".join(failed)) if failed else "PASS all, SIMULATED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
