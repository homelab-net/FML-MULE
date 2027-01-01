#!/usr/bin/env python3
"""Send real Opus through the push-to-talk relay and count what arrives, and when.

Nothing here is part of a node. Two ways to run it:

    voice_run.py sim [--minutes 2]
    voice_run.py node --people-file FILE [--domain ftx.lan] [--minutes 20]

``sim`` runs ftx_voice.py on this computer behind the real nginx with the node's own
settings for voice (templates/nginx-ots.conf, a self-signed certificate, a stand-in
for OpenTAKServer's "who is signed in"), and checks, saying PASS or FAIL for each:

  1. two browsers hear each other, packet for packet, in turn, and one cannot cut
     in while the other talks;
  2. a talker is cut off after 30 seconds and told why;
  3. ten people take turns for --minutes: how many packets each listener missed,
     how many came more than 0.2 s after they were sent, and how much processor
     time the relay used.

``node`` does step 3 against a real TAK host, from a computer on its Wi-Fi, as the
people in FILE (one "name password" a line, accounts that can sign in to the browser
map; nothing is created or deleted). Run load_run.py beside it: that counts the chat
that is late, the pass mark of FINAL-SPRINT.md part 5 ("20 simulated phones with 10
listeners keep at most 1 % of chats late").

The packets are ffmpeg's libopus at 24 kbit/s in 20 ms, mono, as a browser's
WebCodecs encoder is asked for (ftx-live-video.ts, VOICE_CONFIG). A result is
SIMULATED: this computer's loopback is not a Wi-Fi, and its processor is not a Pi's.
Chat lateness needs a TAK server and is not measured by ``sim``.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from typing import Any

HERE = Path(__file__).resolve().parent
FTX = HERE.parents[1] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_voice as vo  # noqa: E402

#: A packet that arrives later than this after it was sent is late.
LATE_S = 0.2
#: A turn, as the Program Owner approved it (FINAL-SPRINT.md, part 5: "30 seconds a
#: turn"). Not ftx_voice.TURN_S, so that a change there is caught here.
PLAN_TURN_S = 30.0
#: Each person's turn in step 3.
TURN_S = 10.0
PACKET_S = 0.02
HOST = "ots.ftx.lan"


def opus_packets(seconds: float) -> list[bytes]:
    """Return ffmpeg's Opus packets for a changing tone, 20 ms each."""
    done = subprocess.run(  # noqa: S603
        [
            shutil.which("ffmpeg") or "ffmpeg",
            *("-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i"),
            f"sine=frequency=300:beep_factor=3:sample_rate=48000:duration={seconds}",
            *("-ac", "1", "-c:a", "libopus", "-b:a", "24k", "-vbr", "constrained"),
            *("-application", "voip", "-frame_duration", "20", "-f", "ogg", "-"),
        ],
        capture_output=True,
        check=True,
    )
    return ogg_packets(done.stdout)[2:]  # OpusHead and OpusTags come first


def ogg_packets(data: bytes) -> list[bytes]:
    """Split an Ogg stream into its packets (RFC 3533, section 6)."""
    packets, part, at = [], b"", 0
    while at < len(data):
        if data[at : at + 4] != b"OggS":
            raise ValueError("not an Ogg page")
        count = data[at + 26]
        sizes = data[at + 27 : at + 27 + count]
        at += 27 + count
        for size in sizes:
            part += data[at : at + size]
            at += size
            if size < 255:
                packets.append(part)
                part = b""
    return packets


