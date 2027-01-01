"""Send traffic in the Program Owner's order (2026-12-29), P0 first, P4 last.

- P0 and P1, emergencies, chat and positions: one TAK connection, so one mark.
- Push-to-talk voice (ftx_voice.py, B-44): behind those, ahead of maps (FINAL-SPRINT.md,
  part 5).
- P2, web pages, joining and the map to zoom 16: ordinary, no mark.
- P3 and P4, live video from a phone, TAK's files and map copies between nodes:
  background. Map zoom 17 and closer shares P2's port, so nginx paces it instead
  (templates/nginx-portal.conf, ftx_closer).

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Marks packets as they enter
or leave this node's bridge; the Wi-Fi and mesh drivers already act on the mark.
Linux net/wireless/util.c, cfg80211_classify8021d(): "skb->priority values from
256->263 are magic values to directly indicate a specific 802.1d priority".
net/batman-adv/main.c, batadv_skb_set_priority(), leaves such a value alone, so
one mark serves the phones' Wi-Fi and both mesh links.

Limits: the mark is not written in the packet, so each node marks for itself, and
a node that only relays between two others sends at ordinary priority. IPv4 only,
as TAK is on this network. It does nothing for traffic inside one download.

ftx_mesh.py runs this on its timer: a link that was made again has no marks.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from typing import Any

TC = "/usr/sbin/tc"
#: tc answers over netlink at once; this only ends a call that hangs.
TC_TIMEOUT_S = 10.0
BRIDGE = "br0"
#: 802.1d priority 5 is Wi-Fi's video queue and 1 its background queue (IEEE
#: 802.11 table "UP-to-AC mappings"; mac80211 ieee802_1d_to_ac). Not 6 or 7, the
#: voice queue: a crowd's chat there would take every turn from everyone else.
URGENT = 256 + 5
BACKGROUND = 256 + 1
#: Voice: 802.1d priority 4, the same Wi-Fi queue as chat (AC_VI) and ahead of the
#: ordinary one the maps use. Wi-Fi has no queue between the two: mac80211 gives each
#: priority a queue of its own (a TID), and the access category decides who waits,
#: so voice shares chat's category but not its queue. At most one talker's 24 kbit/s
#: to each listener (ftx_voice.py); a load that makes chat late stops voice shipping.
VOICE = 256 + 4
TCP, UDP = "6", "17"
#: The TAK connection, the TAK server's files and data packages, a phone's live
#: video (ftx_video.MEDIA_UDP) and voice (ftx_voice.PUBLIC_PORT, nginx's port for it
#: alone). Web pages and maps (443) share one port with the administrator's page and
#: stay ordinary.
PORTS = {
    (TCP, 8089): URGENT,
    (TCP, 8443): BACKGROUND,
    (UDP, 8189): BACKGROUND,
    (TCP, 8447): VOICE,
    # ATAK's voice, the Mumble server (ftx_voice.MUMBLE_PORT), both ways it talks.
    (TCP, 64738): VOICE,
    (UDP, 64738): VOICE,
}
#: Nodes copy maps from each other over plain HTTP (ftx_setup.py sync). A phone
#: uses this port too, so both ends must be nodes.
COPY_PORT = 80
PREF = re.compile(r"\bpref (\d+)\b")
Run = Callable[[list[str]], str | None]


def tc(args: list[str]) -> str | None:
    """Run tc; return what it printed, or None when it failed."""
    try:
        done = subprocess.run(  # noqa: S603
            [TC, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=TC_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def rules(nodes: str = "") -> dict[int, list[str]]:
    """Return each filter's arguments by its preference number.

    ``nodes`` is the network the nodes' own addresses are in, "" when not known:
    copies between nodes then stay ordinary.

    Both directions of a connection are matched, so the short answers that keep
    it moving are marked too. tc-skbedit(8) reads a priority as major:minor, hex.
    """
    out: dict[int, list[str]] = {}
    wanted = [(proto, port, mark, []) for (proto, port), mark in PORTS.items()]
    if nodes:
        both = ["match", "ip", "src", nodes, "match", "ip", "dst", nodes]
        wanted.append((TCP, COPY_PORT, BACKGROUND, both))
    for proto, port, priority, ends in wanted:
        for side in ("sport", "dport"):
            match = ["match", "ip", "protocol", proto, "0xff", *ends]
            match += ["match", "ip", side, str(port), "0xffff"]
            mark = ["action", "skbedit", "priority", f"0:{priority:x}"]
            out[len(out) + 1] = ["u32", *match, *mark]
    return out


def places(links: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Return where to mark: what this node sends, and what each port brings in."""
    names = {x.get("ifname") for x in links}
    ports = sorted(str(x["ifname"]) for x in links if x.get("master") == BRIDGE)
    out = [(BRIDGE, "egress")] if BRIDGE in names else []
    return out + [(name, "ingress") for name in ports]


def mark(links: list[dict[str, Any]], run: Run = tc, nodes: str = "") -> list[str]:
    """Put back missing marks; return the interfaces that refused them.

    A link with some marks missing is cleared and done again. Without marks all
    traffic is ordinary, as it was before, so a failure stops nothing.
    """
    refused = []
    wanted = rules(nodes)
    for name, way in places(links):
        shown = run(["filter", "show", "dev", name, way]) or ""
        if {int(n) for n in PREF.findall(shown)} == set(wanted):
            continue
        run(["qdisc", "del", "dev", name, "clsact"])  # fails when there is none
        steps = [["qdisc", "add", "dev", name, "clsact"]]
        for pref, rule in wanted.items():
            head = ["filter", "add", "dev", name, way, "protocol", "ip"]
            steps.append([*head, "pref", str(pref), *rule])
        if any(run(step) is None for step in steps):
            refused.append(name)
    return refused
