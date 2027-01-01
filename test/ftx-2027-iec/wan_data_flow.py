"""Cold-start the provisioned FTX stack in an isolated wired topology.

One actual OTS authority, one access-bridge surrogate, two synthetic native
EUDs. Linux veth links substitute for APs and both IP radio bearers.
The actual batman-adv kernel routes over the two inter-node hard links.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from lab_smoke import (
    MAPS,
    EventReader,
    Results,
    cot_connect,
    enroll,
    geochat,
    matching_chat,
    ots_bootstrap,
    required_maps,
    sa,
    tile_check,
)
from offline_smoke import check_isolation

HERE = Path(__file__).resolve().parent
HOST = "ots.ftx.lan"
NAMESPACES = ("ftxb", "ftxeuda", "ftxeudb")


# Preserve the existing lab window. Job 154007840638 saw ping return
# after three unreachable errors in two seconds, before the mesh converged.
MESH_WINDOW_S = 30
# The installed peerless first member of bat0 (ftx_mesh.ANCHOR, B-13).
ANCHOR = "bat0anchor"
PING = ["/usr/bin/ping", "-c", "1", "-w", "1", "10.77.0.1"]


def ping_once() -> bool:
    """Retry only no-reply status. Propagate command errors immediately."""
    result = subprocess.run(PING, check=False, stdout=subprocess.DEVNULL)  # noqa: S603
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def wait_for_mesh(
    probe: Callable[[], bool] = ping_once,
    clock: Callable[[], float] = time.monotonic,
    pause: Callable[[float], None] = time.sleep,
) -> float:
    """Measure only the ICMP probe window, excluding fault reconciliation."""
    start = clock()
    deadline = start + MESH_WINDOW_S
    attempts = 0
    while (now := clock()) < deadline:
        attempts += 1
        answered = probe()
        now = clock()
        if answered and now <= deadline:
            elapsed = now - start
            print(f"Mesh reply attempts={attempts} elapsed_s={elapsed:.3f}", flush=True)
            return elapsed
        left = deadline - now
        if left > 0:
            pause(min(0.1, left))
    print(f"Mesh timeout attempts={attempts} elapsed_s={now - start:.3f}", flush=True)
    raise subprocess.CalledProcessError(1, PING)


def ip(*args: str) -> None:
    """Apply a fixed synthetic network topology."""
    subprocess.run(["ip", *args], check=True)  # noqa: S603, S607


@contextmanager
def netns(name: str) -> Iterator[None]:
    """Open client sockets in a separate network namespace."""
    original = os.open("/proc/self/ns/net", os.O_RDONLY)
    try:
        with open(f"/run/netns/{name}", "rb") as target:
            os.setns(target.fileno(), os.CLONE_NEWNET)
        try:
            yield
        finally:
            os.setns(original, os.CLONE_NEWNET)
    finally:
        os.close(original)


def batctl(*args: str) -> None:
    """Configure the actual kernel mesh, not a stand-in routing algorithm."""
    subprocess.run(["batctl", *args], check=True)  # noqa: S603, S607


def attach_mesh(
    interfaces: tuple[str, str], mac: str, *, stable_primary: bool = True
) -> None:
    """Use the installed FTX BATMAN_IV configuration on both radio stand-ins."""
    batctl("routing_algo", "BATMAN_IV")
    if stable_primary:
        # As installed: templates/anchor.netdev is bat0's first member and
        # ftx_mesh.py adds the radios after it. ip-link(8) "dummy - Dummy
        # network interface". Linux net/batman-adv/hard-interface.c selects
        # the first active member: "if (!primary_if)" then
        # "batadv_primary_if_select(bat_priv, hard_iface);". Without it
        # (--unanchored) the first radio is primary, and stopping it changes
        # the node's originator address (ftx_mesh.py gives the effect).
        ip("link", "add", ANCHOR, "type", "dummy")
        ip("link", "set", ANCHOR, "address", mac[:-2] + "03", "mtu", "1560", "up")
        batctl("meshif", "bat0", "interface", "add", ANCHOR)
    for interface in interfaces:
        batctl("meshif", "bat0", "interface", "add", interface)
    for setting in ("distributed_arp_table", "multicast_mode", "bridge_loop_avoidance"):
        batctl("meshif", "bat0", setting, "0")
    ip("link", "set", "bat0", "address", mac)
    ip("link", "set", "bat0", "master", "br0")
    ip("link", "set", "bat0", "up")


def build_topology(*, stable_primary: bool = True) -> None:
    """Connect A and B over two independent batman-adv hard links."""
    for name in NAMESPACES:
        ip("netns", "add", name)
        ip("-n", name, "link", "set", "lo", "up")
    ip("-n", "ftxb", "link", "add", "br0", "type", "bridge")
    ip("-n", "ftxb", "addr", "add", "10.77.0.2/16", "dev", "br0")
    ip("-n", "ftxb", "link", "set", "br0", "up")

    for a, b in (("halow-a", "halow-b"), ("wifi-a", "wifi-b")):
        ip("link", "add", a, "type", "veth", "peer", "name", b)
        ip("link", "set", b, "netns", "ftxb")
        ip("link", "set", a, "mtu", "1560", "up")
        ip("-n", "ftxb", "link", "set", b, "mtu", "1560", "up")
    attach_mesh(
        ("halow-a", "wifi-a"), "02:77:00:00:01:02", stable_primary=stable_primary
    )
    ip("link", "set", "br0", "address", "02:77:00:00:01:01")
    with netns("ftxb"):
        attach_mesh(
            ("halow-b", "wifi-b"), "02:77:00:00:02:02", stable_primary=stable_primary
        )
        ip("link", "set", "br0", "address", "02:77:00:00:02:01")

    for name, port, address in (
        ("ftxeuda", "ap-a", "10.77.1.10/16"),
        ("ftxeudb", "ap-b", "10.77.2.10/16"),
    ):
        ip("link", "add", port, "type", "veth", "peer", "name", "eud")
        ip("link", "set", "eud", "netns", name)
        if name == "ftxeudb":
            ip("link", "set", port, "netns", "ftxb")
            ip("-n", "ftxb", "link", "set", port, "master", "br0")
            ip("-n", "ftxb", "link", "set", port, "up")
        else:
            ip("link", "set", port, "master", "br0")
            ip("link", "set", port, "up")
        ip("-n", name, "addr", "add", address, "dev", "eud")
        ip("-n", name, "link", "set", "eud", "up")


@contextmanager
def frame_loss(*links: str) -> Iterator[None]:
    """Interrupt both directions without administratively disabling a member."""
    from contextlib import ExitStack

    # tc-netem(8), loss random: "adds an independent loss probability to
    # the packets outgoing from the chosen network interface." Without
    # this qdisc the virtual links deliver normally. Use both endpoints.
    with ExitStack() as cleanup:
        for link in links:
            for suffix, prefix in (("a", []), ("b", ["ip", "netns", "exec", "ftxb"])):
                dev = f"{link}-{suffix}"
                cmd = [*prefix, "tc", "qdisc"]
                subprocess.run(  # noqa: S603
                    [*cmd, "add", "dev", dev, "root", "netem", "loss", "100%"],
                    check=True,
                )
                cleanup.callback(
                    subprocess.run, [*cmd, "del", "dev", dev, "root"], check=True
                )
        yield


def reconcile_radios(side: str) -> None:
    """Run the installed decision with a synthetic node manifest."""
    import ftx_mesh

    with tempfile.TemporaryDirectory() as directory:
        manifest = Path(directory) / "node.json"
        manifest.write_text(
            json.dumps({"mesh_links": [f"halow-{side}", f"wifi-{side}"]})
        )
        ftx_mesh.reconcile(manifest)


def assert_member(name: str, attached: bool) -> None:
    """Reject a successful ping over a path that was never disturbed."""
    import ftx_mesh

    link = next(row for row in ftx_mesh.inventory() if row["ifname"] == name)
    if (link.get("master") == ftx_mesh.MESH) != attached:
        raise RuntimeError(f"unexpected mesh membership for {name}")


@contextmanager
def radio_fault(bearer: str, remove: bool) -> Iterator[None]:
    """Exercise removal independently of an administrative stop."""
    local, peer = bearer + "-a", bearer + "-b"
    assert_member(local, True)
    if remove:
        ip("link", "delete", local)
    else:
        ip("link", "set", local, "down")
    try:
        reconcile_radios("a")
        if not remove:
            assert_member(local, False)
            with netns("ftxb"):
                reconcile_radios("b")
                assert_member(peer, False)
        try:
            yield
        except subprocess.CalledProcessError:
            # Inspect the failure before restoring either side.
            for node in ("authority", "ftxb"):
                prefix = [] if node == "authority" else ["ip", "netns", "exec", node]
                for table in ("interface", "neighbors", "originators", "transglobal"):
                    subprocess.run(  # noqa: S603
                        [*prefix, "batctl", "meshif", "bat0", table], check=False
                    )
            raise
    finally:
        if remove:
            ip("link", "add", local, "type", "veth", "peer", "name", peer)
            ip("link", "set", peer, "netns", "ftxb")
            ip("-n", "ftxb", "link", "set", peer, "mtu", "1560", "up")
        ip("link", "set", local, "mtu", "1560", "up")
        reconcile_radios("a")
        assert_member(local, True)
        with netns("ftxb"):
            reconcile_radios("b")
            assert_member(peer, True)


def require_anchor(header: str) -> None:
    """Reject a comparison if batctl cannot confirm the intended primary."""
    if f"MainIF/MAC: {ANCHOR}/" not in header:
        raise RuntimeError("Stable primary not observed")


def check_node(side: str, stable_primary: bool) -> None:
    expected = {"lo", "br0", "bat0", f"halow-{side}", f"wifi-{side}", f"ap-{side}"}
    if stable_primary:
        expected.add(ANCHOR)
        require_anchor(
            subprocess.check_output(
                ["batctl", "meshif", "bat0", "originators"],  # noqa: S607
                text=True,
            ).split("\n", 1)[0]
        )
    check_isolation(expected)


def isolation(*, stable_primary: bool = True) -> None:
    """Fail if any participant or node has an uplink or default route."""
    check_node("a", stable_primary)
    with netns("ftxb"):
        check_node("b", stable_primary)
    for name in ("ftxeuda", "ftxeudb"):
        with netns(name):
            check_isolation({"lo", "eud"})


def stored_chat_ids() -> set[str]:
    """Read only persisted location-free message identifiers from local SQL."""
    result = subprocess.run(
        [
            "/usr/sbin/runuser",
            "-u",
            "postgres",
            "--",
            "psql",
            "-XAt",
            "-d",
            "ots",
            "-c",
            "SELECT uid FROM geochat WHERE point_id IS NULL",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    return set(result.stdout.splitlines())


def check_delivery(
    sender: ssl.SSLSocket,
    receiver: EventReader,
    uid: str,
    label: str,
    results: Results,
    direction: str,
) -> str:
    """Verify a fresh position and exact message cross the local path."""
    mid = str(uuid.uuid4())
    message = "synthetic offline " + mid
    sender.sendall(sa(uid, label, 1.1, 1.2))
    sender.sendall(geochat(uid, label, message, mid))
    seen = receiver.read(8)
    chats = matching_chat(seen, mid)
    results.add(
        direction + " position",
        any(
            event.get("uid") == uid
            and event.find("point") is not None
            and event.find("point").get("lat") == "1.1"
            for event in seen
        ),
    )
    results.add(
        direction + " group chat",
        len(chats) == 1 and chats[0].findtext("detail/remarks") == message,
    )
    return f"GeoChat.{uid}.All Chat Rooms.{mid}"


def check_direct(
    sender: ssl.SSLSocket,
    receiver: EventReader,
    source: tuple[str, str],
    target: tuple[str, str],
    results: Results,
    direction: str,
) -> str | None:
    """Check one explicitly addressed message through native OTS."""
    from datetime import UTC, datetime

    from opentakserver.ftx_browser_position import group_chat_xml

    message = "synthetic direct " + uuid.uuid4().hex
    sender.sendall(group_chat_xml(*source, message, datetime.now(UTC), target).encode())
    seen = [
        event
        for event in receiver.read(8)
        if event.get("type") == "b-t-f" and event.findtext("detail/remarks") == message
    ]
    results.add(direction, len(seen) == 1)
    return seen[0].get("uid") if len(seen) == 1 else None


def run_browser(interpreter: Path, user: str, password: str, results: Results) -> None:
    """Run the compiled UI from the B-side client with trusted TLS."""
    env = {
        **os.environ,
        "HOME": "/root",
        "FTX_BROWSER_TEST_USERNAME": user,
        "FTX_BROWSER_TEST_PASSWORD": password,
    }
    with netns("ftxeudb"):
        proc = subprocess.run(  # noqa: S603
            [
                str(interpreter),
                str(HERE / "browser_ui_smoke.py"),
                "--origin",
                "https://ots.ftx.lan",
                "--network-role",
                "eud",
                "--disposable-lab",
            ],
            env=env,
            check=False,
            timeout=300,
        )
    results.add("compiled UI across B without WAN", proc.returncode == 0)


def main() -> int:
    """Run a real service path after provisioning, with WAN physically absent."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--browser-python", type=Path)
    parser.add_argument(
        "--unanchored",
        action="store_true",
        help="Leave out the installed bat0 anchor, to reproduce the radio primary",
    )
    args = parser.parse_args()
    stable = not args.unanchored
    if os.getpid() != 1:
        raise RuntimeError("requires isolated PID and network namespaces")
    args.out.unlink(missing_ok=True)
    results = Results()
    check_isolation({"lo"})
    ip("link", "set", "lo", "up")
    subprocess.run(  # noqa: S603
        ["/usr/bin/bash", str(HERE / "lab-up.sh")],
        env={**os.environ, "FTX_PRIVATE_HOSTS": "1"},
        check=True,
    )
    timings: dict[str, float] = {}
    print(f"Mesh diagnostic stable_primary={stable}", flush=True)
    build_topology(stable_primary=stable)
    isolation(stable_primary=stable)
    results.add("WAN absent before data flow", True)
    # Wait for the real mesh to learn both translation tables.
    with netns("ftxeudb"):
        timings["initial"] = wait_for_mesh()
    api = ots_bootstrap.Api("http://127.0.0.1:8081")
    pw = ots_bootstrap.read_secret(
        Path("/etc/fml-ftx/ots-admin.env"), "OTS_ADMIN_PASSWORD"
    )
    if not api.login("administrator", pw):
        raise RuntimeError("local authority login failed")
    run = secrets.token_hex(4)
    with tempfile.TemporaryDirectory(prefix="ftx-wan-") as directory:
        credentials = []
        for name, role in (("ftxeuda", "alpha"), ("ftxeudb", "bravo")):
            user, password = role + run, secrets.token_urlsafe(18)
            status, _ = api.post(
                "/api/user/add",
                {
                    "username": user,
                    "password": password,
                    "confirm_password": password,
                    "roles": ["user"],
                },
            )
            if status != 200:
                raise RuntimeError("synthetic account creation failed")
            with netns(name):
                cert, key, status = enroll(HOST, user, password, Path(directory))
            results.add(role + " offline enrollment", status == 200)
            if status != 200:
                raise RuntimeError("offline enrollment failed")
            credentials.append((cert, key))
        with netns("ftxeuda"):
            alpha = cot_connect(HOST, *credentials[0])
        with netns("ftxeudb"):
            bravo = cot_connect(HOST, *credentials[1])
        ua, ub = "ci-" + uuid.uuid4().hex, "ci-" + uuid.uuid4().hex
        ca, cb = "ALPHA-" + run, "BRAVO-" + run
        try:
            alpha.sendall(sa(ua, ca, 1.0, 1.0))
            bravo.sendall(sa(ub, cb, 1.0, 1.0))
            time.sleep(4)
            ra, rb = EventReader(alpha), EventReader(bravo)
            ids = {
                check_delivery(alpha, rb, ua, ca, results, "EUD A to B"),
                check_delivery(bravo, ra, ub, cb, results, "EUD B to A"),
            }
            direct = (
                check_direct(alpha, rb, (ua, ca), (ub, cb), results, "direct A to B"),
                check_direct(bravo, ra, (ub, cb), (ua, ca), results, "direct B to A"),
            )
            ids.update(mid for mid in direct if mid is not None)
            results.add("location-free messages persisted", ids <= stored_chat_ids())
            with netns("ftxeudb"):
                for path in required_maps(MAPS, results):
                    tile_check("maps.ftx.lan", path.stem, results)
                    url = f"http://maps.ftx.lan/maps/{path.name}"
                    # Whole files are for a cable; a phone on Wi-Fi is refused.
                    try:
                        urllib.request.urlopen(url, timeout=10).close()
                        code = 200
                    except urllib.error.HTTPError as e:
                        code = e.code
                    results.add("whole map refused to EUD B on Wi-Fi", code == 403)
                with urllib.request.urlopen(
                    "http://status.ftx.lan/status.json", timeout=10
                ) as reply:
                    results.add(
                        "MULE status to EUD B", isinstance(json.load(reply), dict)
                    )

            # Nominal data flow must pass before introducing any fault.
            if not results.ok:
                raise RuntimeError("nominal offline data flow failed")
            if args.browser_python is not None:
                run_browser(args.browser_python, user, password, results)
            for absent, surviving in (
                ("halow", "Wi-Fi"),
                ("wifi", "HaLow"),
            ):
                print(f"Interrupting {absent}, expecting {surviving}", flush=True)
                try:
                    with frame_loss(absent), netns("ftxeudb"):
                        timings[surviving + " surrogate alone"] = wait_for_mesh()
                        check_delivery(
                            alpha, rb, ua, ca, results, surviving + " surrogate alone"
                        )
                except subprocess.CalledProcessError:
                    # Inspect both nodes immediately after removing the loss rule.
                    for node in ("authority", "ftxb"):
                        print(f"Mesh after {absent} interruption: {node}", flush=True)
                        prefix = (
                            [] if node == "authority" else ["ip", "netns", "exec", node]
                        )
                        for table in ("interface", "neighbors", "originators"):
                            subprocess.run(  # noqa: S603
                                [*prefix, "batctl", "meshif", "bat0", table],
                                check=False,
                            )
                    raise
                time.sleep(5)
            for bearer in ("halow", "wifi"):
                for remove in (False, True):
                    phase = bearer + (" removed" if remove else " stopped")
                    print(phase, flush=True)
                    # This phase's own checks: an earlier failure, such as the
                    # browser's, is in the result already and is not this
                    # bearer's recovery (BB-183).
                    before = len(results.rows)
                    with radio_fault(bearer, remove), netns("ftxeudb"):
                        timings[phase] = wait_for_mesh()
                        check_delivery(alpha, rb, ua, ca, results, phase)
                        for path in required_maps(MAPS, results):
                            tile_check("maps.ftx.lan", path.stem, results)
                    # Prove the returned path serves traffic by itself.
                    other = "wifi" if bearer == "halow" else "halow"
                    with frame_loss(other), netns("ftxeudb"):
                        timings[phase + " then returned"] = wait_for_mesh()
                        check_delivery(
                            alpha, rb, ua, ca, results, phase + " then returned"
                        )
                    if not all(r["ok"] for r in results.rows[before:]):
                        raise RuntimeError(phase + " recovery failed")
            # Only now disconnect both IP bearers; LoRa is a separate plane.
            for interface in ("halow-a", "wifi-a"):
                ip("link", "set", interface, "down")
            try:
                with netns("ftxeudb"):
                    try:
                        socket.create_connection((HOST, 8089), timeout=3).close()
                    except OSError:
                        results.add("both IP bearers down: partition observed", True)
                    else:
                        results.add("both IP bearers down: partition observed", False)
            finally:
                for interface in ("halow-a", "wifi-a"):
                    ip("link", "set", interface, "up")
            with netns("ftxeudb"):
                timings["reconnected B"] = wait_for_mesh()
            bravo.close()
            with netns("ftxeudb"):
                bravo = cot_connect(HOST, *credentials[1])
            bravo.sendall(sa(ub, cb, 1.0, 1.0))
            time.sleep(3)
            check_delivery(alpha, EventReader(bravo), ua, ca, results, "reconnected B")
            if args.browser_python is not None:
                # The final synthetic account was enrolled from B.
                run_browser(args.browser_python, user, password, results)
        finally:
            alpha.close()
            bravo.close()
    isolation(stable_primary=stable)
    results.add("WAN absent after data flow", True)
    evidence = {
        "tier": "SIMULATED",
        "topology": "real OTS, BATMAN_IV, two IP radio surrogates, two native EUDs",
        "stable_primary": stable,
        "icmp_wait_s": timings,
        "wan_denied": True,
        "results": results.rows,
    }
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    return 0 if results.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