class Client:
    """One browser with the voice panel open: a WebSocket, masked as a page sends."""

    def __init__(
        self, port: int, who: str = "", cookie: str = "", host: str = ""
    ) -> None:
        """Connect over TLS, as a browser does to nginx on 8447.

        With no host, nginx is on this computer, under the node's own name.
        """
        raw = socket.create_connection((host or "127.0.0.1", port), 10)
        host = host or HOST
        context = ssl._create_unverified_context()  # noqa: S323 - a test certificate
        self.sock = context.wrap_socket(raw, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        cookies = cookie or f"who={who}"
        self.sock.sendall(
            (
                f"GET /voice/talk HTTP/1.1\r\nHost: {host}:{port}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                f"Origin: https://{host}\r\nCookie: {cookies}\r\n\r\n"
            ).encode()
        )
        self.file = self.sock.makefile("rb")
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            byte = self.file.read(1)
            if not byte:
                break
            head += byte
        self.status = int(head.split()[1]) if head else 0
        # A page waits as long as it is open; the relay speaks every 10 s.
        self.sock.settimeout(120)
        self.lock = threading.Lock()
        self.arrived: list[tuple[float, bytes]] = []
        self.states: list[dict[str, Any]] = []
        self.refused: list[str] = []
        self.closed = threading.Event()
        if self.status == 101:
            threading.Thread(target=self.read, daemon=True).start()

    def send(self, opcode: int, payload: bytes) -> None:
        """Send one masked frame (RFC 6455, 5.3)."""
        mask = os.urandom(4)
        n = len(payload)
        size = bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack("!H", n)
        key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
        body = (int.from_bytes(payload, "big") ^ key).to_bytes(n, "big")
        with self.lock:
            self.sock.sendall(bytes([0x80 | opcode]) + size + mask + body)

    def ask(self, do: str) -> None:
        """Ask to talk, or to stop."""
        self.send(vo.TEXT, json.dumps({"do": do}).encode())

    def read(self) -> None:
        """Keep what arrives, with when; answer pings as a browser does."""
        try:
            while True:
                head = self.file.read(2)
                if len(head) < 2:
                    break
                n = head[1] & 0x7F
                if n == 126:
                    n = struct.unpack("!H", self.file.read(2))[0]
                data = self.file.read(n)
                opcode = head[0] & 0x0F
                if opcode == vo.BINARY:
                    self.arrived.append((time.monotonic(), data))
                elif opcode == vo.TEXT:
                    said = json.loads(data)
                    if said.get("t") == "state":
                        self.states.append(said)
                    else:
                        self.refused.append(said["why"])
                elif opcode == vo.PING:
                    self.send(vo.PONG, data)
                elif opcode == vo.CLOSE:
                    break
        except (OSError, ValueError):
            pass
        self.closed.set()

    def holds(self) -> bool:
        """Say whether the relay last said this browser has the channel."""
        return bool(self.states) and self.states[-1]["mine"]

    def close(self) -> None:
        """Hang up. The socket stays open while its file is, so both go."""
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.file.close()
        self.sock.close()


def wait(test: Callable[[], object], seconds: float = 10.0) -> bool:
    """Wait for something that happens on another thread."""
    end = time.monotonic() + seconds
    while not test():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def speak(who: Client, packets: list[bytes]) -> list[tuple[float, bytes]]:
    """Take the channel, send packets 20 ms apart in real time, and let go."""
    who.ask("talk")
    if not wait(who.holds, 5):
        return []
    sent, start = [], time.monotonic()
    for n, packet in enumerate(packets):
        delay = start + n * PACKET_S - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        sent.append((time.monotonic(), packet))
        who.send(vo.BINARY, packet)
    time.sleep(0.3)
    who.ask("stop")
    wait(lambda: not who.holds(), 5)
    return sent


class Report:
    """PASS or FAIL for each step, and whether all passed."""

    def __init__(self) -> None:
        """Nothing checked yet."""
        self.ok = True

    def check(self, passed: bool, what: str, detail: str = "") -> None:
        """Say how one step went."""
        self.ok = self.ok and passed
        print(
            f"{'PASS' if passed else 'FAIL'}: {what}{': ' + detail if detail else ''}"
        )


# --- sim: the node's nginx settings on this computer -----------------------------


def who_server() -> ThreadingHTTPServer:
    """Stand in for OpenTAKServer's /api/ftx/browser/who: the cookie names who."""

    class Who(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

        def do_GET(self) -> None:
            cookie = self.headers.get("Cookie", "")
            who = dict(
                c.strip().partition("=")[::2] for c in cookie.split(";") if "=" in c
            ).get("who", "")
            self.send_response(200 if who else 401)
            if who:
                self.send_header("X-FTX-Who", who)
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Who)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def free_port() -> int:
    """Return a TCP port nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def nginx_conf(folder: Path, who: int, relay: int, public: int) -> Path:
    """Write nginx settings holding the node's own voice server, ports moved."""
    template = (FTX / "templates" / "nginx-ots.conf").read_text("utf-8")
    start = template.index("# 8447: push-to-talk voice alone")
    end = template.index("# 8446: certificate enrollment only")
    block = Template(template[start:end]).safe_substitute(domain="ftx.lan")
    block = block.replace("$$", "$")
    block = block.replace(
        f"listen {vo.PUBLIC_PORT} ssl", f"listen 127.0.0.1:{public} ssl"
    )
    block = block.replace("127.0.0.1:8081/api/ftx/browser/who", f"127.0.0.1:{who}/")
    block = block.replace(f"127.0.0.1:{vo.PORT}", f"127.0.0.1:{relay}")
    block = block.replace(
        "/etc/nginx/snippets/ftx-browser-tls.conf", str(folder / "tls")
    )
    subprocess.run(  # noqa: S603
        [
            shutil.which("openssl") or "openssl",
            *("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
            *("-keyout", str(folder / "key.pem"), "-out", str(folder / "cert.pem")),
            *("-subj", f"/CN={HOST}"),
        ],
        capture_output=True,
        check=True,
    )
    (folder / "tls").write_text(
        f"ssl_certificate {folder}/cert.pem;\nssl_certificate_key {folder}/key.pem;\n"
    )
    conf = folder / "nginx.conf"
    conf.write_text(
        f"pid {folder}/nginx.pid;\nerror_log {folder}/error.log;\nevents {{}}\n"
        f"http {{\naccess_log off;\nclient_body_temp_path {folder};\n"
        f"proxy_temp_path {folder};\n{block}}}\n"
    )
    return conf


RELAY = """
import sys, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ftx_voice as vo
voice = vo.Voice(Path(sys.argv[2]), lambda _address: True)
server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[3])), vo.make_handler(voice))
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
while True:
    voice.tick()
    time.sleep(vo.TICK_S)
"""


def cpu_s(pid: int) -> float:
    """Return a process's processor time so far (proc(5), /proc/pid/stat)."""
    fields = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def sim(a: argparse.Namespace) -> int:
    """Run the three steps on this computer."""
    nginx = shutil.which("nginx") or (
        "/usr/sbin/nginx" if Path("/usr/sbin/nginx").exists() else ""
    )
    if not nginx or not shutil.which("ffmpeg"):
        print("NOT RUN: needs nginx and ffmpeg with libopus")
        return 2
    report = Report()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "node.json").write_text('{"role": "authority"}')
        vo.write(folder, True)
        who = who_server()
        relay_port, public = free_port(), free_port()
        relay = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", RELAY, str(FTX), str(folder), str(relay_port)]
        )
        conf = nginx_conf(folder, who.server_address[1], relay_port, public)
        web = subprocess.Popen([nginx, "-c", str(conf), "-g", "daemon off;"])  # noqa: S603
        try:
            time.sleep(1.5)
            turns(report, public)
            limit(report, public)
            load(report, public, a.minutes, relay.pid)
        finally:
            web.terminate()
            relay.terminate()
            web.wait(10)
            relay.wait(10)
            who.shutdown()
    print("SIMULATED. Chat lateness was not measured here: it needs a TAK server.")
    return 0 if report.ok else 1


def turns(report: Report, port: int) -> None:
    """Step 1: two browsers hear each other in turn."""
    alpha, bravo = Client(port, "ALPHA"), Client(port, "BRAVO")
    report.check(
        alpha.status == bravo.status == 101,
        "both browsers are let in through nginx",
        f"HTTP {alpha.status} and {bravo.status}",
    )
    stranger = Client(port, "")
    report.check(stranger.status == 401, "a browser not signed in is refused")
    context = ssl._create_unverified_context()  # noqa: S323 - a test certificate
    with socket.create_connection(("127.0.0.1", port), 10) as raw:
        with context.wrap_socket(raw, server_hostname=HOST) as page:
            page.sendall(
                f"GET / HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n\r\n".encode()
            )
            answer = page.recv(4096).decode("utf-8", "replace")
    report.check(
        answer.startswith("HTTP/1.1 200") and "Go back to the map" in answer,
        "the voice port has a page where a browser can accept the certificate",
    )
    wait(lambda: bool(bravo.states) and bravo.states[-1]["people"] == 2)
    packets = opus_packets(3.0)
    alpha.ask("talk")
    wait(alpha.holds)
    bravo.ask("talk")
    wait(lambda: bool(bravo.refused))
    report.check(
        bravo.refused[-1:] == ["ALPHA is talking. Wait until they stop."],
        "the other cannot cut in, and is told who is talking",
        "; ".join(bravo.refused),
    )
    speak(alpha, packets)
    wait(lambda: len(bravo.arrived) >= len(packets), 3)
    got = [p for _, p in bravo.arrived]
    report.check(
        got == packets, "BRAVO hears ALPHA", f"{len(got)} of {len(packets)} packets"
    )
    speak(bravo, packets[::-1])
    wait(lambda: len(alpha.arrived) >= len(packets), 3)
    got = [p for _, p in alpha.arrived]
    report.check(
        got == packets[::-1],
        "ALPHA hears BRAVO",
        f"{len(got)} of {len(packets)} packets",
    )
    report.check(
        len(bravo.arrived) == len(packets), "nobody hears their own voice back"
    )
    alpha.close()
    bravo.close()


def limit(report: Report, port: int) -> None:
    """Step 2: 30 seconds a turn."""
    alpha, bravo = Client(port, "ALPHA"), Client(port, "BRAVO")
    wait(lambda: bool(bravo.states) and bravo.states[-1]["people"] == 2)
    packets = opus_packets(PLAN_TURN_S + 3)
    alpha.ask("talk")
    wait(alpha.holds)
    start = time.monotonic()
    for n, packet in enumerate(packets):
        delay = start + n * PACKET_S - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        alpha.send(vo.BINARY, packet)
    time.sleep(1)
    heard = len(bravo.arrived)
    most = round(PLAN_TURN_S / PACKET_S) + 10
    report.check(
        most - 60 <= heard <= most,
        "a talker is cut off after 30 seconds",
        f"{heard * PACKET_S:.1f} s of {len(packets) * PACKET_S:.1f} s passed on",
    )
    ended = alpha.states[-1]["ended"] if alpha.states else ""
    report.check(ended == vo.ENDED["time"], "the talker is told why", ended)
    alpha.close()
    bravo.close()


def load(
    report: Report,
    port: int,
    minutes: float,
    pid: int,
    cookies: tuple[str, ...] = (),
    host: str = "",
) -> None:
    """Step 3: ten people take turns; count missed and late packets."""
    names = [f"V{n:02}" for n in range(vo.LISTEN_MAX)]
    people = [
        Client(port, n, cookies[i] if cookies else "", host)
        for i, n in enumerate(names)
    ]
    everyone = wait(
        lambda: (
            bool(people[-1].states) and people[-1].states[-1]["people"] == len(people)
        )
    )
    report.check(everyone, f"{len(people)} people are in voice at once")
    packets = opus_packets(TURN_S)
    used = cpu_s(pid) if pid else 0.0
    began, sent_all = time.monotonic(), []
    turn = 0
    while time.monotonic() - began < minutes * 60:
        talker = people[turn % len(people)]
        sent = speak(talker, packets)
        sent_all.append((talker, sent))
        turn += 1
    took = time.monotonic() - began
    time.sleep(1)
    due = missed = late = 0
    worst = 0.0
    for n, (talker, sent) in enumerate(sent_all):
        start = sent[0][0] if sent else 0.0
        end = (
            sent_all[n + 1][1][0][0]
            if n + 1 < len(sent_all) and sent_all[n + 1][1]
            else float("inf")
        )
        for listener in people:
            if listener is talker:
                continue
            # The same packets every turn: match them in order, within this turn.
            got = [(w, p) for w, p in listener.arrived if start <= w < end]
            at = 0
            for when, packet in sent:
                due += 1
                found = next(
                    (i for i in range(at, len(got)) if got[i][1] == packet), -1
                )
                if found < 0:
                    missed += 1
                    continue
                at = found + 1
                delay = got[found][0] - when
                worst = max(worst, delay)
                late += delay > LATE_S
    share = (missed + late) / due if due else 1.0
    report.check(
        due > 0 and share <= 0.01,
        f"{len(people)} people in turns for {took / 60:.1f} min: packets on time",
        f"{due} due, {missed} missed, {late} later than {LATE_S} s, "
        f"worst {worst * 1000:.0f} ms",
    )
    if pid:
        cost = (cpu_s(pid) - used) / took
        print(f"INFO: the relay used {cost * 100:.1f} % of one processor here")
    for person in people:
        person.close()


# --- mumble: ATAK's way in, with a plain Mumble client ----------------------------

#: Mumble's own server image at the version Debian 13 packages, for a computer
#: without the package. Its program is /usr/bin/mumble-server there.
IMAGE = "mumblevoip/mumble-server:v1.5.735"


def mumble(a: argparse.Namespace) -> int:
    """Join browsers and a plain Mumble client (pymumble) through the node's code."""
    try:
        import pymumble_py3 as pymumble  # GPLv3, a test tool only, never on a node
        from pymumble_py3.constants import PYMUMBLE_CLBK_SOUNDRECEIVED
    except ImportError:
        print("NOT RUN: needs pymumble 1.6.1 and opuslib (pip), and libopus")
        return 2
    # pymumble 1.6.1 calls ssl.wrap_socket, which Python 3.12 removed.
    if not hasattr(ssl, "wrap_socket"):

        def wrap(sock: socket.socket, **_: object) -> ssl.SSLSocket:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
            return context.wrap_socket(sock)

        ssl.wrap_socket = wrap  # type: ignore[attr-defined]
    report = Report()
    slow: set[str] = set()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        run, state = folder / "run", folder / "state"
        run.mkdir()
        state.mkdir()
        (folder / "node.json").write_text(
            '{"role": "authority", "authority": "127.0.0.1"}'
        )
        vo.write(folder, {"on": True, "atak": True})
        subprocess.run(  # noqa: S603
            [
                shutil.which("openssl") or "openssl",
                *("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
                *("-keyout", str(run / "mumble.key"), "-out", str(run / "mumble.pem")),
                *("-subj", f"/CN={HOST}"),
            ],
            capture_output=True,
            check=True,
        )
        binary, start = a.server, subprocess.Popen
        if not binary:
            docker = shutil.which("docker") or "docker"
            binary = docker

            def start(command: list[str], **kw: object) -> subprocess.Popen[bytes]:
                user = f"{os.getuid()}:{os.getgid()}"
                return subprocess.Popen(  # noqa: S603
                    [
                        *(docker, "run", "--rm", "-i", "--network", "host"),
                        *("--user", user, "-v", f"{run}:{run}"),
                        *("--entrypoint", "/usr/bin/mumble-server", IMAGE),
                        *command[1:],
                    ],
                    **kw,
                )

        server = vo.MumbleServer(run, state, binary, start)
        voice = vo.Voice(folder, lambda address: address not in slow, mumble=server)
        relay = ThreadingHTTPServer(("127.0.0.1", 0), vo.make_handler(voice))
        relay.daemon_threads = True
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        stop = threading.Event()

        def ticks() -> None:
            while not stop.is_set():
                voice.tick()
                time.sleep(vo.TICK_S)

        threading.Thread(target=ticks, daemon=True).start()
        who = who_server()
        public = free_port()
        conf = nginx_conf(
            folder, who.server_address[1], relay.server_address[1], public
        )
        nginx = shutil.which("nginx") or "/usr/sbin/nginx"
        web = subprocess.Popen([nginx, "-c", str(conf), "-g", "daemon off;"])  # noqa: S603
        try:
            wait(
                lambda: (
                    len(server.links) == 2 and all(x.session >= 0 for x in server.links)
                ),
                30,
            )
            password = (state / "mumble-password").read_text().strip()
            heard: list[tuple[str, int, bytes]] = []
            charlie = pymumble.Mumble(
                "127.0.0.1",
                "CHARLIE",
                port=vo.MUMBLE_PORT,
                password=password,
                reconnect=False,
            )
            charlie.set_receive_sound(True)
            charlie.callbacks.set_callback(
                PYMUMBLE_CLBK_SOUNDRECEIVED,
                lambda user, chunk: heard.append(
                    (user["name"], len(chunk.pcm), chunk.pcm)
                ),
            )
            charlie.start()
            charlie.is_ready()
            names = [u["name"] for u in charlie.users.values()]
            report.check(
                vo.BRIDGE in names, "the browsers are in Mumble", ", ".join(names)
            )
            alpha, bravo = Client(public, "ALPHA"), Client(public, "BRAVO")
            wait(lambda: bool(bravo.states) and bravo.states[-1]["people"] == 3)
            report.check(
                bool(bravo.states) and bravo.states[-1]["people"] == 3,
                "the browser page counts the Mumble client in",
                str(bravo.states[-1]["people"] if bravo.states else "nothing"),
            )
            packets = opus_packets(3.0)
            speak(alpha, packets)
            time.sleep(1)
            from_alpha = [h for h in heard if h[0] == vo.BRIDGE]
            loud = sum(
                max(abs(x) for x in struct.unpack(f"<{n // 2}h", pcm)) > 1000
                for _, n, pcm in from_alpha
            )
            report.check(
                len(from_alpha) >= 0.9 * len(packets) and loud >= 0.5 * len(from_alpha),
                "the Mumble client hears a browser",
                f"{len(from_alpha)} pieces of sound for {len(packets)} packets, "
                f"{loud} loud",
            )
            tone = b"".join(
                struct.pack("<h", int(8000 * ((i // 60) % 2 * 2 - 1)))
                for i in range(48000 * 3)
            )
            before = {"ALPHA": len(alpha.arrived), "BRAVO": len(bravo.arrived)}
            charlie.sound_output.add_sound(tone)
            wait(lambda: bool(bravo.states) and bravo.states[-1]["who"] == "CHARLIE", 5)
            report.check(
                bool(bravo.states) and bravo.states[-1]["who"] == "CHARLIE",
                "the browsers are shown who talks in Mumble",
            )
            bravo.ask("talk")
            wait(lambda: bool(bravo.refused), 3)
            report.check(
                bravo.refused[-1:] == ["CHARLIE is talking. Wait until they stop."],
                "a browser cannot cut in on someone in Mumble",
                "; ".join(bravo.refused),
            )
            time.sleep(3.5)
            for name, browser in (("ALPHA", alpha), ("BRAVO", bravo)):
                got = len(browser.arrived) - before[name]
                report.check(
                    got >= 100,
                    f"{name} hears the Mumble client",
                    f"{got} packets, about {got * PACKET_S:.1f} s of its 3 s",
                )
            alpha.close()
            bravo.close()
            charlie.stop()
            # Someone whose link is slow, HaLow alone, is put out of Mumble.
            slow.add("127.0.0.1")
            delta = pymumble.Mumble(
                "127.0.0.1",
                "DELTA",
                port=vo.MUMBLE_PORT,
                password=password,
                reconnect=False,
            )
            delta.start()
            delta.is_ready()
            gone = wait(lambda: "DELTA" not in server.people(), 20)
            report.check(gone, "someone on a slow link is put out of Mumble")
            delta.stop()
            wrong = pymumble.Mumble(
                "127.0.0.1",
                "ECHO",
                port=vo.MUMBLE_PORT,
                password="wrong",  # noqa: S106 - a test of a refusal
                reconnect=False,
            )
            wrong.start()
            time.sleep(3)
            report.check("ECHO" not in server.people(), "a wrong password is refused")
            wrong.stop()
        finally:
            stop.set()
            web.terminate()
            web.wait(10)
            server.stop()
            who.shutdown()
    print("SIMULATED: pymumble stands in for ATAK's Vx plugin, which is untested.")
    return 0 if report.ok else 1


# --- node: a real TAK host -------------------------------------------------------


def node(a: argparse.Namespace) -> int:
    """Run step 3 against a real host, as the people in the file."""
    import onboarding_run as onboarding

    host = f"ots.{a.domain}"
    base = f"https://{host}"
    lines = [x.split() for x in a.people_file.read_text().splitlines() if x.strip()]
    if len(lines) < vo.LISTEN_MAX:
        print(f"NOT RUN: the file needs {vo.LISTEN_MAX} people")
        return 2
    cookies = []
    for name, password in lines[: vo.LISTEN_MAX]:
        browser = onboarding.Browser(base)
        browser.sign_in(name, password)
        jar = next(h for h in browser.opener.handlers if hasattr(h, "cookiejar"))
        cookies.append("; ".join(f"{c.name}={c.value}" for c in jar.cookiejar))
    report = Report()
    load(report, vo.PUBLIC_PORT, a.minutes, 0, tuple(cookies), host)
    print("SIMULATED people on a real node. Read load_run.py's result for chat.")
    return 0 if report.ok else 1


def main() -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("sim")
    s.add_argument("--minutes", type=float, default=2)
    m = sub.add_parser("mumble")
    m.add_argument("--server", default="", help="mumble-server; else Docker")
    n = sub.add_parser("node")
    n.add_argument("--people-file", type=Path, required=True)
    n.add_argument("--domain", default="ftx.lan")
    n.add_argument("--minutes", type=float, default=20)
    a = p.parse_args()
    return {"sim": sim, "mumble": mumble, "node": node}[a.mode](a)


if __name__ == "__main__":
    raise SystemExit(main())
