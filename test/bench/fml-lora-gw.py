#!/usr/bin/env python3
"""A bench IP <-> LoRa TAK gateway that is just another client of tak.field.

    TAK EUDs (any bearer) -> tak.field ingress -> authoritative TAK server
        <- this gateway (TLS client) -> Meshtastic radio (serial) -> LoRa EUDs

WHAT THIS IS. A bench instrument for FML-ADR-048's third option -- PyTAK plus the
Meshtastic Python API, glue only -- chosen by the Program Owner on 2026-10-18
because option 1 (OpenTAKServer's Meshtastic path) is unavailable whenever a TAK
Server backend holds authority, and option 2 (TAK Meshtastic Gateway) bridges a
single TAK client over multicast rather than a server. The reasons, and what
FML-ADR-048 asks of an option-3 component before it may leave the bench, are in
the evidence note that cites this file. It is not a `services/` component.

Being a client of tak.field, it follows whichever backend the ingress makes
authoritative and reconnects across a swap. Transport is PyTAK
(`pytak.protocol_factory`, FML-ADR-033); this file adds the reconnect loop PyTAK's
workers lack, and the translation.

MULTICAST MODE. With ``--tak multicast`` the TAK side is not a server but ATAK's
default mesh groups on one interface (SA and GeoChat, CoT XML only, time-to-live
1, no loopback), for a node with no TAK server of its own. It is meant to run
with ``--standby-while-reachable`` as the FTX access node's LoRa fallback
(``docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md`` section 5). This is close
to what option 2 above does; it lives here because option 2 has no standby, so
with the IP link up it would put every message on the air a second time.
Direct messages use ATAK's direct TCP port (DIRECT_PORT): the people behind the
other node are given this gateway's own port as their endpoint, so a phone's
direct message to one of them comes here; a direct message for one phone goes
to the endpoint that phone gave in its SA, not to the chat group.

WHAT IT CARRIES. GeoChat and PLI only (Meshtastic bandwidth), in FML-ADR-070's
encoding: upstream's TAKPacket on the ATAK plugin port, sender in
`Contact.callsign`, recipient in `GeoChat.to`. With ``--lora-format text`` it
instead speaks plain Meshtastic text, so the stock Meshtastic app can be an EUD.

STRING ENCODING. Upstream senders compress TAKPacket strings with Unishox2 and
set `is_compressed`: OpenTAKServer compresses all of them, the TAK Meshtastic
Gateway its chats. This gateway reads both forms, honouring the flag, with a
bounded decoder (`unishox2_decode.py`) and upstream's own string limits. It
**sends plain strings**: the TAK Meshtastic Gateway honours the flag and reads
them. OpenTAKServer's Meshtastic path does not (it decompresses every string),
so this gateway must not share a channel with one; a plain PLI there becomes a
garbage contact (``TBR-NET-02/2026-10-23``). A bench-instrument choice, recorded
in that evidence; a `services/gateways/` component would need its own ADR.

THE RULES IT HOLDS, and where they come from:

- Only the configured **rooms** are relayed (``--room``, repeatable). The
  default is "All Chat Rooms", the Program Owner's field policy (2026-10-18). A
  gateway attached to a server with users outside the test (for example a live
  pilot server) must instead name a bench-only room, so that server's shared
  room is never put on the air.
- A **direct message** is resolved with `mule.recipients.decide_delivery`. An
  unresolved recipient is **refused**, never widened to a room (CONOPS 23, the
  addressing specification's fail-closed rule).
- A message that does not fit the 231-byte usable payload is **refused**
  (`mule.recipients.fits_payload`, FML-ADR-070), not truncated.
- **One identity across bearers.** The sender's real uid rides in
  ``Contact.device_callsign``, the field OpenTAKServer's own encoder fills
  (``TBR-NET-02/2026-09-28``), and the far gateway reuses it, so an EUD keeps the
  same uid whether a client reaches it over IP or LoRa. A uid that already
  belongs to a client on this gateway's own server is refused as a claim and
  replaced by a minted one (``FMLR-<node>-<callsign>``), as is a sender that
  carried none. A LoRa radio that used a phone's uid before the phone was heard
  speaks for it only until the phone's own position arrives on this side.
- **Loop prevention** is by sender: anything whose sender uid is this gateway's
  own, or a remote EUD's uid it relays for, is an echo and is dropped; a
  chat reaching several of its sessions is acted on once (by messageId, or by
  what its sender put in it where it has none). This does NOT dedupe across
  two gateways attached to one server: with the IP mesh
  up, two gateways would each relay the same traffic. ``--standby-while-reachable``
  is the fix (plan S3): such a gateway relays nothing, either way, while it can
  open a TCP connection to the authority, and only after FAILOVER_AFTER failed
  probes in a row; it stands by again after FAILBACK_AFTER successes.
- A uid this gateway itself put on LoRa that comes back from LoRa is an echo
  and is refused, so a node that re-sends LoRa traffic cannot loop it.
- Bare Meshtastic text is attributed to a TAK identity only when its node sent
  a TAKPacket with exactly one identity in the last ATTRIBUTION_WINDOW_S;
  otherwise it keeps the radio's name. That covers OpenTAKServer, which sends
  a room chat as text from the sender's own node number after its PLI.
- LoRa packets are accepted only on the named private channel, or as a direct
  message addressed to this node.
- While the server connection is down, LoRa->TAK items are held (bounded count
  and age) and sent on reconnect; on every (re)connect the gateway announces its
  own SA first, because OpenTAKServer delivers nothing to a connection that has
  not sent one.

The log is one JSON line per decision and carries no coordinates.

Usage:
  fml-lora-gw.py --host tak.field --cert C --key K --ca CA [--room R ...]
                 [--lora-format tak|text] [--no-hostname-check]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import configparser
import copy
import faulthandler
import glob
import hashlib
import hmac
import ipaddress
import itertools
import json
import math
import os
import queue
import random
import re
import socket
import struct
import sys
import threading
import time
import traceback
import uuid
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import atak_forwarder
import lora_load
import medevac
import remote_users
import tak_alerts
import team_marker
from unishox2_decode import Unishox2Error
from unishox2_decode import decode as unishox2_decode

from mule.recipients import (
    LoraPayloadBudget,
    decide_delivery,
    fits_payload,
)

ALL_CHAT = "All Chat Rooms"
CHANNEL = "MULE-TEST"
#: Not "MESH-": iTAK appears to treat MESH-* contacts as reachable only through
#: its own Meshtastic radio and silently drops replies to them (bench, 2026-10-18).
MESH_PREFIX = "FMLR-"
#: The uid prefix for a plain Meshtastic radio's own position. It matches the
#: phone apps' "Mesh to CoT" uid, MESHTASTIC-%08X (Meshtastic-Android 2.8.5
#: MeshNodeCoTConversion.kt, aligned with Meshtastic-Apple TAKMeshtasticBridge),
#: so one radio is one marker whichever bridge drew it.
NODE_PREFIX = "MESHTASTIC-"
#: Meshtastic's "everyone" address (meshtastic-python BROADCAST_NUM), never a sender.
BROADCAST_NUM = 0xFFFFFFFF
#: One interval for every mule and radio that lies still (Program Owner,
#: 2026-12-29): each mule's pin goes over LoRa this often (B-68), and a radio is
#: set to it (ftx_radio.POSITION_EVERY_S, B-70).
MULE_PIN_S = 3600.0
#: A mule that has moved this far is sent sooner, at most this often: half as often
#: as a radio (ftx_radio.MOVED_M, MOVED_EVERY_S), as a mule's pin takes about 4 s on
#: the air and a radio's position 0.7 s. So is every mule when someone on radio only
#: is heard anew: they should not wait an hour for them.
MULE_MOVED_M, MULE_PIN_SOON_S = 100.0, 600.0
#: How long a radio's marker, and a mule's on LoRa, stays fresh on the TAK map: two
#: and a half turns, so that one lost on the air changes nothing. Each says when it
#: was last heard, as the marker of a radio that has gone looks the same until then.
NODE_STALE_S = 2.5 * MULE_PIN_S
#: A mule's marker on Wi-Fi is sent every PLACES_S, so it needs no such time.
PLACE_STALE_S = 900.0
#: A radio's fix stamped more than this far ahead of the gateway's clock is not
#: believed; the relay time is used instead. Clock steps of a few seconds
#: between a GPS radio and a chrony-fed node are expected.
FIX_AHEAD_S = 60.0
#: A fix stamped before this is a radio with no real clock, not an old fix:
#: Meshtastic radios without a valid time send 0 (PositionModule.cpp).
EARLIEST_FIX = datetime(2026, 12, 1, tzinfo=UTC).timestamp()
#: Channel position_precision that keeps a radio's full fix (32 bits).
FULL_POSITION_PRECISION = 32
#: CoT type for a radio that is not a TAK user: equipment, sensor. The same type
#: the Meshtastic ATAK plugin 1.1.42 drew Meshtastic nodes with.
NODE_COT_TYPE = "a-f-G-E-S"
#: FML-ADR-070: the usable Meshtastic payload is 231 bytes.
USABLE_BYTES = 231
#: Measured 2026-10-18 on the bench's meshtastic 2.7.11 protobufs: a chat
#: TAKPacket costs 10 bytes beyond its three strings, 11 or 12 once a length
#: passes 127. 12 is the upper bound for any body inside the 231-byte budget.
TAK_FRAMING_BYTES = 12
#: Carrying the sender's uid in Contact.device_callsign costs its length plus a
#: 2-byte tag and length prefix (a uid is under 128 bytes).
UID_FRAMING_BYTES = 2
#: What a carried uid may look like: ATAK/iTAK UUIDs, ANDROID-* ids, Windows SIDs.
UID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@-]{0,63}")
#: The Meshtastic Apple app sends a GeoChat's messageId after the sender's uid
#: in Contact.device_callsign: "<uid>|<messageId>" (Meshtastic-Apple
#: TAKMeshtasticBridge.createSmuggledDeviceCallsign, read at 306c0d3,
#: 2026-11-26; parseDeviceCallsign splits at the first "|"). Without the split
#: the whole value fails UID_PATTERN, the sender's chats get a minted uid while
#: their positions keep the real one, and each relay gets a new messageId.
SMUGGLE_SEPARATOR = "|"
#: How a chat event's own uid begins; carried_uid() reads the sender out of it.
CHAT_EVENT_PREFIX = "GeoChat."
#: What a carried messageId may look like: ATAK/iTAK use UUIDs.
MESSAGE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
# A Meshtastic node id as the python library names it: "!" and the 32-bit node
# number in eight hex digits (meshtastic mesh_interface: f"!{num:08x}").
NODE_ID = re.compile(r"![0-9a-f]{8}")
# How long a TAK user heard on LoRa stays on --heard's list (an hour).
HEARD_WINDOW_S = 3600.0
# Map pins and other markers (FTX backlog B-20), on port 257 (atak_forwarder).
# CoT types relayed, by prefix: markers ("a-" without a TAK client's takv or
# contact endpoint, which is a person's position), map points, routes and
# drawings. Chat, pings and deletes are not. Emergencies are, but not as pins:
# tak_alerts.py.
PIN_TYPE_PREFIXES = ("a-", "b-m-p-", "b-m-r", "u-d-")
# Server details a pin does not need on the air.
PIN_STRIP = ("_flow-tags_", "__serverdestination", "__meshtastic")
# The largest compressed pin sent: three source blocks for either app, so at
# most five packets an app, ten for both. A spot-map pin with a sentence of
# remarks compressed to 449 bytes (lab, 2026-12-14): five packets an app.
PIN_MAX_ZLIB = 3 * atak_forwarder.PLUGIN_BLOCK - 1
# At most this many port 257 packets in PIN_WINDOW_S. At LongFast a full
# packet is about 1.6 s on air (FountainChunkManager's estimate), so 30 is
# about 48 s in ten minutes, 8 % of the channel; the firmware holds sends back
# above 40 % channel use.
PIN_PACKET_BUDGET = 30
PIN_WINDOW_S = 600.0
#: Packets of that budget kept for new pins while missed ones go out again (B-54).
CATCH_UP_RESERVE = 10
#: The contact address the Meshtastic Apple app writes on every event it passes
#: on, a marker's too (TAKMeshtasticBridge.swift; bench, 2026-12-28).
APP_ENDPOINT = "0.0.0.0:4242:tcp"
# An unchanged pin is not sent again within this, nor sent back to LoRa when
# the server relays one this gateway brought in from LoRa.
PIN_REPEAT_S = 1800.0
#: How long a pin with no airtime left waits for some. Only its newest version does.
PIN_WAIT_S = 1800.0
#: Versions of one pin remembered, to tell a repeat from an edit.
PIN_VERSIONS = 8
# Exit status when the radio goes away (EX_TEMPFAIL, sysexits.h): the library
# reports the loss and keeps the process alive, which left the gateway silently
# dead in the lab (2026-12-14), so the gateway exits and systemd restarts it.
RADIO_LOST_EXIT = 75
# Exit status when a background task ends with an error (EX_SOFTWARE): the
# watchdog alone would keep reporting a gateway that no longer relays.
TASK_FAILED_EXIT = 70
# How long the server may leave sent data unacknowledged before the connection
# counts as lost (Linux tcp(7), TCP_USER_TIMEOUT). The gateway sends its own SA
# every 30 s, so a server that lost power is noticed within about a minute.
SERVER_SILENT_MS = 30_000
# What one malformed or impossible message can raise while it is translated.
# RecursionError too: a frame the depth check missed must still cost only itself.
BAD_MESSAGE = (
    ValueError,
    OverflowError,
    TypeError,
    AttributeError,
    LookupError,
    RecursionError,
)
#: Deepest element nesting a CoT event may have, the event itself being 1. Real
#: CoT goes four or five deep (event/detail/__chat/chatgrp); ElementTree writes
#: an event out again by recursion, so a deeply nested one, which fits in one
#: 142-byte LoRa transfer once compressed, ended the gateway (bug hunt).
COT_DEPTH_MAX = 32
# How often the gateway looks at itself and tells systemd it is alive, when started
# with Type=notify and WatchdogSec= (templates/units/ftx-lora-gw.service). Quoted
# from sd_watchdog_enabled(3), systemd 257: "It is recommended that a daemon sends a
# keep-alive notification message to the service manager every half of the time
# returned here." 5 s is well inside half of the unit's 35 s.
WATCHDOG_PING_S = 5.0
#: A radio call that has not returned after this long is stuck (BB-121): the
#: gateway names the line it waits on and exits, and systemd starts it again
#: RestartSec= (10 s) later, about 45 s in all. Twice in one day on the bench the
#: whole gateway stood for the unit's old 180 s (2026-12-30). An ordinary call
#: returns in well under a second: the library pauses 0.1 s after each write
#: (meshtastic 2.7.11, StreamInterface._writeBytes).
RADIO_STUCK_S = 35.0
#: How many times a packet the radio refuses is given to it, in all. Each try
#: waits its turn in the gateway's queue again. An emergency, its answer, the
#: heartbeat and acknowledgements get many more: with the radio's queue full of
#: others' packets, three tries were all refused in the first second of the
#: hour-long run (test_lora_freeze.py). Both are judgements.
REFUSED_TRIES = 3
URGENT_TRIES = 60
#: Packets remembered until the radio answers for them; it answers within a second.
SENT_MAX = 64
#: Where RadioThread keeps a packet's tries while it waits on the radio's thread.
TRIES = "_tries"
#: Exit status for a stuck radio (EX_IOERR, sysexits.h), so the unit's
#: ExecStopPost can tell it from the other ways the gateway ends.
RADIO_STUCK_EXIT = 74
# Seconds between port 257 packets this gateway sends (the plugin waits 1.6 s
# at LongFast, getInterPacketDelay).
FORWARDER_GAP_S = 2.0
#: Plain Meshtastic text is sent as "CALLSIGN: body".
TEXT_FRAMING_BYTES = 2
QUEUE_MAX = 50
QUEUE_AGE_S = 120.0
#: Entries each per-uid table holds at most; the least recently set goes first.
#: Positions from made-up uids, on the access network or the server, grew them
#: without limit (bug hunt: 20,000 in one instant). Far above the people an
#: exercise has, so a real one is evicted only by a flood.
UID_TABLE_MAX = 1024
#: With pli_spacing_s set, positions slow down as people join, so the air they use
#: stays the same (Program Owner, 2026-12-27): each person's interval is the
#: spacing times the people, a LoRa-only person counted this many times. The radio
#: is all that person has, and theirs are on the air too. Two is a judgement.
LORA_ONLY_WEIGHT = 2
#: The longest interval. Past this a position says little about where someone is.
PLI_SLOWEST_S = 600.0
#: A phone counts this long after it was last heard, and a LoRa-only person this
#: long. A radio that lies still sends once an hour (ftx_radio.POSITION_EVERY_S), so
#: it may drop out of the count between turns: it then uses next to no air.
PHONE_COUNTS_S = 300.0
RADIO_COUNTS_S = 1800.0
#: Positions put on LoRa per pli_interval_s, every sender together: half the
#: held-packet queue, so positions alone never fill it and push chat out. Each
#: made-up uid used to get its own position on the air (bug hunt).
PLI_BUDGET = QUEUE_MAX // 2
#: Of those, the places kept for phones already refused, in the order they were
#: refused: with more phones than places, sending in a steady order, the same
#: ones got every place. The rest stay first come, first served, so made-up uids
#: that send once and go cannot hold the whole budget idle. Half is a judgement.
PLI_RESERVED = PLI_BUDGET // 2
#: A refused phone keeps its turn this many pli_interval_s after it last sent.
PLI_WAIT_INTERVALS = 3
#: Places in the radio's send queue kept for the heartbeat and acknowledgements.
#: With no place left, meshtastic 2.7's sendData() sleeps until there is one, and
#: this whole program with it: with 48 chats a minute the standby heard no
#: heartbeat for over 150 s, near the 180 s at which it takes over, and the
#: phones' clock readings were 85 s late (two Pi 4s, 2026-12-19).
RADIO_RESERVE = 2
#: Places kept from pins for everything else. The radio holds 16, and pins took all
#: but the reserve: at about 1.6 s each a chat then waited 19.5 s (twin, 2026-12-29).
PIN_LEAVES = 8
#: What the radio sends first of what it holds (MeshPacket.Priority, mesh.proto:
#: BACKGROUND 10, DEFAULT 64, HIGH 100). The firmware sorts by it
#: (MeshPacketQueue::enqueue). meshtastic-python calls every packet RELIABLE, 70,
#: which left them in the order they came. An acknowledgement keeps that 70.
PRIORITY_CHAT, PRIORITY_POSITION, PRIORITY_PIN = 100, 64, 10
#: A mule sent in its short form: behind people, ahead of pins (lora_load.py).
PRIORITY_MULE = 32
#: Put before a mule's name in that form, which phones draw as a person.
TEAM_LABEL = "TEAM "
#: The radio reports its free places after each packet it is given, and by itself
#: only once it was full. So with the reserve reached, try one packet this often.
RADIO_RETRY_S = 5.0
#: The last free place is an emergency's: anything else takes it only after this long,
#: when the radio has surely sent some and only its report is old. With the place taken,
#: ending an emergency took 12 to 14 s on two simulated radios (2026-12-28).
LAST_PLACE_S = 10.0
RADIO_POLL_S = 0.25
#: How often the team marker's setting and the list of who is where are read again.
TEAMS_READ_S = 5.0
#: MeshPacket.Priority.ALERT (mesh.proto): the radio sends these before what already
#: waits in its queue. sendData() gives everything else RELIABLE, 70.
ALERT_PRIORITY = 110
#: A medevac request: behind an emergency, ahead of chat (medevac.py). The firmware
#: sorts by the number, so one between two of its own names is in order.
PRIORITY_MEDEVAC = 105
#: The answer to an emergency from LoRa: behind emergencies, ahead of medevac
#: requests and chat (Program Owner, 2026-12-30). Between two of the firmware's own
#: numbers, so it is sorted where it should be, as PRIORITY_MEDEVAC is.
PRIORITY_ANSWER = 107
#: What the relaying node tells the person whose emergency it heard on LoRa, once for
#: the emergency and once for its end. The first is the Program Owner's wording
#: (FINAL-SPRINT.md, part 1); the second follows it.
EMERGENCY_HEARD = "{node} received your emergency. This is not a promise of help."
EMERGENCY_END_HEARD = "{node} received the end of your emergency."
#: Per kind of port 257 packet, by its rank in the queue: what the radio is told, and
#: the places that stay free for what is more urgent.
RANK_PRIORITY = (ALERT_PRIORITY, PRIORITY_MEDEVAC, PRIORITY_PIN)
RANK_LEAVES = (0, RADIO_RESERVE, PIN_LEAVES)
#: One server session per EUD behind a remote MULE (see Gateway.proxy). Up to
#: eight EUDs sit behind a MULE; the totals bound what one gateway will hold open.
PROXY_PER_NODE = 8
PROXY_TOTAL = 32
PROXY_IDLE_S = 900.0
#: Seconds a position just heard over LoRa stays current on the TAK map.
PLI_STALE_S = 180.0
#: After a phone's own position arrives from the server, it is connected itself:
#: for this long the gateway opens no session on its behalf (BB-50).
DIRECT_S = 60.0
#: The wait before reconnecting to the server, doubled after each try that does
#: not connect, up to RECONNECT_MAX_S, and back to the first once one connects.
#: A fixed 2 s had the gateway and each of its sessions for people behind
#: another node (up to PROXY_TOTAL) retry a server that was down every 2 s (bug
#: hunt). The cap stays short of QUEUE_AGE_S, so held items outlive one wait.
RECONNECT_FIRST_S = 2.0
RECONNECT_MAX_S = 30.0
#: The platform this program names in the positions it builds.
GW_PLATFORM = "FML-LORA-GW"
#: ATAK's default multicast groups, for a gateway with no TAK server behind it
#: (FTX LoRa fallback, docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md
#: section 5). ATAK-CIV source at 889eee2 (2024-10-18): CotService
#: _addDefaultInputs adds "SA Multicast" 239.2.3.1:6969 as input and output;
#: ChatManagerMapComponent sends All Chat Rooms to 224.10.10.1:17012
#: (chat_preferences.xml defaults).
SA_GROUP = ("239.2.3.1", 6969)
CHAT_GROUP = ("224.10.10.1", 17012)
#: The first byte of a TAK protocol version 1 mesh datagram (0xbf, then the
#: version, then 0xbf); version 0 is the CoT XML this gateway decodes.
TAK_PROTO_MAGIC = b"\xbf"
#: Link-local only: the access network is one bridge and nothing routes it.
MULTICAST_TTL = 1
#: ATAK's direct CoT port, for direct messages in multicast mode. ATAK-CIV
#: source at 889eee2 (2024-10-18): CotService _addDefaultInputs adds
#: "0.0.0.0:4242:tcp" ("Default TCP"); GeoChatService gives a peer's chat
#: endpoint as NetworkUtils.getIP() + ":4242:tcp"; and CommsMapComponent
#: sendCoTToEndpoint sends to a "host:port:tcp" endpoint with
#: commo.sendCoTTcpDirect, refusing any other protocol. So a contact whose SA
#: names "<node>:4242:tcp" gets its direct messages there. How ATAK reads a
#: contact's SA endpoint is in its commo library, not read here (owner test
#: O-17 checks it on a phone).
DIRECT_PORT = 4242
#: The TAK host's heartbeat between nodes (FTX backlog B-26). Only this
#: program's own gateways read it: no EUD or stock gateway has a field for "this
#: node is the TAK host, takeover number N" (FML-ADR-049 records authority over
#: the field IP network, which is the link the heartbeat must tell apart from
#: a dead host), so it rides Meshtastic's PRIVATE_APP port, which stock nodes
#: relay and ignore. About 90 bytes, about 0.7 s on air at US LongFast, once a
#: minute from the host only: under 2 % of the channel.
#:
#: Program Owner, 2026-12-18 ("Heartbeat: yes", on an audit finding that one
#: forged packet could make the host step down): it goes only on the nodes'
#: own channel (--nodes-channel, a key no participant radio holds) and carries
#: a keyed hash over its fields, the sender and a counter that only grows, so a
#: forged, altered or replayed heartbeat is dropped. The key is shared by every
#: node; any node can speak for itself, nobody else can.
#: portnums.proto: ATAK_PLUGIN_V2 = 78, how the phone apps send TAK from firmware
#: 2.8.0 on. Not read here (B-19); a library that does not know it gives the number.
NEWER_TAK = ("ATAK_PLUGIN_V2", 78)
HEARTBEAT_PORT = 256  # meshtastic.protobuf.portnums_pb2.PRIVATE_APP
HEARTBEAT_MAGIC = b"FTXHB2 "
#: The keyed hash kept, in bytes: 128 bits, sent as 22 base64 characters.
HEARTBEAT_TAG_BYTES = 16
HEARTBEAT_S = 60.0
#: How often a host that failed its start-up check looks again (B-37).
FAILED_POLL_S = 3.0
#: A host handing over sends three heartbeats this far apart, then stops.
HANDOVER_REPEAT_S = 10.0
#: And how many times: one lost packet must not cost the handover.
HANDOVER_REPEATS = 3
HEARTBEAT_MAX = 120
#: How far ahead of this node's clock the floor for a sender's next counter may
#: be set. A sender's counter is its clock (next_heartbeat_seq), so one further
#: ahead is a wrong clock or a forgery by a holder of NODES_KEY: it is still
#: taken, but the floor kept is at most this far ahead of now. One forged
#: counter near 2**53 used to refuse the real host's heartbeats for good (bug
#: hunt); now for this long at most. A judgement, not a measurement: well over
#: the skew between two clocks chrony keeps together, and short of the hours a
#: lock-out used to last at least.
HEARTBEAT_AHEAD_S = 600.0
#: Hex digits of the SHA-256 of the host's blocked-users.map that a heartbeat
#: carries, so a standby can tell whether its copy has the host's latest
#: blocks (Program Owner, 2026-12-18). The same rule as
#: ftx_replica.blocked_digest; 48 bits keeps the heartbeat under HEARTBEAT_MAX.
BLOCKED_DIGEST_HEX = 12
#: The endpoint a TAK server contact carries ("streaming", via the server).
SERVER_ENDPOINT = "*:-1:stcp"
#: Bounds on what a phone may send the direct port in one connection.
DIRECT_READ_MAX = 65536
DIRECT_TIMEOUT_S = 10.0
DIRECT_CONNECTIONS_MAX = 16
#: One CoT event in a direct TCP stream (XML, TAK protocol version 0).
EVENT_RE = re.compile(rb"<event\b[^>]*/>|<event\b.*?</event>", re.DOTALL)
#: A standby gateway relays only while the authority's TAK server cannot be
#: reached, so each message crosses LoRa once while HaLow is up (FML-ADR-026:
#: LoRa is the degraded plane). One TCP connect probe every PROBE_INTERVAL_S;
#: FAILOVER_AFTER failures in a row make it relay (about 30 s), and
#: FAILBACK_AFTER successes in a row make it stand by again (about 60 s), so a
#: link that flaps does not switch on every probe.
PROBE_INTERVAL_S = 10.0
PROBE_TIMEOUT_S = 5.0
FAILOVER_AFTER = 3
FAILBACK_AFTER = 6
PROXY_SA_REFRESH_S = 60.0
SEEN_MESSAGE_TTL_S = 600.0
#: A phone not heard on Wi-Fi for this long has left it, and its uid may come from
#: a radio (approved by the Program Owner, 2026-12-22, with its cost: someone with
#: the channel key could then pose as that person).
LOCAL_SILENT_S = 120.0
#: Upstream's own string limits (meshtastic protobufs, atak.options max_size),
#: applied to each decoded TAKPacket string in UTF-8 bytes.
CALLSIGN_MAX = 120
UID_MAX = 120
MESSAGE_MAX = 200
TO_MAX = 120
#: The uid field with a messageId after it (SMUGGLE_SEPARATOR). An iPhone's chat
#: went over UID_MAX here and was refused whole (bench, 2026-12-28), so it may be
#: as long as the packet; the uid and the id are each checked after the split.
UID_AND_MESSAGE_ID_MAX = USABLE_BYTES
#: OpenTAKServer sends a room chat as bare Meshtastic text from the sender's
#: own per-EUD node number, just after that node's TAKPacket PLI; 4.5 s apart
#: through the bench relay (2026-10-23). Text is attributed to that PLI's
#: identity only within this window.
ATTRIBUTION_WINDOW_S = 15.0
ATTRIBUTION_MAX_NODES = 256


def log(ev: str, **kw: Any) -> None:  # noqa: ANN401 (free-form JSON fields)
    """Print one JSON log line."""
    print(json.dumps({"ev": ev, "t": round(time.time(), 3), **kw}), flush=True)


def cot_time(offset: float = 0, at: float | None = None) -> str:
    """Return a CoT timestamp offset seconds from now (or from the epoch time at)."""
    base = datetime.now(UTC) if at is None else datetime.fromtimestamp(at, UTC)
    t = base + timedelta(seconds=offset)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def fix_time(position: dict[str, Any], now: float) -> float | None:
    """Return when a radio took its fix, if it says and the time is sane.

    Firmware 2.7.26 puts the GPS solution's time in ``timestamp`` when the
    radio's position flags ask for it, and the time it built the report in
    ``time`` when it has a valid clock, else 0 (PositionModule.cpp
    allocPositionPacket). mesh.proto: timestamp is the "actual timestamp of GPS
    solution". The first sane one wins; None means the radio gave no usable
    time and the gateway's own receive time stands (CONOPS section 28).
    """
    for key in ("timestamp", "time"):
        t = position.get(key)
        if isinstance(t, int | float) and EARLIEST_FIX <= t <= now + FIX_AHEAD_S:
            return float(min(t, now))
    return None


# ---------------------------------------------------------------- CoT builders


def _event(
    typ: str,
    uid: str,
    point: tuple[float, float, float],
    stale: float,
    how: str,
    at: float | None = None,
) -> tuple[ET.Element, ET.Element]:
    ev = ET.Element(
        "event",
        {
            "version": "2.0",
            "type": typ,
            "uid": uid,
            "how": how,
            "time": cot_time(at=at),
            "start": cot_time(at=at),
            "stale": cot_time(stale, at=at),
        },
    )
    lat, lon, hae = point
    ET.SubElement(
        ev,
        "point",
        {
            "lat": f"{lat:.7f}",
            "lon": f"{lon:.7f}",
            "hae": f"{hae:.1f}",
            "ce": "9999999",
            "le": "9999999",
        },
    )
    return ev, ET.SubElement(ev, "detail")


#: Characters XML 1.0 refuses even as a character reference (section 2.2).
#: ElementTree writes them as they are, so CoT carrying one does not parse.
XML_ILLEGAL = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def cot_bytes(ev: ET.Element) -> bytes:
    """Serialise CoT the gateway built, without characters XML refuses.

    A radio's name or a LoRa message can carry control characters; dropping
    them keeps the rest of the message rather than losing it at the server.
    """
    for el in ev.iter():
        if el.text:
            el.text = XML_ILLEGAL.sub("", el.text)
        for key, value in list(el.attrib.items()):
            el.attrib[key] = XML_ILLEGAL.sub("", value)
    return ET.tostring(ev)


def parse_cot(xml: bytes) -> ET.Element:
    """Parse one CoT event, refusing one nested deeper than COT_DEPTH_MAX.

    Raises ET.ParseError for both, so every caller's refusal covers both.
    Expat resolves no external entities, so this is not an XXE path.
    """
    ev = ET.fromstring(xml)  # noqa: S314
    level, depth = [ev], 1  # the elements at one depth, without recursion
    while level:
        if depth > COT_DEPTH_MAX:
            raise ET.ParseError(f"CoT nested deeper than {COT_DEPTH_MAX}")
        level = [child for el in level for child in el]
        depth += 1
    return ev


def build_node_position(
    name: str,
    uid: str,
    point: tuple[float, float, float],
    source: str,
    at: float | None = None,
) -> bytes:
    """Build a marker for a Meshtastic radio's own GPS position.

    It is deliberately not a contact: no endpoint and no takv, so no TAK client
    offers to message it, and its remarks say it is a radio fix rather than a
    phone, which is how a participant tells the two apart (tasking section 5).
    at is when the radio took the fix (fix_time()); the marker goes stale
    NODE_STALE_S after it, so a late or rebroadcast fix does not look current.
    """
    fixed = source == "fixed"
    ev, det = _event(
        NODE_COT_TYPE, uid, point, NODE_STALE_S, "h-e" if fixed else "m-g", at
    )
    ET.SubElement(det, "contact", {"callsign": name})
    src = "USER" if fixed else "GPS"
    ET.SubElement(det, "precisionlocation", {"geopointsrc": src, "altsrc": src})
    what = "fixed position typed into the radio" if fixed else "radio GPS position"
    heard = time.strftime("%H:%M", time.localtime(at))
    ET.SubElement(
        det, "remarks"
    ).text = f"Meshtastic radio, {what}, via LoRa. Position last heard {heard}"
    return cot_bytes(ev)


def build_geochat(
    sender: str,
    sender_uid: str,
    room: str,
    chat_id: str,
    text: str,
    message_id: str = "",
) -> bytes:
    """Build a GeoChat event in the shape ATAK puts on the wire.

    For a room, ``room`` and ``chat_id`` are both the room name. For a direct
    message, ``room`` is the recipient's callsign and ``chat_id`` its uid.
    """
    mid = message_id or str(uuid.uuid4())
    ev, det = _event(
        "b-t-f",
        f"GeoChat.{sender_uid}.{chat_id}.{mid}",
        (0.0, 0.0, 9999999.0),
        86400,
        "h-g-i-g-o",
    )
    chat = ET.SubElement(
        det,
        "__chat",
        {
            "parent": "RootContactGroup",
            "groupOwner": "false",
            "messageId": mid,
            "chatroom": room,
            "id": chat_id,
            "senderCallsign": sender,
        },
    )
    ET.SubElement(chat, "chatgrp", {"uid0": sender_uid, "uid1": chat_id, "id": chat_id})
    ET.SubElement(
        det, "link", {"uid": sender_uid, "type": "a-f-G-U-C", "relation": "p-p"}
    )
    rem = ET.SubElement(
        det,
        "remarks",
        {"source": f"BAO.F.ATAK.{sender_uid}", "to": chat_id, "time": cot_time()},
    )
    rem.text = text
    if room != chat_id:  # a direct message: let the server route it
        ET.SubElement(ET.SubElement(det, "marti"), "dest", {"callsign": room})
    return cot_bytes(ev)


def build_pli(
    callsign: str,
    uid: str,
    point: tuple[float, float, float],
    remarks: str = "",
    endpoint: str = SERVER_ENDPOINT,
    at: float | None = None,
) -> bytes:
    """Build a position (SA) event.

    `at` is when a repeated position was heard (epoch seconds). It keeps that
    time, and goes stale when its session closes; without it, it is new now.

    `endpoint` is where a phone sends this contact's direct messages: via the
    server by default; in multicast mode the gateway's own direct port.
    """
    stale = PLI_STALE_S if at is None else PROXY_IDLE_S
    ev, det = _event("a-f-G-U-C", uid, point, stale, "m-g", at)
    # endpoint and takv are what make a TAK server register the sender as a
    # connected, routable contact (direct messages are routed to it by callsign);
    # without them OpenTAKServer and TAK Server 5.8 both relay its SA but list
    # no client endpoint for it.
    ET.SubElement(det, "contact", {"callsign": callsign, "endpoint": endpoint})
    ET.SubElement(
        det,
        "takv",
        {
            "device": GW_DEVICE,
            "platform": GW_PLATFORM,
            "os": "linux",
            "version": "0",
        },
    )
    ET.SubElement(det, "__group", {"name": "Cyan", "role": "Team Member"})
    if remarks:
        ET.SubElement(det, "remarks").text = remarks
    return cot_bytes(ev)


def heartbeat_key(nodes_key: bytes) -> bytes:
    """Derive the heartbeat's own key from the nodes' shared secret (NODES_KEY).

    ftx_radio.py derives the nodes' channel key from the same secret with
    another label, so neither key gives the other.
    """
    return hmac.new(nodes_key, b"ftx-heartbeat", hashlib.sha256).digest()


def _heartbeat_tag(key: bytes, body: bytes) -> bytes:
    digest = hmac.new(key, HEARTBEAT_MAGIC + body, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:HEARTBEAT_TAG_BYTES]).rstrip(b"=")


def blocked_digest(path: str | None) -> str | None:
    """Return the short digest of the host's blocked-users.map, or None.

    A missing map is the empty list, so it has a digest too.
    """
    if not path:
        return None
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        data = b""
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()[:BLOCKED_DIGEST_HEX]


def heartbeat_payload(
    epoch: int,
    state: str,
    key: bytes,
    sender: str,
    seq: int,
    blocked: str | None = None,
) -> bytes:
    """Return the host heartbeat: takeover number, state, sender, counter, tag."""
    fields: dict[str, Any] = {"e": int(epoch), "s": state, "f": sender, "n": int(seq)}
    if blocked is not None:
        fields["b"] = blocked
    body = json.dumps(fields, separators=(",", ":")).encode()
    return HEARTBEAT_MAGIC + body + b" " + _heartbeat_tag(key, body)


def read_heartbeat(
    packet: dict[str, Any], channel: int, key: bytes, seen: dict[str, int]
) -> dict[str, Any] | None:
    """Return a host heartbeat heard on the nodes' channel, or None.

    It counts only on that channel, with a tag made with the nodes' key, from
    the radio it names, and with a counter above the last one accepted from
    that radio, which ``seen`` holds and this updates. Anything else,
    malformed or oversized included, is dropped. The floor kept is no more
    than HEARTBEAT_AHEAD_S ahead of this node's clock, so a counter further
    ahead than that is not refused again as a replay until the clock nears it:
    the price of a forged counter not shutting the real host out.
    """
    d = packet.get("decoded") or {}
    if packet.get("channel", 0) != channel or d.get("portnum") not in (
        "PRIVATE_APP",
        HEARTBEAT_PORT,
    ):
        return None
    raw = d.get("payload") or b""
    if len(raw) > HEARTBEAT_MAX or not raw.startswith(HEARTBEAT_MAGIC):
        return None
    body, _, tag = raw[len(HEARTBEAT_MAGIC) :].rpartition(b" ")
    if not body or not hmac.compare_digest(tag, _heartbeat_tag(key, body)):
        return None
    try:
        fields = json.loads(body)
        epoch, state, sender, seq = fields["e"], fields["s"], fields["f"], fields["n"]
    except (ValueError, KeyError, TypeError):
        return None
    if (
        type(epoch) is not int
        or type(seq) is not int
        or state not in ("up", "handover")
        or not 0 <= epoch < 1 << 31
        or not 0 < seq < 1 << 53
        or sender != packet.get("fromId")
        or seq <= seen.get(sender, 0)
    ):
        return None
    blocked = fields.get("b")
    if blocked is not None and not (
        isinstance(blocked, str)
        and len(blocked) == BLOCKED_DIGEST_HEX
        and all(c in "0123456789abcdef" for c in blocked)
    ):
        return None
    seen[sender] = max(seen.get(sender, 0), min(seq, ahead_floor(time.time())))
    out = {"from": sender, "epoch": epoch, "state": state}
    if blocked is not None:
        out["blocked"] = blocked
    return out


def ahead_floor(wall: float) -> int:
    """Return the highest counter floor a heartbeat may leave at time ``wall``."""
    return int(wall + HEARTBEAT_AHEAD_S)


def parse_endpoint(endpoint: str, loopback: bool = False) -> tuple[str, int] | None:
    """Return (IPv4 address, port) for a phone's "host:port:tcp" SA endpoint.

    Anything else (a server contact's "*:-1:stcp", UDP, a name) is None: the
    gateway sends direct messages only to an address it can open by itself.
    So is its own host (loopback, or 0.0.0.0, which Linux opens as loopback):
    a phone is never there, and any device on the access network can send an
    SA, so it would have the gateway write into a local-only service (bug
    hunt). ``loopback`` allows it, for a lab twin whose access network is
    loopback.
    """
    parts = endpoint.split(":")
    if len(parts) != 3 or parts[2].lower() != "tcp":
        return None
    try:
        addr = ipaddress.IPv4Address(parts[0])
        port = int(parts[1])
    except ValueError:
        return None
    if (
        addr.is_unspecified
        or (addr.is_loopback and not loopback)
        or addr.is_multicast
        or not 0 < port < 65536
    ):
        return None
    return str(addr), port


# ---------------------------------------------------------------- translation


@dataclass(frozen=True)
class LoraIn:
    """One accepted LoRa message, already decoded from its protobuf."""

    kind: str  # "chat" | "pli" | "text"
    node: str  # sender node id, e.g. "!22509c08"
    callsign: str
    to: str = ""  # GeoChat.to; "" for plain text
    text: str = ""
    point: tuple[float, float, float] | None = None
    uid: str = ""  # Contact.device_callsign: the sender's own uid, if carried
    # A GeoChat's messageId, when the sender carried it after its uid
    # (SMUGGLE_SEPARATOR); "" mints a new one.
    message_id: str = ""
    # Where a position came from: "tak" (a TAK client, usually the phone's GPS),
    # "node" (a plain radio's own POSITION_APP report, from its GPS) or "fixed"
    # (a radio reporting a position its owner typed in). Only "tak" positions
    # belong to a person's TAK identity. There is deliberately no TAK_TRACKER
    # guess: on firmware 2.7.26 that role's TAKPacket fails to encode
    # (PB_VALIDATE_UTF8), see the FTX verification record.
    source: str = "tak"
    cot: bytes = b""  # kind "cot": a CoT event from port 257 (atak_forwarder)
    fix_at: float | None = None  # when a radio took its own fix (fix_time())
    direct: bool = False  # plain text sent to this node's radio, not the channel


@dataclass(frozen=True)
class ForwarderIn:
    """One port 257 packet, before reassembly (the gateway holds the state)."""

    node: str
    callsign: str
    payload: bytes


@dataclass(frozen=True)
class TakOut:
    """CoT to send to the TAK server.

    `via` names the remote EUD (its MESH uid) whose own server session should
    carry it; "" means the gateway's own session.
    """

    xml: bytes
    via: str = ""
    callsign: str = ""
    point: tuple[float, float, float] | None = None
    to_uid: str = ""  # a direct message's recipient, for delivery to one phone


@dataclass(frozen=True)
class LoraOut:
    """Something to put on the air."""

    kind: str  # "chat" | "pli" | "text" | "cot"
    dest: str  # "^all" or a node id
    callsign: str
    to: str = ""
    text: str = ""
    point: tuple[float, float, float] | None = None
    uid: str = ""  # the IP-side sender's uid, carried in Contact.device_callsign
    cot: bytes = b""  # kind "cot": the CoT event for port 257
    apps: tuple[str, ...] = atak_forwarder.BOTH_APPS  # kind "cot": whose form
    urgent: bool = False  # kind "cot": an emergency, ahead of everything waiting
    medevac: bool = False  # next after an emergency, whatever its kind
    answer: bool = False  # the answer to an emergency: behind it, ahead of chat

    @property
    def rank(self) -> int:
        """Return the place in the queue for port 257: the lowest goes first."""
        return 0 if self.urgent else 1 if self.medevac else 2


@dataclass(frozen=True)
class Refused:
    """A message the gateway declined to forward, and why."""

    reason: str


Action = TakOut | LoraOut | Refused


def cot_packets(out: LoraOut) -> int:
    """Return how many port 257 packets carry this event."""
    return atak_forwarder.packet_count(len(zlib.compress(out.cot)), out.apps)


@dataclass(frozen=True)
class PinSeen:
    """What was last seen of one pin, from either side."""

    content: str  # content_key() of the newest version
    at: float
    from_lora: bool
    versions: tuple[str, ...]  # version_key() of the last PIN_VERSIONS


@dataclass
class Translator:
    """The gateway's decisions, as a pure state machine (no radio, no socket).

    The roster is keyed by recipient key (a uid by ATAK convention). Mapping a
    human callsign to that key is a separate client binding
    (`mule/recipients.py`); here it is learned from the SA the server relays,
    which is bench contact-seeding, not the Mission Trust Service roster
    FML-ADR-087 calls for.
    """

    own_uid: str
    rooms: frozenset[str]
    lora_format: str = "tak"
    pli_interval_s: float = 60.0
    # Seconds of air each person's position gets; 0 keeps pli_interval_s for all.
    pli_spacing_s: float = 0.0
    # Multicast mode: the endpoint remote contacts carry, so a phone sends their
    # direct messages to this gateway ("" means via the server).
    own_endpoint: str = ""
    # A lab twin whose "access network" is loopback: its phones are there too.
    loopback_phones: bool = False
    # The name on a notice to a sender whose message did not go out.
    own_callsign: str = "FML gateway"
    #: The node's own name, in its answer to an emergency ("mule-1").
    own_name: str = "This MULE"
    #: uid -> the state of its emergency last answered (True: its end).
    answered: dict[str, bool] = field(default_factory=dict)
    roster: dict[str, str] = field(default_factory=dict)  # uid -> uid (IP side)
    # uid -> (address, port) a phone named in its SA for its direct messages
    endpoints: dict[str, tuple[str, int]] = field(default_factory=dict)
    callsign_key: dict[str, str] = field(default_factory=dict)  # callsign -> uid
    # uid -> the callsign it uses now. A renamed phone keeps its old name in
    # callsign_key, so a message to either name finds it; it goes out under this.
    current_callsign: dict[str, str] = field(default_factory=dict)
    # MESH uid -> (node, callsign): one entry per EUD behind a remote MULE
    mesh_eud: dict[str, tuple[str, str]] = field(default_factory=dict)
    last_pli: dict[str, float] = field(default_factory=dict)
    # "<sender uid>|<messageId>" -> t: a messageId is the sender's to choose, so
    # one sender's id never silences another's chat.
    seen_chat: dict[str, float] = field(default_factory=dict)
    # node -> (callsign, uid, last seen, ambiguous), from TAKPackets heard on LoRa
    node_seen: dict[str, tuple[str, str, float, bool]] = field(default_factory=dict)
    sent_uid: dict[str, float] = field(default_factory=dict)  # uid put on LoRa -> t
    # Radios the administrator refused (FTX backlog B-18), by node id. Node ids
    # can be forged, so this stops a lost or blocked radio, not an attacker;
    # a new channel key is the full cut-off.
    refused_nodes: frozenset[str] = frozenset()
    # uid -> (when its phone was last heard on this side, its event's own time)
    heard_here: dict[str, tuple[float, str]] = field(default_factory=dict)
    # Pins (B-20): the last versions of each; those waiting for airtime, first
    # come first, with when they began to wait; when each pin was sent and its
    # packets, for PIN_PACKET_BUDGET; and whose form they are sent in.
    pin_seen: dict[str, PinSeen] = field(default_factory=dict)
    pin_waiting: dict[str, tuple[float, LoraOut]] = field(default_factory=dict)
    # A mule's marker uid -> when it last went out on LoRa.
    #: When each mule's pin last went over LoRa, and the place it gave.
    mule_pin_sent: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    #: When someone on radio only was last heard anew.
    mule_pins_wanted: float = -math.inf
    #: Mules last sent in their short form, and when (_short_mule).
    mule_short: dict[str, float] = field(default_factory=dict)
    load: lora_load.Load = field(default_factory=lora_load.Load)
    #: The packets each radio was heard sending lately, to name who fills the channel.
    senders: lora_load.Senders = field(default_factory=lora_load.Senders)
    pin_apps: tuple[str, ...] = atak_forwarder.BOTH_APPS
    pin_times: list[tuple[float, int]] = field(default_factory=list)
    # Emergencies, which take none of the pins' airtime and wait for none of it.
    alerts: tak_alerts.Alerts[LoraOut] = field(
        default_factory=lambda: tak_alerts.Alerts(cot_packets)
    )
    medevacs: medevac.Medevacs[LoraOut] = field(default_factory=medevac.Medevacs)
    # One marker for the people on one node's Wi-Fi (B-48). Off unless chosen.
    teams: team_marker.Teams = field(default_factory=team_marker.Teams)
    # uid, or a radio's node uid -> when this person was last heard on LoRa.
    heard_on_lora: dict[str, float] = field(default_factory=dict)
    # When each position went on the air, for PLI_BUDGET.
    pli_times: list[float] = field(default_factory=list)
    # Phones refused a place, first refused first: uid -> when it last sent.
    pli_waiting: dict[str, float] = field(default_factory=dict)
    # People off the Wi-Fi: replies to a mule's radio (B-53), missed pins (B-54),
    # and the uids of radios with no TAK app, which can only show plain text.
    replies: remote_users.Replies = field(default_factory=remote_users.Replies)
    catch_up: remote_users.CatchUp = field(default_factory=remote_users.CatchUp)
    text_only: dict[str, float] = field(default_factory=dict)

    def mesh_uid(self, node: str, callsign: str) -> str:
        """Return the uid this gateway mints for one EUD behind a remote MULE.

        Up to eight EUDs sit behind each MULE and share its radio, so the node id
        alone would merge them; the callsign the sender carried (FML-ADR-070's
        `Contact.callsign`) keeps each one distinct and addressable.
        """
        slug = re.sub(r"[^A-Za-z0-9_.-]", "_", callsign)
        if slug != callsign or len(slug) > 32:
            # Sanitising or truncating can make two callsigns collide; a short
            # digest of the original keeps them distinct.
            digest = hashlib.sha256(callsign.encode()).hexdigest()[:8]
            slug = f"{slug[:24]}~{digest}"
        return f"{MESH_PREFIX}{node.lstrip('!')}-{slug}"

    @property
    def text_room(self) -> str:
        """The room plain Meshtastic text lands in (the stock app has no rooms)."""
        return ALL_CHAT if ALL_CHAT in self.rooms else min(self.rooms)

    def is_echo(self, sender_uid: str) -> bool:
        """Whether a server event came from this gateway, for itself or a node."""
        return (
            sender_uid == self.own_uid
            or sender_uid.startswith(MESH_PREFIX)
            or sender_uid.startswith(NODE_PREFIX)
            or sender_uid.startswith(team_marker.UID_PREFIX)
            or sender_uid in self.mesh_eud
        )

    def is_here(self, uid: str, now: float) -> bool:
        """Whether a phone with this uid was just heard on this side."""
        heard = self.heard_here.get(uid)
        return heard is not None and now - heard[0] < LOCAL_SILENT_S

    def remote_uid(self, m: LoraIn, now: float) -> str:
        """Return the uid a remote EUD appears under on this side.

        Its own uid when it carried a well-formed one that no phone on this side
        is using now; otherwise a minted one. Reusing a present phone's uid would
        let anyone with the channel key impersonate that person. A phone that
        left Wi-Fi keeps its uid on LoRa, or its owner became a second dot (BB-84).
        """
        uid = m.uid
        if (
            uid
            and UID_PATTERN.fullmatch(uid)
            and uid != self.own_uid
            and not self.is_here(uid, now)
        ):
            return uid
        return self.mesh_uid(m.node, m.callsign)

    def _learn(self, m: LoraIn, now: float) -> None:
        """Record which identity a node's TAKPackets carry.

        A node that carries more than one identity (a MULE radio relaying for
        several EUDs, or a forged packet) is marked ambiguous and stays so until
        evicted, so its bare text is never attributed to one of them.
        """
        prior = self.node_seen.pop(m.node, None)
        ambiguous = prior is not None and (
            prior[3] or (prior[0], prior[1]) != (m.callsign, m.uid)
        )
        self.node_seen[m.node] = (m.callsign, m.uid, now, ambiguous)
        while len(self.node_seen) > ATTRIBUTION_MAX_NODES:
            self.node_seen.pop(next(iter(self.node_seen)))  # least recently heard

    def _attribute(self, m: LoraIn, now: float) -> LoraIn:
        """Give bare Meshtastic text its sender's TAK identity, when unambiguous.

        OpenTAKServer sends a room chat as plain text from the sender's own
        per-EUD node number, just after a TAKPacket PLI from that node. Only a
        node seen with exactly one identity, within ATTRIBUTION_WINDOW_S, is
        attributed; anything else keeps the radio's own name.
        """
        seen = self.node_seen.get(m.node)
        if seen is None or seen[3] or now - seen[2] > ATTRIBUTION_WINDOW_S:
            return m
        callsign, uid, _, _ = seen
        return replace(m, callsign=callsign or m.callsign, uid=uid)

    def _count_radio(self, m: LoraIn, now: float) -> None:
        """Note one person heard on LoRa, once however many forms they send in."""
        if m.uid.startswith(PLACE_PREFIX):
            return  # a mule, not a person
        radio = node_uid(m.node)
        seen = self.node_seen.get(m.node)
        if m.uid:
            self.heard_on_lora.pop(radio, None)
        elif seen is not None and not seen[3] and seen[1]:
            radio = seen[1]  # this radio has sent as one person: count them
        who = m.uid or radio
        last = self.heard_on_lora.get(who, -math.inf)
        if now - last > RADIO_COUNTS_S and not self.is_here(who, now):
            self.mule_pins_wanted = now
        remember(self.heard_on_lora, who, now)

    def radio_only(self, now: float) -> int:
        """Return how many people were heard on LoRa lately and have no Wi-Fi."""
        return sum(
            now - t <= RADIO_COUNTS_S and not self.is_here(uid, now)
            for uid, t in self.heard_on_lora.items()
        )

    def busy(self, now: float) -> int:
        """Return how far to cut back: lora_load.CALM, BUSY or FULL."""
        return self.load.level(now, self.radio_only(now) + len(self.mule_pin_sent))

    def pli_every(self, now: float) -> float:
        """Return how long one person's position waits for its next turn.

        It grows with the people, and doubles when the channel is BUSY and again
        when it is FULL, whoever fills it.
        """
        if not self.pli_spacing_s:
            return self.pli_interval_s
        phones = self.teams.markers(
            [u for u, (t, _) in self.heard_here.items() if now - t <= PHONE_COUNTS_S],
            now,
        )
        radios = self.radio_only(now)
        shared = self.pli_spacing_s * (phones + LORA_ONLY_WEIGHT * radios)
        used = self.load.level(now)  # the people are in shared already
        return min(PLI_SLOWEST_S, max(self.pli_interval_s, shared) * 2**used)

    def _sent_recently(self, uid: str, now: float) -> bool:
        self.sent_uid = {
            k: t for k, t in self.sent_uid.items() if now - t < SEEN_MESSAGE_TTL_S
        }
        return uid in self.sent_uid

    # LoRa -> TAK -------------------------------------------------------------

    def from_lora(
        self, m: LoraIn, now: float | None = None, wall: float | None = None
    ) -> list[Action]:
        """Decide what one accepted LoRa message becomes on the TAK side.

        ``now`` measures intervals and is monotonic, so setting the clock back
        stops nothing (bench bug BB-14). ``wall`` is the time of day, for the
        age of a radio's fix only.
        """
        if wall is None:
            wall = time.time() if now is None else now
        now = time.monotonic() if now is None else now
        if m.node in self.refused_nodes:
            return [Refused("radio refused by the administrator")]
        self._note_leaving(m, now)
        self._count_radio(m, now)
        if m.uid.startswith(PLACE_PREFIX) and not self.own_endpoint:
            # Only the TAK host places the mules on its own server's map.
            return [Refused("a mule's place from LoRa")]
        if m.kind == "cot":
            return self._lora_pin(m, now)
        if m.kind == "pli" and m.source != "tak":
            # A radio's own fix: a marker on the gateway's own session, never a
            # proxied TAK identity, and never learned as one (it would mark a
            # phone user's TAK-role radio ambiguous for text attribution).
            if m.point is None:
                return [Refused("radio position without a fix")]
            uid = node_uid(m.node)
            if m.fix_at is not None and wall - m.fix_at >= NODE_STALE_S:
                # Already stale when it arrived: a late or rebroadcast fix.
                return [Refused("radio fix older than the stale time")]
            xml = build_node_position(m.callsign, uid, m.point, m.source, m.fix_at)
            return [TakOut(xml, "", m.callsign, m.point)]
        if m.kind == "text":
            m = self._attribute(m, now)
        else:
            self._learn(m, now)
        if m.uid and self.is_here(m.uid, now) and self._sent_recently(m.uid, now):
            # Our own traffic coming back: another LoRa node (an OpenTAKServer
            # Meshtastic path, say) re-sent what this gateway transmitted, or
            # the person's own radio repeats what their phone sends here.
            return [Refused("echo of a uid this gateway put on LoRa")]
        uid = self.remote_uid(m, now)
        remember(self.mesh_eud, uid, (m.node, m.callsign))
        if m.kind == "text" and not m.uid:
            remember(self.text_only, uid, now)
        else:
            self.text_only.pop(uid, None)
        if m.direct:
            return self._direct_text(m, uid, now)
        if m.kind == "pli":
            if m.point is None:
                return [Refused("LoRa PLI without a position")]
            xml = build_pli(
                m.callsign,
                uid,
                m.point,
                "via LoRa gateway",
                self.own_endpoint or SERVER_ENDPOINT,
            )
            return [TakOut(xml, uid, m.callsign, m.point)]
        if m.kind == "text" or m.to in self.rooms:  # text: stock app, room only
            room = self.text_room if m.kind == "text" else m.to
            xml = build_geochat(m.callsign, uid, room, room, m.text, m.message_id)
            return [TakOut(xml, uid, m.callsign)]
        if m.to == ALL_CHAT or m.to == "":
            return [Refused(f"room {m.to or '(none)'!r} is not relayed here")]
        key = self.callsign_key.get(m.to, m.to)  # callsign -> key binding
        decision = decide_delivery(key, self.roster, default_recipient=None)
        if decision.delivery != "DELIVER" or decision.target is None:
            return [Refused(decision.reason or "unresolved")]
        to_callsign = self.current_callsign.get(decision.target, decision.target)
        xml = build_geochat(
            m.callsign, uid, to_callsign, decision.target, m.text, m.message_id
        )
        return [TakOut(xml, uid, m.callsign, to_uid=decision.target)]

    def _note_leaving(self, m: LoraIn, now: float) -> None:
        """Queue the pins missed by someone who has just gone off the Wi-Fi."""
        if not m.uid or m.kind == "cot" or self.is_here(m.uid, now):
            return
        last = self.heard_on_lora.get(m.uid)
        if last is not None and now - last < remote_users.AWAY_S:
            return
        wifi = self.heard_here.get(m.uid)
        self.catch_up.left(wifi[0] if wifi else None, now)

    def _direct_text(self, m: LoraIn, uid: str, now: float) -> list[Action]:
        """Pass a radio's direct message to the TAK user who wrote to it (B-53).

        It used to be posted in the room, for everyone to read.
        """
        reply = self.replies.route(m.node, m.text, now)
        if not reply.uid:
            return [self.notice(m.node, reply.notice, now)]
        decision = decide_delivery(reply.uid, self.roster, default_recipient=None)
        if decision.delivery != "DELIVER" or decision.target is None:
            return [self.notice(m.node, remote_users.GONE, now)]
        name = self.current_callsign.get(decision.target, decision.target)
        xml = build_geochat(m.callsign, uid, name, decision.target, reply.text)
        return [TakOut(xml, uid, m.callsign, to_uid=decision.target)]

    def notice(self, node: str, text: str, now: float) -> LoraOut | Refused:
        """Tell a radio's owner their direct message went nowhere."""
        if not self.replies.may_notify(node, now):
            return Refused("direct message not delivered; its sender was just told")
        return LoraOut("text", node, "", text=text)

    # TAK -> LoRa -------------------------------------------------------------

    def from_tak(self, xml: bytes, now: float) -> list[Action]:
        """Decide what one server CoT event becomes on the LoRa side."""
        try:
            ev = parse_cot(xml)
        except ET.ParseError:
            return [Refused("unparseable CoT")]
        typ, uid = ev.get("type", ""), ev.get("uid", "")
        det = ev.find("detail")
        if det is None or uid.startswith(PLACE_PREFIX):
            # The nodes' own markers come back on a LoRa user's session here,
            # changed every 30 s: they would use up the airtime and the pins.
            return []
        if uid.startswith(NODE_PREFIX):
            return []  # a radio's own position: it came from LoRa
        if det.find(AUTO_TAG) is not None:
            return []  # so would every edit of a team point (BB-82)
        if typ == "t-x-d-d":
            for link in det.findall("link"):
                self.catch_up.forget(link.get("uid", ""))
            return []
        if typ == "b-t-f":
            return self._chat(ev, det)
        if typ.startswith("a-f-") and is_person(det):
            return self._pli(ev, det, uid, now)
        if tak_alerts.is_alert(typ):
            return self._alert(ev, uid, now)
        if medevac.is_medevac(typ):
            return self._medevac(ev, uid, now)
        if is_pin(typ, det):
            return self._pin(ev, uid, now)
        return []

    # Medevac requests, both ways (medevac.py) ---------------------------------

    def _medevac(self, ev: ET.Element, uid: str, now: float) -> list[Action]:
        if not UID_PATTERN.fullmatch(uid):
            return [Refused("a medevac request without a usable uid")]
        if self._pin_repeat(ev, uid, now, from_lora=False):
            return []
        link, contact = ev.find("detail/link"), ev.find("detail/contact")
        sender_uid = link.get("uid", "") if link is not None else ""
        name = contact.get("callsign", "") if contact is not None else ""
        sender = (link.get("parent_callsign") if link is not None else "") or name
        if not UID_PATTERN.fullmatch(sender_uid):
            sender_uid = ""

        def small_enough(pin: ET.Element) -> bool:
            return len(zlib.compress(ET.tostring(pin))) <= PIN_MAX_ZLIB

        def chat(text: str) -> list[Action]:
            return self._lora_chat("^all", sender, self.text_room, text, sender_uid)

        pin, lost = medevac.slim(ev, small_enough)
        if self.lora_format == "text" or not small_enough(pin):
            pin, lost = None, ["the pin"]
        text, cut = medevac.message(
            ev, lambda t: isinstance(chat(t)[0], LoraOut), on_pin=not lost
        )
        outs = [replace(a, medevac=True) for a in chat(text) if isinstance(a, LoraOut)]
        if pin is not None:
            body = ET.tostring(pin)
            outs.append(
                LoraOut(
                    "cot",
                    "^all",
                    name or uid,
                    uid=uid,
                    cot=body,
                    apps=self.pin_apps,
                    medevac=True,
                )
            )
        packets = sum(cot_packets(o) if o.kind == "cot" else 1 for o in outs)
        self.medevacs.add(uid, tuple(outs), packets)
        told: list[Action] = []
        if lost and sender_uid:
            text = medevac.TOO_LONG.format(", ".join(dict.fromkeys(lost + cut)))
            xml = build_geochat(
                self.own_callsign, self.own_uid, sender, sender_uid, text
            )
            told = [TakOut(xml, to_uid=sender_uid)]
        return [*self.medevacs.ready(now), *told]

    # Emergencies, both ways (tak_alerts.py) -----------------------------------

    def _alert(self, ev: ET.Element, uid: str, now: float) -> list[Action]:
        if self.lora_format == "text" or not UID_PATTERN.fullmatch(uid):
            return [Refused("an emergency that this LoRa format cannot carry")]
        small = tak_alerts.slim(ev)
        when = tak_alerts.event_time(ev)
        if when is None:  # the far side tells old from new by it
            small.set("time", cot_time())
            when = tak_alerts.event_time(small) or 0.0
        contact = small.find("detail/contact")
        callsign = contact.get("callsign", uid) if contact is not None else uid
        body = ET.tostring(small)
        if len(zlib.compress(body)) > PIN_MAX_ZLIB:
            return [Refused(f"emergency {uid} is too large for LoRa")]
        out = LoraOut(
            "cot", "^all", callsign, uid=uid, cot=body, apps=self.pin_apps, urgent=True
        )
        self.alerts.from_tak(uid, tak_alerts.is_cancel(ev), when, out, now)
        return list(self.alerts.ready(now))

    def _lora_alert(
        self, ev: ET.Element, uid: str, m: LoraIn, now: float
    ) -> list[Action]:
        when = tak_alerts.event_time(ev)
        if when is None:
            return [Refused("an emergency from LoRa without a time")]
        cancel = tak_alerts.is_cancel(ev)
        if not self.alerts.from_lora(uid, cancel, when, now):
            return [Refused("repeat of an emergency already relayed")]
        return [TakOut(ET.tostring(ev), "", m.callsign), *self._answer(ev, uid, m)]

    def _answer(self, ev: ET.Element, uid: str, m: LoraIn) -> list[Action]:
        """Tell the person on LoRa that this node heard their emergency, or its end.

        A direct chat to the radio it came from, with the person's callsign in
        ``GeoChat.to`` as every chat to LoRa has (FML-ADR-070). A phone with its own
        radio shows it; a node that relayed it for a phone on its Wi-Fi passes it
        on to that phone, as it does any chat to someone there. Once for each
        state: the same emergency heard again is not answered again.
        """
        cancel = tak_alerts.is_cancel(ev)
        if self.answered.get(uid) == cancel:
            return []
        remember(self.answered, uid, cancel)
        name = tak_alerts.person(ev) or m.callsign
        said = EMERGENCY_END_HEARD if cancel else EMERGENCY_HEARD
        text = said.format(node=self.own_name)
        outs = self._lora_chat(m.node, self.own_name, name, text, self.own_uid)
        return [replace(o, answer=True) if isinstance(o, LoraOut) else o for o in outs]

    # Pins, both ways (FTX backlog B-20) --------------------------------------

    def _lora_pin(self, m: LoraIn, now: float) -> list[Action]:
        try:
            ev = parse_cot(m.cot)
        except ET.ParseError:
            return [Refused("port 257 CoT does not parse")]
        typ, uid = ev.get("type", ""), ev.get("uid", "")
        det = ev.find("detail")
        if ev.tag != "event" or not UID_PATTERN.fullmatch(uid):
            return [Refused("port 257 CoT without a usable uid")]
        urgent = tak_alerts.is_alert(typ)  # never a person, even with an address
        help_asked = medevac.is_medevac(typ)
        known = urgent or help_asked or is_pin(typ, det)
        if not (known or self._app_marker(typ, uid, det)):
            return [Refused(f"port 257 CoT type {typ!r} is not relayed")]
        if ev.find("point") is None:
            return [Refused("port 257 CoT without a point")]
        contact = ev.find("detail/contact")
        if contact is not None:
            contact.attrib.pop("endpoint", None)  # or TAK lists it as a person
        if urgent:
            return self._lora_alert(ev, uid, m, now)
        if self._pin_repeat(ev, uid, now, from_lora=True):
            return [Refused("repeat of a pin already relayed")]
        self.pin_waiting.pop(uid, None)  # an older version waiting to go out
        body = ET.tostring(ev)
        strip_pin(ev)
        kept = ET.tostring(ev)
        if not help_asked and len(zlib.compress(kept)) <= PIN_MAX_ZLIB:
            pin = LoraOut("cot", "^all", uid, uid=uid, cot=kept, apps=self.pin_apps)
            self.catch_up.note(uid, pin, now)
        return [TakOut(body, "", m.callsign)]

    def _app_marker(self, typ: str, uid: str, det: ET.Element | None) -> bool:
        """Whether an event a phone app passed on is a marker, not a person.

        The app's own address is on both, so it says nothing. A person has a takv,
        or a uid this gateway knows as someone's.
        """
        contact = det.find("contact") if det is not None else None
        if contact is None or contact.get("endpoint") != APP_ENDPOINT:
            return False
        people = (self.roster, self.mesh_eud, self.heard_here, self.heard_on_lora)
        known = any(uid in table for table in people)
        return is_pin_type(typ) and det.find("takv") is None and not known

    def _pin_repeat(
        self, ev: ET.Element, uid: str, now: float, *, from_lora: bool
    ) -> bool:
        """Whether this version of a pin has been through here; note it if not.

        Dropping by uid alone held back a real edit for 30 minutes, in both
        directions (BB-85). A repeat is a version seen before, or the newest one
        with a new time, except a LoRa user's own pin, which they sent again.
        """
        content, version = content_key(ev), version_key(ev)
        seen = self.pin_seen.get(uid)
        if seen is not None and now - seen.at >= PIN_REPEAT_S:
            seen = None
        if seen is not None:
            resent = from_lora and seen.from_lora
            if version in seen.versions or (content == seen.content and not resent):
                return True
        versions = (*(seen.versions if seen else ()), version)[-PIN_VERSIONS:]
        remember(self.pin_seen, uid, PinSeen(content, now, from_lora, versions))
        return False

    def _pin_room(self, packets: int, now: float, reserve: int = 0) -> bool:
        """Take airtime for a pin, if PIN_PACKET_BUDGET has it and air is left."""
        if self.busy(now) == lora_load.FULL:
            return False
        self.pin_times = [(t, n) for t, n in self.pin_times if now - t < PIN_WINDOW_S]
        used = sum(n for _t, n in self.pin_times)
        if used + packets > PIN_PACKET_BUDGET - reserve:
            return False
        self.pin_times.append((now, packets))
        return True

    def _mule_pin_due(self, uid: str, lat: float, lon: float, now: float) -> bool:
        """Whether a mule's pin goes over LoRa now: hourly, or sooner for cause."""
        if uid not in self.mule_pin_sent:
            return True
        sent, old_lat, old_lon = self.mule_pin_sent[uid]
        moved = metres_between(lat, lon, old_lat, old_lon) >= MULE_MOVED_M
        if uid in self.mule_short:  # it has stopped, or the channel is calm again
            return now - self.mule_short[uid] >= MULE_PIN_SOON_S
        soon = moved or self.mule_pins_wanted > sent
        return now - sent >= (MULE_PIN_SOON_S if soon else MULE_PIN_S)

    def _short_mule(
        self, ev: ET.Element, point: tuple[float, float, float], now: float
    ) -> LoraOut | None:
        """Return a mule that moves in its short form, while the channel is busy.

        About 1 s on the air where its marker takes 4: one packet that both kinds
        of app read. They draw it as a person and drop it after 10 minutes
        (CoTMessage.swift, MeshtasticReceiver.java), so its name says TEAM, and
        mule_pins() sends the marker once the mule has stopped.
        """
        uid = ev.get("uid", "")
        level = self.busy(now)
        if level == lora_load.CALM or uid not in self.mule_pin_sent:
            return None
        _, lat, lon = self.mule_pin_sent[uid]
        if metres_between(point[0], point[1], lat, lon) < MULE_MOVED_M:
            return None
        sent = max(self.mule_pin_sent[uid][0], self.mule_short.get(uid, -math.inf))
        if now - sent < MULE_PIN_SOON_S * level:
            return None
        self.mule_short[uid] = now
        self.mule_pin_sent[uid] = (self.mule_pin_sent[uid][0], point[0], point[1])
        contact = ev.find("detail/contact")
        name = contact.get("callsign", "") if contact is not None else ""
        return LoraOut("pli", "^all", f"{TEAM_LABEL}{name}", point=point, uid=uid)

    def mule_pins(self, markers: list[bytes], now: float) -> list[LoraOut]:
        """Return the mules' markers due on LoRa.

        Always, not only once someone on radio only was heard: a person can hear
        the mule before it hears them (Program Owner, 2026-12-29). They wait behind
        every other pin and leave its reserve alone. from_tak() drops the markers a
        server sends back, so they go out from here alone.
        """
        if self.lora_format == "text":
            return []
        out: list[LoraOut] = []
        for xml in markers:
            ev = parse_cot(xml)
            uid = ev.get("uid", "")
            place = ev.find("point")
            if place is None:
                continue
            lat, lon = float(place.get("lat", "0")), float(place.get("lon", "0"))
            hae = float(place.get("hae", "0"))
            short = self._short_mule(ev, (lat, lon, hae), now)
            if short is not None:
                out.append(short)
                continue
            if not self._mule_pin_due(uid, lat, lon, now):
                continue
            body = small_mule_pin(ev)
            size = len(zlib.compress(body))
            packets = atak_forwarder.packet_count(size, self.pin_apps)
            if self.pin_waiting or not self._pin_room(
                packets, now, reserve=CATCH_UP_RESERVE
            ):
                continue  # another mule may still go in its short form
            self.mule_short.pop(uid, None)
            self.mule_pin_sent[uid] = (now, lat, lon)
            out.append(
                LoraOut("cot", "^all", uid, uid=uid, cot=body, apps=self.pin_apps)
            )
        return out

    def waiting_pins(self, now: float) -> list[LoraOut]:
        """Return the waiting pins there is airtime for now, first come first."""
        for uid, (since, _out) in list(self.pin_waiting.items()):
            if now - since >= PIN_WAIT_S:
                del self.pin_waiting[uid]
                self.pin_seen.pop(uid, None)  # never sent, so not a repeat later
        out = []
        for uid, (_since, pin) in list(self.pin_waiting.items()):
            size = len(zlib.compress(pin.cot))
            if not self._pin_room(atak_forwarder.packet_count(size, pin.apps), now):
                break
            del self.pin_waiting[uid]
            out.append(pin)
        return out or self._missed_pins(now)

    def _missed_pins(self, now: float) -> list[LoraOut]:
        """Return pins to send again, while new ones would still have room."""
        out: list[LoraOut] = []
        while not self.pin_waiting and (pin := self.catch_up.peek()) is not None:
            size = len(zlib.compress(pin.cot))
            packets = atak_forwarder.packet_count(size, pin.apps)
            if not self._pin_room(packets, now, reserve=CATCH_UP_RESERVE):
                break
            self.catch_up.took(now)
            out.append(pin)
        return out

    def _pin(self, ev: ET.Element, uid: str, now: float) -> list[Action]:
        if self.lora_format == "text" or not UID_PATTERN.fullmatch(uid):
            return []
        det = ev.find("detail")
        strip_pin(ev)
        body = ET.tostring(ev)
        size = len(zlib.compress(body))
        if size > PIN_MAX_ZLIB:
            return [Refused(f"pin {uid} is too large for LoRa")]
        if self._pin_repeat(ev, uid, now, from_lora=False):
            return []
        packets = atak_forwarder.packet_count(size, self.pin_apps)
        contact = det.find("contact") if det is not None else None
        callsign = contact.get("callsign", uid) if contact is not None else uid
        out = LoraOut("cot", "^all", callsign, uid=uid, cot=body, apps=self.pin_apps)
        self.catch_up.note(uid, out, now)
        if not self.pin_waiting and self._pin_room(packets, now):
            return [out]
        since = self.pin_waiting[uid][0] if uid in self.pin_waiting else now
        self.pin_waiting[uid] = (since, out)  # a newer version keeps its place
        while len(self.pin_waiting) > QUEUE_MAX:
            self.pin_seen.pop(gone := next(iter(self.pin_waiting)), None)
            del self.pin_waiting[gone]
        return [Refused("no airtime left for pins: it waits its turn")]

    def _chat(self, ev: ET.Element, det: ET.Element) -> list[Action]:
        chat, rem = det.find("__chat"), det.find("remarks")
        if chat is None or rem is None or not (rem.text or "").strip():
            return []
        grp, link = chat.find("chatgrp"), det.find("link")
        sender_uid = (grp.get("uid0") if grp is not None else None) or (
            link.get("uid") if link is not None else ""
        )
        if self.is_echo(sender_uid or ""):
            return []  # an echo: expected on every session the gateway holds
        # The same chat reaches every proxy session the gateway holds; act once.
        # A chat without a messageId (not every client sends one) is told
        # apart by what its sender put in it, or it went out once per session.
        mid = chat.get("messageId", "") or chat_digest(ev, chat.get("id", ""), rem.text)
        now = time.monotonic()
        self.seen_chat = {
            k: t for k, t in self.seen_chat.items() if now - t < SEEN_MESSAGE_TTL_S
        }
        key = f"{sender_uid or ''}{SMUGGLE_SEPARATOR}{mid}"
        if key in self.seen_chat:
            return []
        remember(self.seen_chat, key, now)
        sender = chat.get("senderCallsign", "?")
        if sender_uid:
            self._know(sender_uid, sender, ev, now)
        room, chat_id = chat.get("chatroom", ""), chat.get("id", "")
        text = rem.text.strip()
        if chat_id in self.rooms:
            return self._lora_chat("^all", sender, chat_id, text, sender_uid)
        remote = self.mesh_eud.get(chat_id)
        if remote is not None:  # a direct message to one EUD behind a remote MULE
            node, callsign = remote
            self.replies.sent(node, sender_uid, sender, now)
            if chat_id in self.text_only:
                return self._lora_text(node, sender, text, sender_uid)
            return self._lora_chat(node, sender, callsign, text, sender_uid)
        return [Refused(f"chat for {room!r} is not for the mesh")]

    def _lora_chat(
        self, dest: str, sender: str, to: str, text: str, uid: str = ""
    ) -> list[Action]:
        if self.lora_format == "text":
            return self._lora_text(dest, sender, text, uid)
        framing = TAK_FRAMING_BYTES + (UID_FRAMING_BYTES if uid else 0)
        budget = LoraPayloadBudget(USABLE_BYTES, framing)
        if not fits_payload(text, sender + uid, to, budget):
            return self._too_long(sender, uid)
        # The payload can hold more than a field may: the far gateway's
        # read_takpacket refuses a field over its limit, so it would be lost.
        fields = ((text, MESSAGE_MAX), (sender, CALLSIGN_MAX), (to, TO_MAX))
        if any(len(v.encode()) > limit for v, limit in fields):
            return self._too_long(sender, uid)
        if uid:
            remember(self.sent_uid, uid, time.monotonic())
        return [LoraOut("chat", dest, sender, to=to, text=text, uid=uid)]

    def _lora_text(
        self, dest: str, sender: str, text: str, uid: str | None
    ) -> list[Action]:
        """Send plain text, the only form a radio with no TAK app can show."""
        budget = LoraPayloadBudget(USABLE_BYTES, TEXT_FRAMING_BYTES)
        if not fits_payload(text, sender, "", budget):
            return self._too_long(sender, uid or "")
        return [LoraOut("text", dest, sender, text=text)]

    def _too_long(self, sender: str, uid: str) -> list[Action]:
        """Refuse a chat that does not fit in one packet, and tell its sender."""
        refused = Refused("message exceeds the 231-byte LoRa payload")
        if not uid:
            return [refused]
        text = "Your last message is too long for the radio link. Send a shorter one."
        xml = build_geochat(self.own_callsign, self.own_uid, sender, uid, text)
        return [refused, TakOut(xml, to_uid=uid)]

    def _pli(
        self, ev: ET.Element, det: ET.Element, uid: str, now: float
    ) -> list[Action]:
        if self.is_echo(uid):
            return []  # an echo: expected on every session the gateway holds
        contact = det.find("contact")
        callsign = contact.get("callsign", uid) if contact is not None else uid
        self._know(uid, callsign, ev, now)
        direct = (
            parse_endpoint(contact.get("endpoint", ""), self.loopback_phones)
            if contact is not None
            else None
        )
        if direct is not None:
            remember(self.endpoints, uid, direct)
        if self.lora_format == "text":
            return []  # the stock app cannot show a TAK position
        pt = ev.find("point")
        try:
            point = (
                float(pt.get("lat", "")),
                float(pt.get("lon", "")),
                float(pt.get("hae", "0")),
            )
        except (AttributeError, ValueError):
            return [Refused("PLI without a usable point")]
        if not on_globe(*point[:2]):
            return [Refused("PLI position is not on the globe")]
        if point[:2] != (0.0, 0.0):  # what a phone with no fix sends
            self.teams.read(uid, point, ev.get("time", ""), now)
        box = self.teams.team_of(uid, now)
        if box is not None and (team := self.teams.marker(box, now)) is not None:
            uid, callsign, point = team
        last = self.last_pli.get(uid)
        if last is not None and now - last < self.pli_every(now):
            return []
        if not self._pli_turn(uid, now):
            return [Refused("position airtime budget used up")]
        remember(self.last_pli, uid, now)
        remember(self.sent_uid, uid, now)
        return [LoraOut("pli", "^all", callsign, point=point, uid=uid)]

    def _pli_turn(self, uid: str, now: float) -> bool:
        """Take a place in PLI_BUDGET for uid, or note that it waits for one."""
        window = PLI_BUDGET * self.pli_spacing_s or self.pli_interval_s
        self.pli_times = [t for t in self.pli_times if now - t < window]
        stale = PLI_WAIT_INTERVALS * window
        self.pli_waiting = {
            u: sent for u, sent in self.pli_waiting.items() if now - sent < stale
        }
        ahead = len(self.pli_waiting)
        if uid in self.pli_waiting:
            ahead = list(self.pli_waiting).index(uid)
        if PLI_BUDGET - len(self.pli_times) > min(ahead, PLI_RESERVED):
            self.pli_waiting.pop(uid, None)
            self.pli_times.append(now)
            return True
        # A full queue takes nobody new: evicting its head would starve it.
        if uid in self.pli_waiting or len(self.pli_waiting) < UID_TABLE_MAX:
            self.pli_waiting[uid] = now
        return False

    def _know(self, uid: str, callsign: str, ev: ET.Element, now: float) -> None:
        """Record a client of this side: its uid, and the name it goes by now.

        The server repeats a phone's last event to a new session, which does not
        show that the phone is still here.
        """
        prior, stamp = self.heard_here.get(uid), ev.get("time", "")
        if prior is None or stamp != prior[1]:
            remember(self.heard_here, uid, (now, stamp))
        remember(self.roster, uid, uid)
        remember(self.callsign_key, callsign, uid)
        remember(self.current_callsign, uid, callsign)


# ---------------------------------------------------------------- runtime


def on_globe(lat: float, lon: float) -> bool:
    """Whether a latitude and longitude exist; NaN and infinity do not."""
    return -90 <= lat <= 90 and -180 <= lon <= 180


def encode(out: LoraOut, own_uid: str) -> tuple[bytes, int]:
    """Encode a LoraOut as (payload, Meshtastic port number)."""
    from meshtastic.protobuf import atak_pb2, portnums_pb2

    if out.kind == "text":
        name = f"{out.callsign}: " if out.callsign else ""  # a notice has none
        payload = f"{name}{out.text}".encode()
        return payload, portnums_pb2.PortNum.TEXT_MESSAGE_APP
    t = atak_pb2.TAKPacket()
    t.contact.callsign = out.callsign
    if out.uid:
        t.contact.device_callsign = out.uid
    if out.kind == "chat":
        t.chat.message = out.text
        t.chat.to = out.to
    else:
        lat, lon, hae = out.point or (0.0, 0.0, 0.0)
        t.pli.latitude_i = int(lat * 1e7)
        t.pli.longitude_i = int(lon * 1e7)
        t.pli.altitude = int(hae) if abs(hae) < 9e6 else 0
        if out.uid.startswith(PLACE_PREFIX):
            t.group.role = atak_pb2.MemberRole.HQ
            t.group.team = atak_pb2.Team.White
    return t.SerializeToString(), portnums_pb2.PortNum.ATAK_PLUGIN


class WireError(ValueError):
    """A TAKPacket this gateway will not accept; the message is the reason."""


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    for _ in range(10):
        if i >= len(buf):
            raise WireError("truncated varint")
        b = buf[i]
        i += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, i
        shift += 7
    raise WireError("varint too long")


def _fields(buf: bytes) -> dict[int, int | bytes]:
    """Read one protobuf message's fields in wire order of their last occurrence.

    A field seen twice keeps its last value and moves to the end, so the order
    of the keys tells which member of a oneof was written last.
    """
    out: dict[int, int | bytes] = {}
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        num, wire = key >> 3, key & 7
        if num == 0:
            raise WireError("field number 0")
        value: int | bytes
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire in (1, 5):
            width = 8 if wire == 1 else 4
            if i + width > len(buf):
                raise WireError("truncated fixed field")
            value, i = buf[i : i + width], i + width
        elif wire == 2:
            n, i = _varint(buf, i)
            if i + n > len(buf):
                raise WireError("truncated length-delimited field")
            value, i = buf[i : i + n], i + n
        else:
            raise WireError(f"wire type {wire}")
        out.pop(num, None)
        out[num] = value
    return out


def _sub(fields: dict[int, int | bytes], num: int) -> dict[int, int | bytes]:
    raw = fields.get(num, b"")
    if not isinstance(raw, bytes):
        raise WireError(f"field {num} is not a message")
    return _fields(raw)


def _string(raw: int | bytes, compressed: bool, limit: int) -> str:
    """Decode one TAKPacket string, compressed or plain, within limit bytes.

    Unishox2 output always begins with a 1 bit, so a string whose first byte is
    below 0x80 is plain even in a packet flagged compressed: the TAK Meshtastic
    Gateway leaves `GeoChat.to` uncompressed in packets it flags.
    """
    if not isinstance(raw, bytes):
        raise WireError("string field is not length-delimited")
    if compressed and raw and raw[0] >= 0x80:
        try:
            return unishox2_decode(raw, limit)
        except Unishox2Error as e:
            raise WireError(f"undecodable compressed string: {e}") from e
    if len(raw) > limit:
        raise WireError(f"string longer than {limit} bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise WireError("string is not UTF-8") from e


def carried_uid(carried: str) -> str:
    """Return the sender's uid from the uid field, or "" to have one minted.

    An iPhone's chat carries the chat event's uid there, which holds the sender's:
    "GeoChat.<sender uid>.<room>.<messageId>" (iTAK through the Meshtastic app,
    bench, 2026-12-28; ATAK names its chat events the same way).
    """
    if carried.startswith(CHAT_EVENT_PREFIX):
        carried = carried.removeprefix(CHAT_EVENT_PREFIX).partition(".")[0]
    return carried if UID_PATTERN.fullmatch(carried) else ""


def read_takpacket(payload: bytes) -> LoraIn | None:
    """Parse an ATAK_PLUGIN payload into a LoraIn with no node, or None.

    A minimal reader of upstream's `TAKPacket` (meshtastic `atak.proto`): only
    the fields this gateway carries. It honours `is_compressed`, as the TAK
    Meshtastic Gateway does, and does not use meshtastic's strict protobuf
    parser, whose string fields reject compressed bytes. Raises WireError.
    """
    top = _fields(payload)
    compressed = bool(top.get(1, 0))
    contact = _sub(top, 2)
    callsign = _string(contact.get(1, b""), compressed, CALLSIGN_MAX)
    if any(not ch.isprintable() for ch in callsign):
        raise WireError("callsign is not printable")
    uid = _string(contact.get(2, b""), compressed, UID_AND_MESSAGE_ID_MAX)
    uid, _, message_id = uid.partition(SMUGGLE_SEPARATOR)
    uid = carried_uid(uid)
    if not MESSAGE_ID_PATTERN.fullmatch(message_id):
        message_id = ""  # absent or not an id: a new one is minted
    # payload_variant is a oneof (pli 5, chat 6, detail 7): the last one wins.
    order = list(top)
    variant = max((n for n in (5, 6, 7) if n in top), key=order.index, default=None)
    if variant == 6:
        chat = _sub(top, 6)
        text = _string(chat.get(1, b""), compressed, MESSAGE_MAX)
        to = _string(chat.get(2, b""), compressed, TO_MAX)
        return LoraIn(
            "chat", "", callsign, to=to, text=text, uid=uid, message_id=message_id
        )
    if variant == 5:
        pli = _sub(top, 5)
        lat_raw, lon_raw = pli.get(1, b""), pli.get(2, b"")
        if not (isinstance(lat_raw, bytes) and isinstance(lon_raw, bytes)):
            raise WireError("PLI coordinates are not fixed32")
        if len(lat_raw) != 4 or len(lon_raw) != 4:
            raise WireError("PLI without coordinates")
        lat = int.from_bytes(lat_raw, "little", signed=True) * 1e-7
        lon = int.from_bytes(lon_raw, "little", signed=True) * 1e-7
        if abs(lat) > 90 or abs(lon) > 180:
            raise WireError("PLI coordinates out of range")
        alt = pli.get(3, 0)
        if not isinstance(alt, int):
            raise WireError("PLI altitude is not a varint")
        alt = (alt & 0xFFFFFFFF) - (1 << 32) if alt & 0x80000000 else alt & 0xFFFFFFFF
        return LoraIn("pli", "", callsign, point=(lat, lon, float(alt)), uid=uid)
    return None


def priority_of(out: LoraOut) -> int:
    """Return the rank of a chat or position on the air."""
    if out.answer:
        return PRIORITY_ANSWER
    if out.kind != "pli":
        return PRIORITY_MEDEVAC if out.medevac else PRIORITY_CHAT
    is_mule = out.uid.startswith(PLACE_PREFIX)
    return PRIORITY_MULE if is_mule else PRIORITY_POSITION


def channel_use(packet: dict[str, Any], me: str) -> float | None:
    """Return the channel use this node's own radio reports, in percent.

    It is left out of the message when it is zero. Another radio's says how busy
    the air is where that radio is, not here.
    """
    sent = (packet.get("decoded") or {}).get("telemetry") or {}
    if packet.get("fromId") != me or "deviceMetrics" not in sent:
        return None
    return float(sent["deviceMetrics"].get("channelUtilization", 0.0))


#: Where a held packet keeps how many radio places it leaves free (Gateway.to_radio).
LEAVE = "_leave"


def urgency(held: tuple[float, bytes, dict[str, Any]]) -> int:
    """Return how soon a held packet goes: chat before positions."""
    return int(held[2].get("priority", PRIORITY_CHAT))


def radio_lost(interface: Any = None) -> None:  # noqa: ANN401
    """Exit when the library reports the radio gone; systemd starts us again.

    Runs on the library's reader thread, so the process ends here rather than
    trying to unwind the event loop from another thread. The library sends the
    same message when the gateway itself closes the radio; that is ignored.
    """
    if getattr(interface, "_wantExit", False):
        return
    log("radio lost", exit=RADIO_LOST_EXIT)
    sys.stdout.flush()
    os._exit(RADIO_LOST_EXIT)


def sd_notify(message: str, env: dict[str, str] | None = None) -> bool:
    """Send one systemd notify message; False when not started by systemd."""
    path = (os.environ if env is None else env).get("NOTIFY_SOCKET", "")
    if not path:
        return False
    if path.startswith("@"):
        path = "\0" + path[1:]  # an abstract socket
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.sendto(message.encode(), path)
    return True


def watchdog_times(env: Mapping[str, str]) -> tuple[float, float | None]:
    """Return how often to ping systemd, and after how long a still loop dumps.

    systemd.service(5), WatchdogSec=: "The time configured here will be passed to
    the executed service process in the WATCHDOG_USEC= environment variable." With
    none, nobody is watching, and nothing is dumped.
    """
    try:
        limit = int(env.get("WATCHDOG_USEC", "")) / 1e6
    except ValueError:
        return WATCHDOG_PING_S, None
    if limit <= 0:
        return WATCHDOG_PING_S, None
    return min(WATCHDOG_PING_S, limit / 3), limit * 2 / 3


#: What the unit's ExecStopPost records, by systemd.exec(5)'s $SERVICE_RESULT
#: ("watchdog: Watchdog keep-alive ping was enabled for the service, but the
#: deadline was missed.") and $EXIT_STATUS ("the numeric exit code formatted as
#: string if $EXIT_CODE is exited").
STOPS = {"watchdog": "the gateway stood still", str(RADIO_STUCK_EXIT): "radio stuck"}


def note_stop(path: str, env: dict[str, str], wall: float) -> dict[str, Any] | None:
    """Record a stop by the watchdog or by a stuck radio, for the status page."""
    why = STOPS.get(env.get("SERVICE_RESULT", ""))
    if why is None and env.get("EXIT_CODE") == "exited":
        why = STOPS.get(env.get("EXIT_STATUS", ""))
    if why is None:
        return None
    try:
        count = int(json.loads(Path(path).read_text("utf-8")).get("count", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        count = 0
    record = {"at": int(wall), "why": why, "count": count + 1}
    tmp = f"{path}.new"
    Path(tmp).write_text(json.dumps(record) + "\n", "utf-8")
    os.replace(tmp, path)
    return record


def task_ended(task: asyncio.Task) -> None:
    """Exit when a background task fails, so systemd starts the gateway again."""
    if task.cancelled() or task.exception() is None:
        return  # stopped on purpose, or finished its work
    name = task.get_coro().__name__
    log("task failed", task=name, err=repr(task.exception())[:200])
    sys.stdout.flush()
    os._exit(TASK_FAILED_EXIT)


class RadioThread:
    """The radio library's calls, made on a thread of their own (BB-121).

    The event loop hands a packet over and goes on. It never waits for the radio,
    so a radio that does not answer stops only this thread, and the gateway sees
    how long it has waited (``stuck_s``) and on which line (``where``).

    Two places in the library can hold a caller without limit (meshtastic 2.7.11,
    pyserial 3.5). Which one stopped the gateway on 2026-12-30 is not known; the
    next ``radio stuck`` line in the log names it.

    1. A full radio. mesh_interface.py, MeshInterface._sendToRadio::

           while not self._queueHasFreeSpace():
               logger.debug("Waiting for free space in TX Queue")
               time.sleep(0.5)

       ``_queueHasFreeSpace`` reads ``self.queueStatus.free``, which each packet
       lowers (``_queueClaim``) and only the radio's answer, read on the library's
       reader thread, sets again (``_handleQueueStatusFromRadio``). Firmware
       2.7.26 answers each packet it is given, and by itself only once a full
       queue has room again (src/mesh/MeshService.cpp, MeshService::loop, ``if
       (lastQueueStatus.free == 0)``). A radio that cannot get on the air keeps
       its queue full, and the caller waits for as long as that lasts.
    2. A radio that stops reading its USB line. serial_interface.py opens the
       port with ``write_timeout=0``, and pyserial's serialposix.py,
       Serial.write, then retries ``n = os.write(self.fd, d)`` for as long as
       the line takes nothing, ignoring ``errno.EAGAIN``; ``flush`` is
       ``termios.tcdrain(self.fd)``.

    The heartbeat and acknowledgements used to call sendData() on the event
    loop with no check of the radio's room at all.

    A packet a full radio refuses is lost without a word: the library drops it
    (``if queueStatus.res: return``), and the firmware makes room only by
    dropping a lower-priority packet of the radio's own, never one it relays for
    others (MeshPacketQueue::replaceLowerPriorityPacket skips a packet with
    ``tx_after``). On a busy channel the radio's queue fills with others'
    packets the library is never told of. So the radio's refusals are read
    here, and the gateway gives each refused packet back to its own queue
    (``take_refused``): an emergency, its answer, the heartbeat and
    acknowledgements up to URGENT_TRIES times, anything else REFUSED_TRIES.
    """

    def __init__(
        self,
        iface: Any,  # noqa: ANN401 (a meshtastic interface)
        clock: Any = time.monotonic,  # noqa: ANN401
        start: bool = True,
    ) -> None:
        """Hold the interface, and start the thread that calls it."""
        self.iface = iface
        self.clock = clock
        self.calls: queue.SimpleQueue[tuple[bytes, dict[str, Any]]] = (
            queue.SimpleQueue()
        )
        self.lock = threading.Lock()
        self.waiting = 0  # handed over and not yet sent
        self.busy_since: float | None = None
        self.failed = 0
        #: packet id -> what was sent, and how many times, until the radio answers
        self.sent: dict[int, tuple[bytes, dict[str, Any], int]] = {}
        self.refused_ids: set[int] = set()  # refused before sendData() returned
        self.refused: list[tuple[bytes, dict[str, Any], int]] = []
        heard = getattr(iface, "_handleQueueStatusFromRadio", None)
        if callable(heard):

            def answered(status: Any) -> None:  # noqa: ANN401 (mesh_pb2.QueueStatus)
                heard(status)
                if status.res and status.mesh_packet_id:
                    self.note_refused(status.mesh_packet_id)

            # The reader thread calls it by this name for every answer
            # (MeshInterface._handleFromRadio).
            iface._handleQueueStatusFromRadio = answered
        self.thread = threading.Thread(target=self.run, name="radio", daemon=True)
        if start:
            self.thread.start()

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        """Everything but sending is the library's own (nodes, channels, status)."""
        return getattr(self.__dict__["iface"], name)

    def sendData(self, payload: bytes, tries: int = 0, **kw: Any) -> None:  # noqa: ANN401
        """Hand one packet to the radio's thread; never waits."""
        with self.lock:
            self.waiting += 1
        self.calls.put((payload, {**kw, TRIES: tries}))

    def note_refused(self, pid: int) -> None:
        """On the reader thread: the radio had no room for this packet."""
        with self.lock:
            item = self.sent.pop(pid, None)
            if item is None:
                self.refused_ids.add(pid)  # its sendData() has not returned yet
                return
            self._again(item)

    def _again(self, item: tuple[bytes, dict[str, Any], int]) -> None:
        payload, kw, tries = item
        urgent = int(kw.get("priority", PRIORITY_ANSWER)) >= PRIORITY_ANSWER
        if tries + 1 >= (URGENT_TRIES if urgent else REFUSED_TRIES):
            log("radio refused a packet", tries=tries + 1, given_up=True)
            return
        self.refused.append((payload, kw, tries + 1))

    def take_refused(self) -> list[tuple[bytes, dict[str, Any], int]]:
        """Return the packets the radio refused, to be sent again."""
        with self.lock:
            out, self.refused = self.refused, []
        return out

    def ready(self) -> bool:
        """Whether everything handed over has gone to the radio."""
        with self.lock:
            return self.waiting == 0

    def stuck_s(self, now: float) -> float:
        """How long the call to the radio now running has taken; 0 when idle."""
        with self.lock:
            since = self.busy_since
        return 0.0 if since is None else max(0.0, now - since)

    def where(self) -> list[str]:
        """Return the radio thread's stack, innermost line last."""
        frame = sys._current_frames().get(self.thread.ident or -1)
        if frame is None:
            return []
        return [line.strip() for line in traceback.format_stack(frame)]

    def run(self) -> None:
        """Send what the event loop hands over, one packet at a time."""
        while True:
            self.send_one(*self.calls.get())

    def send_one(self, payload: bytes, kw: dict[str, Any]) -> None:
        """Give the library one packet; a failure costs only that packet."""
        with self.lock:
            self.busy_since = self.clock()
        tries = kw.pop(TRIES, 0)
        try:
            packet = self.iface.sendData(payload, **kw)
            pid = getattr(packet, "id", 0)
            with self.lock:
                if pid in self.refused_ids:
                    self.refused_ids.discard(pid)
                    self._again((payload, kw, tries))
                elif pid:
                    self.sent[pid] = (payload, kw, tries)
                    while len(self.sent) > SENT_MAX:
                        self.sent.pop(next(iter(self.sent)))
        except Exception as e:  # the library raises its own and OSError
            self.failed += 1
            log("radio send failed", err=repr(e)[:120])
        finally:
            with self.lock:
                self.busy_since = None
                self.waiting -= 1


EVENT_END = b"</event>"


async def read_frame(reader: asyncio.StreamReader) -> bytes | None:
    """Return the server's next frame, up to and including ``</event>``.

    None for an event longer than the reader's limit (PyTAK's is asyncio's
    default, 64 KiB): it is read past and dropped, so it costs only itself.
    readuntil() raised LimitOverrunError, which ended the session, and the
    server sent the same event after the reconnect (bug hunt). That error
    leaves the data in the buffer and says how much of it can go.
    """
    try:
        return await reader.readuntil(EVENT_END)
    except asyncio.LimitOverrunError as e:
        await reader.readexactly(e.consumed)
    while True:  # the rest of the long event, up to its end
        try:
            await reader.readuntil(EVENT_END)
            return None
        except asyncio.LimitOverrunError as e:
            await reader.readexactly(e.consumed)


def reconnect_delay(failures: int) -> float:
    """Return the wait after ``failures`` tries in a row that did not connect."""
    doublings = min(max(failures - 1, 0), 32)  # 2**32 is past any cap
    return min(RECONNECT_FIRST_S * 2**doublings, RECONNECT_MAX_S)


def lose_silent_server(writer: asyncio.StreamWriter) -> None:
    """Have the kernel drop a connection whose data stays unacknowledged."""
    sock, option = writer.get_extra_info("socket"), "TCP_USER_TIMEOUT"
    if sock is not None and hasattr(socket, option):  # Linux
        sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, option), SERVER_SILENT_MS)


def fills_row(s: lora_load.Sender) -> dict[str, Any]:
    """Return what the setup page shows of someone who fills the channel."""
    part = None if s.part is None else round(s.part)
    fills = {"packets": s.packets, "positions": s.positions, "minutes": s.minutes}
    return {"fills": fills | {"part": part}}


def is_person(det: ET.Element) -> bool:
    """Whether a CoT detail is a TAK client's own position (takv or endpoint)."""
    contact = det.find("contact")
    return det.find("takv") is not None or (
        contact is not None and bool(contact.get("endpoint"))
    )


# How often the phones' clock offsets are written for ftx_clock.py, at most.
CLOCK_WRITE_S = 30
#: Readings kept for each phone, about two minutes of positions. ftx_clock.py
#: uses the one that arrived soonest.
CLOCK_RECENT = 8
#: The device name on what a gateway itself sends to TAK.
GW_DEVICE = "FML bench"
#: Senders that are not phones. The test scripts run on a node and repeat its clock,
#: so three of them once confirmed a clock that was two minutes slow (BB-63). So does
#: a gateway, whose own marker the server sent back when it connected again: that
#: outvoted two phones that agreed, and the clock stayed wrong (BB-95).
NOT_PHONES = frozenset({"test", "lab", GW_DEVICE})


def clock_sample(xml: bytes, now: float) -> tuple[str, float] | None:
    """Read a TAK client's own position as (uid, its clock minus this node's).

    FTX 2027 (Program Owner, 2026-12-18): the host's clock may come from the
    phones' clocks. ATAK and iTAK stamp each position event's ``time`` with the
    phone's clock, which the phone keeps from the network or GPS; this reads
    that stock field and records nothing else. Only events with ``takv``, which
    only a TAK client sends about itself, count; the gateway's own events for
    LoRa users are left out by the caller (``Translator.is_echo``). None for
    anything else.
    """
    try:
        ev = parse_cot(xml)
    except ET.ParseError:
        return None
    takv = ev.find("detail/takv")
    if (
        not ev.get("type", "").startswith("a-f-")
        or takv is None
        or takv.get("device") in NOT_PHONES
    ):
        return None
    try:
        stamp = datetime.fromisoformat(ev.get("time", "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return None
    return ev.get("uid", ""), stamp.timestamp() - now


#: What the nodes' own markers are called. They never go to LoRa.
PLACE_PREFIX = "fml-mule-"
#: On a team point's new version that nobody pressed Send for (ftx_team_points.py).
AUTO_TAG = "ftx_auto"
#: Seconds between showings of the nodes on the map. A late phone waits this long.
PLACES_S = 30.0
#: How old a phone's position may be and still place a node. A phone that is not
#: moving reports every three minutes.
PLACE_FIX_S = 600.0
#: How far east of its phone a node is drawn (Program Owner, 2026-12-21). On the
#: same spot, the person's own marker covers it in iTAK (BB-80).
BESIDE_M = 5
METRES_PER_DEGREE = 111_320.0


def metres_between(lat: float, lon: float, lat2: float, lon2: float) -> float:
    """Return the distance on the ground, good to well under 1 % at this scale."""
    east = (lon - lon2 + 180) % 360 - 180
    return METRES_PER_DEGREE * math.hypot(
        lat - lat2, east * math.cos(math.radians(lat))
    )


def beside(point: list[float]) -> tuple[float, float, float]:
    """Return the point BESIDE_M to the east, where a node is drawn."""
    lat, lon, hae = point
    east = BESIDE_M / (METRES_PER_DEGREE * max(0.01, math.cos(math.radians(lat))))
    return lat, (lon + east + 180) % 360 - 180, hae


#: Who is near is measured every 30 s (ftx_where.py); older says nothing.
PHONES_NEAR_S = 100.0
#: A phone fainter than this does not move a node that already has a place, so
#: the last person to walk away from a dropped node does not take it along.
#: UNVERIFIED in the field: a guess at about 50 m in the open.
FAINT_DBM = -75


def phone_fix(xml: bytes) -> tuple[str, str, tuple[float, float, float]] | None:
    """Read a phone's own position as (uid, callsign, point); None without a fix.

    A phone that does not know where it is sends 0, 0. An unknown error (ce
    9999999) does not mean that: iTAK 27.2.1 sends it with every position
    (seen on a real iPhone, 2026-12-21, BB-76).
    """
    who = own_position(xml)
    if who is None or not who[0]:
        return None
    point = parse_cot(xml).find("point")
    if point is None:
        return None
    try:
        lat, lon, hae = (float(point.get(k, "nan")) for k in ("lat", "lon", "hae"))
    except ValueError:
        return None
    if not (abs(lat) <= 90 and abs(lon) <= 180) or (lat, lon) == (0.0, 0.0):
        return None
    return *who, (lat, lon, hae if abs(hae) < 9_999_999 else 0.0)


#: A phone farther than this from everyone else does not place a node. A phone with
#: a made-up position once put a node 1,500 km away (B-68). An exercise area of 50 by
#: 50 miles is 80 km across, so a team may be at one edge and the rest in the middle.
FAR_M = 50_000.0


def is_astray(
    point: tuple[float, float, float], others: list[tuple[float, float]]
) -> bool:
    """Whether a position is far from everyone else's, with enough to compare.

    Against one other, nothing says which of the two is wrong.
    """
    if len(others) < 2:
        return False
    return all(
        metres_between(point[0], point[1], lat, lon) > FAR_M for lat, lon in others
    )


def place_nodes(
    places: dict[str, dict[str, Any]],
    near: list[dict[str, Any]],
    fixes: dict[str, tuple[str, tuple[float, float, float], float]],
    mono: float,
    now: float,
) -> dict[str, dict[str, Any]]:
    """Return where each node is: at its strongest phone, else where it was last.

    Program Owner, 2026-12-21. The strongest phone with a recent position is
    used, and a node with no phone keeps its place. Nodes are told apart by the
    box, not the name: a node that takes over as TAK host takes the name too. A
    phone that is_astray() places nothing, and the next strongest is asked.
    """
    recent = {
        uid: (point[0], point[1])
        for uid, (_name, point, when) in fixes.items()
        if mono - when <= PLACE_FIX_S
    }
    new = {
        box: {**place, "live": False, "here": False} for box, place in places.items()
    }
    for node in near:
        box = str(node["id"])
        old = new.get(box, {})
        new[box] = {**old, "name": str(node["node"]), "live": False, "here": True}
        for uid, dbm in node["phones"]:
            callsign, point, when = fixes.get(uid, ("", (0.0, 0.0, 0.0), -math.inf))
            if mono - when > PLACE_FIX_S:
                continue
            others = [at for other, at in recent.items() if other != uid]
            others += [
                (place["point"][0], place["point"][1])
                for other, place in places.items()
                if other != box and "point" in place
            ]
            if is_astray(point, others):
                continue
            if dbm >= FAINT_DBM or "point" not in old:
                new[box] |= {
                    "point": list(point),
                    "phone": callsign,
                    "dbm": int(dbm),
                    "at": int(now - (mono - when)),
                    "live": True,
                }
            break
    return new


def build_node_place(box: str, place: dict[str, Any], names: set[str]) -> bytes:
    """Build the marker for one node. Its remarks say how the place is known."""
    name = place["name"]
    if not place["here"] and name in names:
        name += " (lost)"  # another box has taken its name over
    ev, det = _event(
        NODE_COT_TYPE,
        f"{PLACE_PREFIX}{box}",
        beside(place["point"]),
        PLACE_STALE_S,
        "m-g",
    )
    ET.SubElement(det, "contact", {"callsign": name})
    ET.SubElement(det, "precisionlocation", {"geopointsrc": "Calc", "altsrc": "Calc"})
    seen = time.strftime("%H:%M", time.localtime(place["at"]))
    if place["live"]:
        text = f"At {place['phone']}, its strongest phone ({place['dbm']} dBm)"
    else:
        text = f"Last known {seen}, at {place['phone']}"
    if not place["here"]:
        text += ". The TAK host cannot reach this node"
    text += f". Drawn {BESIDE_M} m east of that phone. Not a GPS fix"
    ET.SubElement(det, "remarks").text = text
    return cot_bytes(ev)


def own_position(xml: bytes) -> tuple[str, str] | None:
    """Read a phone's own position from the server as (uid, callsign).

    None for anything else, including the positions this program builds for
    phones it hears over LoRa.
    """
    try:
        ev = parse_cot(xml)
    except ET.ParseError:
        return None
    takv, contact = ev.find("detail/takv"), ev.find("detail/contact")
    if (
        not ev.get("type", "").startswith("a-f-")
        or takv is None
        or contact is None
        or takv.get("platform") == GW_PLATFORM
    ):
        return None
    return ev.get("uid", ""), contact.get("callsign", "")


def is_pin_type(typ: str) -> bool:
    """Whether a CoT type is one the gateway relays as a pin (B-20)."""
    return typ.startswith(PIN_TYPE_PREFIXES)


def is_pin(typ: str, det: ET.Element | None) -> bool:
    """Whether an event is a pin, not a person.

    Only an "a-" type can be either, told apart by is_person(). A map point is
    never a person, even with a contact address: an iPhone's pin that came through
    the Meshtastic app was refused as one (bench, 2026-12-28).
    """
    if not is_pin_type(typ):
        return False
    return not typ.startswith("a-") or det is None or not is_person(det)


def chat_digest(ev: ET.Element, chat_id: str, text: str) -> str:
    """Stand in for a chat's missing messageId: what its sender put in it."""
    parts = (ev.get("uid", ""), ev.get("time", ""), chat_id, text)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:32]


def strip_pin(ev: ET.Element) -> None:
    """Take out of a pin what servers and radios add on the way (PIN_STRIP)."""
    det = ev.find("detail")
    if det is not None:
        for name in PIN_STRIP:
            for child in det.findall(name):
                det.remove(child)


def small_mule_pin(ev: ET.Element) -> bytes:
    """Return a mule's marker cut down for LoRa: 2 packets where it took 6."""
    strip_pin(ev)
    ev.set("stale", cot_time(NODE_STALE_S))
    point, det = ev.find("point"), ev.find("detail")
    if point is not None:
        for axis in ("lat", "lon"):
            point.set(axis, f"{float(point.get(axis, '0')):.5f}")  # about 1 m
    if det is not None:
        for child in det.findall("precisionlocation"):
            det.remove(child)
        for note in det.findall("remarks"):
            known = re.match(r"Last known \d\d:\d\d", note.text or "")
            now = time.strftime("%H:%M")
            note.text = known[0] if known else f"Near a phone {now}"
    return ET.tostring(ev)


def content_key(ev: ET.Element) -> str:
    """Return what makes a pin different, leaving out its times.

    Attribute order and white space are left out as well: the server may write
    the event out again in its own way.
    """
    ev = copy.deepcopy(ev)
    strip_pin(ev)
    keep = ET.Element("k", {"type": ev.get("type", "")})
    keep.extend(ev)
    text = ET.canonicalize(ET.tostring(keep), strip_text=True)
    return hashlib.sha256(text.encode()).hexdigest()


def version_key(ev: ET.Element) -> str:
    """Return what tells one sending of a pin from another: content and time."""
    return f"{content_key(ev)} {ev.get('time', '')}"


def is_minted(uid: str) -> bool:
    """Whether a uid is one this gateway made up for a remote EUD (mesh_uid)."""
    return uid.startswith(MESH_PREFIX)


def remember(table: dict[str, Any], key: str, value: object) -> None:
    """Set ``table[key]``, keeping UID_TABLE_MAX entries, the oldest going first."""
    table.pop(key, None)  # re-inserted, so the order is by when it was last set
    table[key] = value
    while len(table) > UID_TABLE_MAX:
        table.pop(next(iter(table)))


def node_uid(node: str) -> str:
    """MESHTASTIC-%08X for a node id such as "!22509c08"."""
    try:
        return f"{NODE_PREFIX}{int(node.lstrip('!'), 16):08X}"
    except ValueError:
        return f"{NODE_PREFIX}{re.sub(r'[^A-Za-z0-9]', '', node)[:16]}"


def with_sender(packet: dict[str, Any]) -> dict[str, Any]:
    """Return the packet with its sender's id, also for a radio not known yet.

    meshtastic-python looks ``fromId`` up in the radio's node list and leaves it
    None for a sender missing from it (``_nodeNumToId``, mesh_interface.py), as
    everyone is to a radio just swapped in. The number in ``from`` is in every
    packet, and the id is that number in hex.
    """
    num = packet.get("from")
    if packet.get("fromId") or type(num) is not int or not 0 < num < BROADCAST_NUM:
        return packet
    return {**packet, "fromId": f"!{num:08x}"}


def read_position(position: dict[str, Any]) -> tuple[float, float, float] | None:
    """Return (lat, lon, alt) from a decoded Position, or None without a fix.

    The library adds float latitude/longitude beside the integer latitudeI and
    longitudeI fields (1e-7 degrees). A position of exactly 0,0, or one with no
    coordinates, is the firmware saying it has no fix.
    """
    lat_i, lon_i = position.get("latitudeI"), position.get("longitudeI")
    if isinstance(lat_i, int) and isinstance(lon_i, int):
        lat, lon = lat_i / 1e7, lon_i / 1e7
    else:
        lat, lon = position.get("latitude"), position.get("longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            return None
    if (lat, lon) == (0, 0) or not on_globe(lat, lon):
        return None
    alt = position.get("altitude", 0)
    return float(lat), float(lon), float(alt if isinstance(alt, int | float) else 0)


def decode(
    packet: dict[str, Any], channel: int, me: str, node_positions: bool = False
) -> LoraIn | None:
    """Turn a received Meshtastic packet into a LoraIn, or None if not accepted.

    ``node_positions`` also accepts plain POSITION_APP reports on the channel,
    so a standalone GPS radio shows on the TAK map (off by default, as the phone
    apps' Mesh-to-CoT is).
    """
    d = packet.get("decoded") or {}
    on_channel = packet.get("channel", 0) == channel
    direct_to_me = bool(packet.get("pkiEncrypted")) and packet.get("toId") == me
    if not (on_channel or direct_to_me):
        return None
    node = packet.get("fromId") or ""
    if d.get("portnum") == "TEXT_MESSAGE_APP":
        name = ((packet.get("_user") or {}).get("longName")) or node
        direct = packet.get("toId") == me
        return LoraIn("text", node, name, text=d.get("text", ""), direct=direct)
    if d.get("portnum") == "POSITION_APP" and on_channel and node_positions:
        if node == me:
            return None
        point = read_position(d.get("position") or {})
        if point is None:
            return None
        name = ((packet.get("_user") or {}).get("longName")) or node
        pos = d.get("position") or {}
        manual = pos.get("locationSource") == "LOC_MANUAL"
        return LoraIn(
            "pli",
            node,
            name,
            point=point,
            source="fixed" if manual else "node",
            fix_at=None if manual else fix_time(pos, time.time()),
        )
    if d.get("portnum") != "ATAK_PLUGIN":
        return None
    payload = d.get("payload")
    if not isinstance(payload, bytes | bytearray):
        return None
    try:
        m = read_takpacket(bytes(payload))
    except WireError as e:
        log("lora refused", frm=node, reason=str(e))  # the reason only, no content
        return None
    if m is None:
        return None
    return replace(m, node=node, callsign=m.callsign or node)


def forwarder_in(packet: dict[str, Any], channel: int, me: str) -> ForwarderIn | None:
    """Return a port 257 packet on the relayed channel, or to this radio."""
    d = packet.get("decoded") or {}
    if d.get("portnum") != "ATAK_FORWARDER":
        return None
    on_channel = packet.get("channel", 0) == channel
    to_me = packet.get("toId") == me
    node = packet.get("fromId") or ""
    payload = d.get("payload")
    if not (on_channel or to_me) or node == me:
        return None
    if not isinstance(payload, bytes | bytearray) or not payload:
        return None
    name = ((packet.get("_user") or {}).get("longName")) or node
    return ForwarderIn(node, name, bytes(payload))


#: A channel key the operator generated: 16 or 32 bytes (AES-128 or AES-256).
#: A one-byte psk is a shorthand for the published default key, and an empty
#: one is no encryption (Meshtastic channel.proto, ChannelSettings.psk).
PRIVATE_PSK_LENGTHS = (16, 32)


def select_channel(
    channels: list[tuple[int, int, str, bytes]], name: str, allow_primary: bool
) -> int:
    """Pick the channel index the gateway relays, or refuse.

    ``channels`` is (index, role, name, psk) per slot; role 0 is DISABLED.
    The bench rule was "never index 0", because there index 0 was the public
    mesh. The FTX deployment instead makes its private channel the primary,
    because the phone apps' built-in TAK servers only relay on a primary channel
    with a non-default name and key (Meshtastic-Apple 2.7.30). So index 0 is
    accepted only when asked for and only when its key is an operator's key.
    """
    found = [c for c in channels if c[1] and c[2] == name]
    if len(found) != 1:
        raise SystemExit(f"FAIL: channel {name!r} not found exactly once")
    index, _role, _name, psk = found[0]
    if index == 0:
        if not allow_primary:
            raise SystemExit(
                f"FAIL: {name!r} is the primary channel; pass --allow-primary"
            )
        if len(psk) not in PRIVATE_PSK_LENGTHS:
            raise SystemExit(
                f"FAIL: primary channel {name!r} has a default or empty key; "
                "set a private key before relaying on it"
            )
    return index


@dataclass
class Proxy:
    """A server session held on behalf of one EUD behind a remote MULE.

    A TAK server binds one identity to one connection and routes a direct
    message (`<marti><dest>`) to the connection holding that callsign. An EUD
    that exists on the server only as events the gateway relays over its own
    connection is therefore unreachable by direct message -- measured on the
    bench on 2026-10-18 with OpenTAKServer and an iTAK client. Giving each
    remote EUD its own session, opened with the gateway's certificate and
    announced with that EUD's SA, makes the server bind it like any EUD.
    """

    uid: str
    node: str
    callsign: str
    point: tuple[float, float, float] | None = None
    writer: asyncio.StreamWriter | None = None
    last_used: float = 0.0
    heard: float | None = None  # monotonic: when point came over LoRa
    released: bool = False  # the phone has connected itself
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


@dataclass
class Failover:
    """Whether a standby gateway relays, from probes of the authority.

    Pure: fed one probe result at a time, it says whether to relay. A gateway
    with no standby target is built active and never fed.
    """

    active: bool = False
    fails: int = 0
    oks: int = 0

    def observe(self, reachable: bool) -> bool:
        """Record one probe; return whether this gateway relays now."""
        if reachable:
            self.oks, self.fails = self.oks + 1, 0
            if self.active and self.oks >= FAILBACK_AFTER:
                self.active = False
        else:
            self.fails, self.oks = self.fails + 1, 0
            if not self.active and self.fails >= FAILOVER_AFTER:
                self.active = True
        return self.active


def multicast_socket(group: tuple[str, int], iface: str) -> socket.socket:
    """Open a non-blocking UDP socket joined to `group` on the interface `iface`.

    Loopback is off, so the gateway never reads back what it sent; other hosts
    on the access network, the phones, receive it as usual.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", group[1]))
    membership = struct.pack(
        "4s4s", socket.inet_aton(group[0]), socket.inet_aton(iface)
    )
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, MULTICAST_TTL)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
    sock.setblocking(False)
    return sock


def multicast_group_for(xml: bytes) -> tuple[str, int]:
    """Return the ATAK multicast group a CoT event belongs on."""
    return CHAT_GROUP if b'type="b-t-f"' in xml else SA_GROUP


class Gateway:
    """Radio + PyTAK connections around a Translator."""

    def __init__(self, a: argparse.Namespace) -> None:
        """Hold arguments and state; nothing connects until run()."""
        self.a = a
        self.tr = Translator(a.uid, frozenset(a.room), a.lora_format, a.pli_interval)
        self.tr.pli_spacing_s = getattr(a, "pli_spacing", 0.0)
        self.tr.own_name = getattr(a, "node_name", None) or self.tr.own_name
        self.multicast = getattr(a, "tak", "server") == "multicast"
        if self.multicast:
            # Phones send remote contacts' direct messages here (DIRECT_PORT).
            self.tr.own_endpoint = f"{a.multicast_if}:{DIRECT_PORT}:tcp"
            self.tr.loopback_phones = ipaddress.IPv4Address(a.multicast_if).is_loopback
        self.direct_open = 0
        self.writer: asyncio.StreamWriter | None = None
        self.pending: list[tuple[float, bytes]] = []
        self.proxies: dict[str, Proxy] = {}
        #: uid or callsign of a phone connected itself -> when last heard.
        self.direct: dict[str, float] = {}
        self.stats = dict.fromkeys(
            ("to_tak", "to_lora", "refused", "flushed", "overflow", "connects"), 0
        )
        self.stats.update(
            proxies=0,
            proxy_fallback=0,
            standby_dropped=0,
            expired=0,
            multicast_protobuf=0,
            direct_in=0,
            direct_out=0,
            direct_fallback=0,
        )
        standby = getattr(a, "standby_while_reachable", None)
        self.failover = Failover(active=standby is None)
        self.mc: dict[tuple[str, int], socket.socket] = {}
        self.refused_version: tuple[int, int, int] | None = None
        # Pins on port 257 (B-20): reassembly, and packets waiting to go out.
        self.forwarder = atak_forwarder.Receiver()
        # (0 for an emergency, else 1; order of arrival; the packet)
        self.forwarder_out: asyncio.PriorityQueue[tuple[int, int, bytes]] = (
            asyncio.PriorityQueue()
        )
        self.forwarder_count = itertools.count()
        self.teams_read = -math.inf
        #: uid -> the packets of its newest state, sent or not
        self.alert_packets: dict[str, set[bytes]] = {}
        self.for_radio: list[tuple[float, bytes, dict[str, Any]]] = []
        self.radio_sent = -math.inf
        # Notices to senders on this side (Translator._too_long).
        self.notices: asyncio.Queue[TakOut] = asyncio.Queue()
        #: node -> its name and when a TAK message not read here came from it.
        self.newer: dict[str, tuple[str, float]] = {}
        # The phones' clock offsets, for ftx_clock.py on the TAK host.
        self.clock: dict[str, dict[str, Any]] = {}
        self.clock_written = 0.0
        # Each phone's last position, and where that puts the nodes.
        self.fixes: dict[str, tuple[str, tuple[float, float, float], float]] = {}
        self.places: dict[str, dict[str, Any]] = {}
        #: When the radio last heard any other radio, and when it was opened (B-41).
        self.heard_any: float | None = None
        self.radio_opened: float | None = None

    def relaying(self) -> bool:
        """Whether this gateway relays now (always, unless it is a standby)."""
        return self.failover.active

    def radio_up(self, loop: asyncio.AbstractEventLoop, inbox: asyncio.Queue) -> None:
        """Open the radio and route accepted packets into the event loop."""
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub

        # Never called on the event loop (BB-121): RadioThread says why.
        self.iface = RadioThread(
            SerialInterface(self.a.dev or glob.glob("/dev/ttyACM*")[0])
        )
        self.ch = select_channel(
            [
                (c.index, c.role, c.settings.name, bytes(c.settings.psk))
                for c in self.iface.localNode.channels
            ],
            self.a.channel,
            self.a.allow_primary,
        )
        self.me = self.iface.getMyNodeInfo()["user"]["id"]
        self.heartbeat_setup(
            [(c.index, c.role, c.settings.name) for c in self.iface.localNode.channels]
        )
        if self.a.relay_node_positions:
            precision = self.iface.localNode.channels[
                self.ch
            ].settings.module_settings.position_precision
            if precision < FULL_POSITION_PRECISION:
                # Meshtastic truncates positions on a channel to this many bits;
                # the default 13 put a simulated radio about 3 km off (FTX
                # verification record). Warn, do not refuse: the operator may
                # have chosen it.
                log("warning", channel_position_precision=precision, wants=32)

        def on_rx(packet: dict[str, Any], interface: Any) -> None:  # noqa: ANN401
            packet = with_sender(packet)
            if packet.get("fromId") not in (None, self.me):
                self.heard_any = time.monotonic()  # B-41: the radio hears something
            use = channel_use(packet, self.me)
            if use is not None:
                now = time.monotonic()
                loop.call_soon_threadsafe(self.tr.load.report, use, now)
                return
            user = (interface.nodes or {}).get(packet.get("fromId"), {}).get("user")
            m = decode(
                {**packet, "_user": user},
                self.ch,
                self.me,
                self.a.relay_node_positions,
            )
            if m is not None:
                loop.call_soon_threadsafe(inbox.put_nowait, m)
                return
            f = forwarder_in({**packet, "_user": user}, self.ch, self.me)
            if f is not None:
                loop.call_soon_threadsafe(inbox.put_nowait, f)
                return
            hb = self.accept_heartbeat(packet)
            if hb is not None:
                self.heard_heartbeat(hb)
                return
            port = (packet.get("decoded") or {}).get("portnum")
            if port in NEWER_TAK and packet.get("channel", 0) == self.ch:
                self.note_newer(str(packet.get("fromId") or ""), user or {})
            if port in ("ATAK_PLUGIN", "TEXT_MESSAGE_APP"):
                # Metadata only, never content: shows where an EUD's traffic
                # lands when it is not on the relayed channel.
                log(
                    "ignored",
                    frm=packet.get("fromId"),
                    channel=packet.get("channel", 0),
                    port=port,
                    pki=bool(packet.get("pkiEncrypted")),
                    to=packet.get("toId"),
                )

        self.radio_opened = time.monotonic()
        # pypubsub holds listeners by weak reference: without this attribute the
        # closure is collected when radio_up returns and nothing is ever received.
        self.on_rx = on_rx
        pub.subscribe(self.on_rx, "meshtastic.receive")
        self.on_lost = radio_lost
        pub.subscribe(self.on_lost, "meshtastic.connection.lost")
        log(
            "radio",
            node=self.me,
            channel=self.ch,
            hop_limit=self.iface.localNode.localConfig.lora.hop_limit,
            lora_format=self.a.lora_format,
            rooms=sorted(self.a.room),
        )

    def forwarder_in(self, f: ForwarderIn) -> LoraIn | None:
        """Reassemble one port 257 packet; acknowledge a finished transfer."""
        got = self.forwarder.add(f.payload, f.node, time.monotonic())
        if got.reply is not None:
            # The sender retries up to three times without this
            # (FountainChunkManager.sendTransfer, GenericCoTHandler). It may take
            # the reserve, but waits like everything else (BB-121).
            self.to_radio(
                time.monotonic(),
                got.reply,
                leave=0,
                destinationId=f.node,
                portNum=atak_forwarder.PORT,
                channelIndex=self.ch,
                wantAck=False,
            )
        if got.xml is None:
            if got.reason not in ("waiting for more blocks", "an ack"):
                log("lora refused", frm=f.node, reason=got.reason)
            return None
        return LoraIn("cot", f.node, f.callsign, cot=got.xml)

    async def forwarder_send(self) -> None:
        """Send queued port 257 packets, spaced for airtime."""
        while True:
            item = await self.forwarder_out.get()
            while not self.radio_room(time.monotonic(), RANK_LEAVES[item[0]]):
                await asyncio.sleep(RADIO_POLL_S)
                # An emergency may have come in behind the pin that waits here.
                self.forwarder_out.put_nowait(item)
                item = self.forwarder_out.get_nowait()
            rank, _, packet = item
            self.radio_sent = time.monotonic()
            self.iface.sendData(
                packet,
                destinationId="^all",
                portNum=atak_forwarder.PORT,
                channelIndex=self.ch,
                wantAck=False,
                priority=RANK_PRIORITY[rank],
            )
            await asyncio.sleep(FORWARDER_GAP_S)

    def radio_room(self, now: float, leave: int = RADIO_RESERVE) -> bool:
        """Whether a packet can go now, leaving some places free and not blocking.

        An emergency leaves none, chat and positions the reserve, and pins more.
        Nothing goes while the radio's thread still holds a packet (BB-121).
        """
        ready = getattr(self.iface, "ready", None)
        if callable(ready) and not ready():
            return False
        status = getattr(self.iface, "queueStatus", None)
        if status is None:
            return True  # not reported yet; sendData() does not wait either
        if status.free > leave:
            return True
        # Pins never take the reserve; at it, only the rest may ask the radio again.
        spare = RADIO_RESERVE if leave > RADIO_RESERVE else 0
        wait = RADIO_RETRY_S if status.free > 1 else LAST_PLACE_S
        return status.free > spare and now - self.radio_sent >= wait

    def to_radio(
        self,
        now: float,
        payload: bytes,
        leave: int = RADIO_RESERVE,
        **kw: Any,  # noqa: ANN401
    ) -> None:
        """Send a packet, or hold it while the radio has no room.

        ``leave`` is how many places in the radio it leaves free: the heartbeat and
        acknowledgements may take the reserve, which is kept for them.
        """
        if leave != RADIO_RESERVE:
            kw[LEAVE] = leave
        if len(self.for_radio) >= QUEUE_MAX:
            least = min(self.for_radio, key=urgency)
            self.for_radio.remove(least)
            self.stats["overflow"] += 1
            log("lora dropped (queue full)", depth=QUEUE_MAX)
        self.for_radio.append((now, payload, kw))
        self.send_held(now)

    def send_held(self, now: float) -> None:
        """Send what the radio has room for, chat first; drop what is too old."""
        kept = [
            h
            for h in self.for_radio
            if now - h[0] < QUEUE_AGE_S or urgency(h) >= PRIORITY_MEDEVAC
        ]
        gone = len(self.for_radio) - len(kept)
        if gone:
            self.stats["expired"] += gone
            log("lora dropped (held too long)", count=gone, limit_s=QUEUE_AGE_S)
        self.for_radio = kept
        again = getattr(self.iface, "take_refused", None)
        for payload, kw, tries in again() if callable(again) else ():
            # The most urgent may take the reserve, as when it first went.
            urgent = int(kw.get("priority", PRIORITY_ANSWER)) >= PRIORITY_ANSWER
            held = {**kw, TRIES: tries} | ({LEAVE: 0} if urgent else {})
            self.for_radio.append((now, payload, held))
            log("lora sent again (radio full)", tries=tries)
        while True:
            # The oldest of the most urgent that has room: the heartbeat and
            # acknowledgements may take the reserve, so they pass a chat that waits.
            first = next(
                (
                    h
                    for h in sorted(self.for_radio, key=urgency, reverse=True)
                    if self.radio_room(now, h[2].get(LEAVE, RADIO_RESERVE))
                ),
                None,
            )
            if first is None:
                return
            self.for_radio.remove(first)
            self.radio_sent = now
            kw = {k: v for k, v in first[2].items() if k not in (LEAVE, TRIES)}
            tries = first[2].get(TRIES)
            if tries is None:
                self.iface.sendData(first[1], **kw)
            else:
                self.iface.sendData(first[1], tries=tries, **kw)

    async def radio_send(self) -> None:
        """Keep sending held packets as the radio makes room."""
        while True:
            await asyncio.sleep(RADIO_POLL_S)
            now = time.monotonic()
            self.send_held(now)
            if self.relaying():
                for alert in self.tr.alerts.ready(now):
                    self.lora_send(alert)
                for request in self.tr.medevacs.ready(now):
                    self.lora_send(request)
                for pin in self.tr.waiting_pins(now):
                    self.lora_send(pin)

    def lora_send(self, out: LoraOut) -> None:
        """Put one LoraOut on the air, if its encoded payload fits."""
        if out.kind == "cot":
            packets = atak_forwarder.outbound(
                out.cot, lambda: random.getrandbits(24), out.apps
            )
            if out.urgent:
                self.drop_older_alert(out.uid)
                self.alert_packets[out.uid] = set(packets)
            for packet in packets:
                place = (out.rank, next(self.forwarder_count))
                self.forwarder_out.put_nowait((*place, packet))
            self.stats["to_lora"] += 1
            kind = ("emergency", "medevac", "cot")[out.rank]
            log("tak->lora", kind=kind, uid=out.uid, packets=len(packets))
            return
        payload, port = encode(out, self.a.uid)
        if len(payload) > USABLE_BYTES:
            # The framing constants are a pre-check on chat only; this is the
            # check that holds for every kind, positions included.
            self.stats["refused"] += 1
            reason = f"encoded payload is {len(payload)} bytes"
            log("refused", kind=out.kind, reason=reason)
            return
        self.to_radio(
            time.monotonic(),
            payload,
            destinationId=out.dest,
            portNum=port,
            channelIndex=self.ch,
            wantAck=out.dest != "^all",
            priority=priority_of(out),
        )
        self.stats["to_lora"] += 1
        # An answer to an emergency says so, for the validation test's count
        # (VALIDATION-TEST.md V-17, BB-171): its kind and sender are a chat's.
        marks = {"answer": True} if out.answer else {}
        log(
            "tak->lora",
            kind=out.kind,
            sender=out.callsign,
            to=out.to,
            dest=out.dest,
            **marks,
        )

    def drop_older_alert(self, uid: str) -> None:
        """Take what still waits of this emergency's older state off the queue."""
        old = self.alert_packets.pop(uid, set())
        waiting = []
        while not self.forwarder_out.empty():
            waiting.append(self.forwarder_out.get_nowait())
        for item in waiting:
            if item[0] != 0 or item[2] not in old:
                self.forwarder_out.put_nowait(item)

    async def tak_send(self, data: bytes, hold: bool = True) -> None:
        """Send to the server, or hold it while disconnected."""
        if self.writer is not None:
            try:
                self.writer.write(data)
                await self.writer.drain()
                return
            except OSError as e:
                log("tak send error", err=str(e)[:120])
        if not hold:
            return
        now = time.monotonic()
        self.drop_expired(now)
        if len(self.pending) >= QUEUE_MAX:
            self.pending.pop(0)
            self.stats["overflow"] += 1
            log("tak dropped (queue full)", depth=QUEUE_MAX)
        self.pending.append((now, data))
        log("tak held (disconnected)", depth=len(self.pending))

    def drop_expired(self, now: float) -> None:
        """Drop held items that waited too long, and say how many."""
        kept = [(t, d) for t, d in self.pending if now - t < QUEUE_AGE_S]
        gone = len(self.pending) - len(kept)
        if gone:
            self.stats["expired"] += gone
            log("tak dropped (held too long)", count=gone, limit_s=QUEUE_AGE_S)
        self.pending = kept

    def take(self, xml: bytes, source: str) -> None:
        """Relay one TAK event to LoRa; a bad one costs only itself."""
        self.load_refused()
        try:
            items = self.apply(self.tr.from_tak(xml, time.monotonic()), source)
        except BAD_MESSAGE as e:
            self.stats["refused"] += 1
            log("bad message dropped", source=source, err=repr(e)[:120])
            return
        for item in items:
            self.notices.put_nowait(item)

    async def send_notices(self) -> None:
        """Deliver this gateway's own notices to senders on this side."""
        while True:
            out = await self.notices.get()
            if self.multicast:
                await self.to_phones(out)
            else:
                await self.tak_send(out.xml, hold=False)

    def announce(self) -> bytes:
        """Return this gateway's own SA, for the server only.

        It makes the server take this for a client. Everyone else saw a person at
        0, 0, named like the gateway (2026-12-29). OpenTAKServer 1.8.4 sends an event
        for its own sender's uid to nobody (cot_parser.route_cot).
        """
        ev = parse_cot(
            build_pli(self.a.callsign, self.a.uid, (0.0, 0.0, 0.0), "LoRa gateway")
        )
        marti = ET.SubElement(ev.find("detail"), "marti")
        ET.SubElement(marti, "dest", {"uid": self.a.uid})
        return cot_bytes(ev)

    def apply(self, actions: list[Action], source: str) -> list[TakOut]:
        """Carry out LoRa-side actions now; return TAK-side items to send."""
        to_tak = []
        for act in actions:
            if isinstance(act, Refused):
                self.stats["refused"] += 1
                log("refused", source=source, reason=act.reason)
            elif isinstance(act, LoraOut):
                self.lora_send(act)
            else:
                to_tak.append(act)
        return to_tak

    async def pump_lora(self, inbox: asyncio.Queue) -> None:
        """Forward accepted LoRa messages to the server."""
        while True:
            m: LoraIn | ForwarderIn = await inbox.get()
            self.count_sender(m, time.monotonic())
            self.load_refused()
            if m.node in self.tr.refused_nodes:
                self.stats["refused"] += 1
                continue  # not reassembled, not acknowledged
            if not self.relaying():
                self.stats["standby_dropped"] += 1
                if isinstance(m, LoraIn) and m.direct:
                    now = time.monotonic()
                    told = self.tr.notice(m.node, remote_users.STANDBY, now)
                    self.apply([told], "lora")
                continue
            if isinstance(m, ForwarderIn):
                got = self.forwarder_in(m)
                if got is None:
                    continue
                m = got
            try:
                items = self.apply(self.tr.from_lora(m), "lora")
            except BAD_MESSAGE as e:
                self.stats["refused"] += 1
                log("bad message dropped", source="lora", err=repr(e)[:120])
                continue
            for out in items:
                # The sender as the server sees it, after any attribution.
                sender = out.callsign or m.callsign
                log("lora->tak", kind=m.kind, sender=sender, to=m.to)
                self.stats["to_tak"] += 1
                if self.multicast:
                    await self.to_phones(out)
                elif not (out.via and await self.proxy_send(out)):
                    await self.tak_send(out.xml)

    def count_sender(self, m: LoraIn | ForwarderIn, now: float) -> None:
        """Count one packet heard on the channel against the radio that sent it.

        A refused radio counts too: refusing it stops the relaying, not its radio.
        The name is the callsign its TAK app sends; a pin's part has only the radio's.
        """
        is_tak = isinstance(m, LoraIn) and m.kind in ("pli", "chat")
        position = isinstance(m, LoraIn) and m.kind == "pli"
        self.tr.senders.note(m.node, m.callsign if is_tak else "", position, now)

    def filling(self, now: float) -> dict[str, lora_load.Sender]:
        """Return the people who fill the channel, by radio.

        A radio that carries several people's traffic is another MULE's: its own
        gateway already shares the air out among them (pli_every).
        """
        use = self.tr.load.percent(now)
        return {
            s.node: s
            for s in self.tr.senders.filling(now, use)
            if not self.tr.node_seen.get(s.node, ("", "", 0.0, False))[3]
        }

    # ---- per-remote-EUD sessions -------------------------------------------

    def proxy_sa(self, p: Proxy) -> bytes:
        """Return the SA a proxy session announces for its EUD.

        It repeats the last position heard, so it carries that position's time.
        Sent as new each minute, it showed a radio silent for 13 minutes as
        current (BB-114, 2026-12-29).
        """
        if p.point is None or p.heard is None:
            return build_pli(p.callsign, p.uid, (0.0, 0.0, 0.0), "via LoRa")
        at = time.time() - (time.monotonic() - p.heard)
        seen = time.strftime("%H:%M", time.localtime(at))
        note = f"via LoRa. Position last heard {seen}"
        return build_pli(p.callsign, p.uid, p.point, note, at=at)

    def release_direct(self, xml: bytes) -> None:
        """Let go of a phone that has connected to the server itself.

        The server gives a phone's messages to whichever session reads them, so
        one held here as well took half of them (bench, 2026-12-19, BB-50).
        """
        who = own_position(xml)
        if who is None:
            return
        uid, callsign = who
        now = time.monotonic()
        self.direct = {k: t for k, t in self.direct.items() if now - t < DIRECT_S}
        for name in who:
            if name:
                remember(self.direct, name, now)
        self.tr.mesh_eud.pop(uid, None)  # no longer an echo of this gateway
        for p in self.proxies.values():
            # A remote EUD that carried its own uid is that uid; only a minted
            # one, which has nothing else, is matched by name (bug hunt).
            same = p.uid == uid or (is_minted(p.uid) and p.callsign == callsign)
            if p.released or not same:
                continue
            p.released = True
            log("proxy released: the phone is connected", uid=p.uid)
            if p.writer is not None:
                p.writer.close()  # ends the session's read

    def connected_itself(self, out: TakOut) -> bool:
        """Whether the phone a LoRa message names was just heard directly.

        By name only for a minted uid, as in release_direct.
        """
        now = time.monotonic()
        names = (out.via, out.callsign) if is_minted(out.via) else (out.via,)
        return any(now - self.direct.get(name, -DIRECT_S) < DIRECT_S for name in names)

    async def proxy_send(self, out: TakOut) -> bool:
        """Send on the remote EUD's own session; False means use the main one."""
        if self.connected_itself(out):
            return False
        p = self.proxies.get(out.via)
        if p is None:
            node = self.tr.mesh_eud.get(out.via, ("", ""))[0]
            same_node = sum(1 for q in self.proxies.values() if q.node == node)
            if len(self.proxies) >= PROXY_TOTAL or same_node >= PROXY_PER_NODE:
                log("proxy cap reached", uid=out.via)
                self.stats["proxy_fallback"] += 1
                return False
            p = Proxy(out.via, node, out.callsign, out.point)
            self.proxies[p.uid] = p
            p.task = asyncio.create_task(self.proxy_loop(p))
            self.stats["proxies"] += 1
            log("proxy open", uid=p.uid, callsign=p.callsign)
        if out.point is not None:
            p.point, p.heard = out.point, time.monotonic()
        p.last_used = time.monotonic()
        try:
            await asyncio.wait_for(p.ready.wait(), 10)
        except TimeoutError:
            self.stats["proxy_fallback"] += 1
            log("proxy not ready; sent on the gateway session", uid=p.uid)
            return False
        try:
            p.writer.write(out.xml)
            await p.writer.drain()
        except (OSError, AttributeError):
            self.stats["proxy_fallback"] += 1
            return False
        return True

    async def proxy_loop(self, p: Proxy) -> None:
        """Hold one remote EUD's session open, reconnecting, until it goes idle."""
        failures = 0
        while not p.released and time.monotonic() - p.last_used < PROXY_IDLE_S:
            failures += 1
            try:
                reader, p.writer = await self.connect()
                failures = 1  # connected: the next wait starts over
                lose_silent_server(p.writer)
                p.writer.write(self.proxy_sa(p))
                await p.writer.drain()
                p.ready.set()
                log("proxy connected", uid=p.uid)
                last_sa = time.monotonic()
                while not p.released and time.monotonic() - p.last_used < PROXY_IDLE_S:
                    if time.monotonic() - last_sa >= PROXY_SA_REFRESH_S:
                        # On a timer, not on a quiet read: a busy server never
                        # goes quiet, and the server must keep the contact.
                        p.writer.write(self.proxy_sa(p))
                        await p.writer.drain()
                        last_sa = time.monotonic()
                    wait = max(1.0, PROXY_SA_REFRESH_S - (time.monotonic() - last_sa))
                    try:
                        frame = await asyncio.wait_for(read_frame(reader), wait)
                    except TimeoutError:
                        continue
                    if frame is None:
                        self.too_long("proxy")
                        continue
                    start = frame.find(b"<event")
                    if start >= 0:
                        self.take(frame[start:], "proxy")
            except (
                OSError,
                ConnectionError,
                asyncio.IncompleteReadError,
                asyncio.LimitOverrunError,
            ) as e:
                log("proxy disconnected", uid=p.uid, err=str(e)[:80])
            p.ready.clear()
            if p.writer is not None:
                p.writer.close()
            p.writer = None
            await asyncio.sleep(reconnect_delay(failures))
        self.proxies.pop(p.uid, None)
        log("proxy closed" if p.released else "proxy closed (idle)", uid=p.uid)

    async def connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Open the TLS stream with PyTAK (FML-ADR-033)."""
        import pytak

        cp = configparser.ConfigParser()
        cp["gw"] = {
            "COT_URL": f"tls://{self.a.host}:{self.a.port}",
            "PYTAK_TLS_CLIENT_CERT": self.a.cert,
            "PYTAK_TLS_CLIENT_KEY": self.a.key,
            "PYTAK_TLS_CLIENT_CAFILE": self.a.ca,
            "PYTAK_TLS_DONT_CHECK_HOSTNAME": "1" if self.a.no_hostname_check else "",
        }
        return await pytak.protocol_factory(cp["gw"])

    async def session(self) -> None:
        """One server session: announce, flush held items, then read until loss."""
        reader, writer = await self.connect()
        lose_silent_server(writer)
        self.writer = writer
        self.stats["connects"] += 1
        log("tak connected", host=self.a.host)
        await self.tak_send(self.announce(), hold=False)
        self.drop_expired(time.monotonic())
        held, self.pending = self.pending, []
        for _t, data in held:
            self.stats["flushed"] += 1
            await self.tak_send(data)
        while True:
            try:
                frame = await read_frame(reader)
            except asyncio.IncompleteReadError:
                raise ConnectionError("server closed") from None
            if frame is None:
                self.too_long("tak")
                continue
            start = frame.find(b"<event")
            if start >= 0:
                self.release_direct(frame[start:])
                self.note_clock(frame[start:], time.time())
                self.note_fix(frame[start:], time.monotonic())
            if start >= 0 and self.relaying():
                self.take(frame[start:], "tak")

    def too_long(self, source: str) -> None:
        """Count and log an event dropped for being over the read limit."""
        self.stats["refused"] += 1
        log("bad message dropped", source=source, err="event over the read limit")

    async def keepalive(self) -> None:
        """Re-send this gateway's SA every 30 s (server mode only)."""
        while not self.multicast:
            await asyncio.sleep(30)
            await self.tak_send(self.announce(), hold=False)

    # ---- multicast mode: no TAK server behind this gateway -----------------

    def multicast_send(self, xml: bytes) -> None:
        """Send one CoT event to the ATAK multicast group it belongs on."""
        group = multicast_group_for(xml)
        try:
            self.mc[group].sendto(xml, group)
        except (OSError, KeyError) as e:
            log("multicast send error", group=group[0], err=str(e)[:80])

    async def multicast_session(self) -> None:
        """Read ATAK's SA and chat multicast and relay it, while relaying."""
        loop = asyncio.get_running_loop()
        for group in (SA_GROUP, CHAT_GROUP):
            self.mc[group] = multicast_socket(group, self.a.multicast_if)
        log("multicast joined", iface=self.a.multicast_if)
        server = await asyncio.start_server(
            self.on_direct, self.a.multicast_if, DIRECT_PORT
        )
        log("direct port open", port=DIRECT_PORT)

        async def read(group: tuple[str, int]) -> None:
            sock = self.mc[group]
            while True:
                self.on_multicast(await loop.sock_recv(sock, 65535))

        async with server:
            await asyncio.gather(read(SA_GROUP), read(CHAT_GROUP))

    async def to_phones(self, out: TakOut) -> None:
        """Give one item to this node's phones.

        A direct message goes to its recipient's own direct endpoint, so the
        other phones on the Wi-Fi never receive it; only if the recipient named
        none, or it does not answer, does it go to the chat group.
        """
        direct = self.tr.endpoints.get(out.to_uid) if out.to_uid else None
        if direct is not None:
            if await self.direct_send(direct, out.xml):
                self.stats["direct_out"] += 1
                return
            log("direct send failed", to=out.to_uid)
        if out.to_uid:
            self.stats["direct_fallback"] += 1
        self.multicast_send(out.xml)

    async def direct_send(self, direct: tuple[str, int], xml: bytes) -> bool:
        """Send one CoT event to a phone's direct port; False if it fails."""
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(*direct), PROBE_TIMEOUT_S
            )
        except (OSError, TimeoutError):
            return False
        try:
            writer.write(xml)
            await asyncio.wait_for(writer.drain(), PROBE_TIMEOUT_S)
            return True
        except (OSError, TimeoutError):
            return False
        finally:
            writer.close()

    async def on_direct(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Read the CoT a phone sends this gateway's direct port and relay it.

        This is where a phone on this node sends a direct message to a contact
        behind the other node, because the gateway gave that contact this
        endpoint (Translator.own_endpoint).
        """
        if self.direct_open >= DIRECT_CONNECTIONS_MAX:
            writer.close()
            return
        self.direct_open += 1
        data = b""
        try:
            while len(data) < DIRECT_READ_MAX:
                chunk = await asyncio.wait_for(
                    reader.read(DIRECT_READ_MAX - len(data)), DIRECT_TIMEOUT_S
                )
                if not chunk:
                    break
                data += chunk
        except (OSError, TimeoutError):
            pass
        finally:
            self.direct_open -= 1
            writer.close()
        for event in EVENT_RE.findall(data):
            self.stats["direct_in"] += 1
            self.from_phone(event, "direct")

    def on_multicast(self, data: bytes) -> None:
        """Relay one multicast datagram from a phone to LoRa, while relaying."""
        self.from_phone(data, "multicast")

    def from_phone(self, data: bytes, source: str) -> None:
        """Relay one CoT event from a phone on this node to LoRa, while relaying."""
        if data[:1] == TAK_PROTO_MAGIC:
            # TAK protocol version 1 (protobuf) on the mesh. Only XML (version
            # 0) is decoded here; counted so an owner test can see whether the
            # phones send it.
            self.stats["multicast_protobuf"] += 1
            return
        start = data.find(b"<event")
        if start < 0:
            return
        who = own_position(data[start:])
        if who is not None:
            # The phone is here. A LoRa radio that sent under its uid first no
            # longer speaks for it, and its own traffic is no echo (bug hunt; a
            # server-mode gateway does the same in release_direct).
            self.tr.mesh_eud.pop(who[0], None)
        if not self.relaying():
            self.stats["standby_dropped"] += 1
            return
        self.take(data[start:], source)

    async def probe(self) -> None:
        """Probe the authority and switch between standby and relaying."""
        host, port = self.a.standby_while_reachable.rsplit(":", 1)
        while True:
            try:
                _, writer = await asyncio.wait_for(
                    asyncio.open_connection(host, int(port)), PROBE_TIMEOUT_S
                )
                writer.close()
                reachable = True
            except (OSError, TimeoutError):
                reachable = False
            was = self.failover.active
            if self.failover.observe(reachable) != was:
                log("failover", relaying=self.failover.active, authority=host)
            await asyncio.sleep(PROBE_INTERVAL_S)

    def load_refused(self) -> None:
        """Read the administrator's choices again: whose pins, and which radios.

        --refused-radios holds one node id a line and is read when it changes.
        """
        flag = getattr(self.a, "pins_iphone_only", None)
        ios = bool(flag) and os.path.exists(flag)
        self.tr.pin_apps = ("ios",) if ios else atak_forwarder.BOTH_APPS
        self.load_teams(time.monotonic())
        path = getattr(self.a, "refused_radios", None)
        if not path:
            return
        try:
            info = os.stat(path)
        except FileNotFoundError:
            # Keep existing refusals until an explicit replacement arrives.
            return
        # B-18: the wizard replaces the file atomically. Two versions can
        # have the same timestamp, including after a standby pull.
        version = info.st_dev, info.st_ino, info.st_mtime_ns
        if version == self.refused_version:
            return
        nodes = set()
        with open(path, encoding="utf-8") as f:
            for line in f:
                word = line.split("#", 1)[0].strip()
                if NODE_ID.fullmatch(word):
                    nodes.add(word)
        self.tr.refused_nodes = frozenset(nodes)
        self.refused_version = version
        log("refused radios", count=len(nodes))

    def load_teams(self, now: float) -> None:
        """Read again whether teams share a marker, and who is on which node (B-48)."""
        path = getattr(self.a, "team_marker", None)
        if not path or now - self.teams_read < TEAMS_READ_S:
            return
        self.teams_read = now
        try:
            text = Path(path).read_text("utf-8")
        except OSError:
            text = ""  # never chosen
        teams = self.tr.teams
        teams.choice = team_marker.read_choice(text)
        if not teams.choice.on:
            return
        if self.multicast:  # cut off from the host: everyone heard is on this node
            here = [u for u in self.tr.heard_here if self.tr.is_here(u, now)]
            name = str(getattr(self.a, "callsign", ""))
            teams.note_near([(self.a.uid, name, here)], now)
            return
        try:
            got = json.loads(Path(self.a.phones_near).read_text("utf-8"))
            teams.note_near(team_marker.near_nodes(got), float(got["mono"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            # Unread, it grows old, and then everyone has their own marker.
            log("teams not read", err=repr(e)[:120])

    def note_newer(self, node: str, user: dict[str, Any]) -> None:
        """Remember a radio whose TAK messages are in the format not read (B-19)."""
        if node and node not in self.newer:
            log("newer tak format, not read", frm=node)
        name = str(user.get("longName") or node)
        remember(self.newer, node, (name, time.monotonic()))

    def write_heard(self, now: float | None = None, wall: float | None = None) -> None:
        """Write the TAK users heard on LoRa recently, for the setup wizard."""
        path = getattr(self.a, "heard", None)
        if not path:
            return
        if wall is None:
            wall = time.time() if now is None else now
        now = time.monotonic() if now is None else now
        rows = [
            {
                "node": node,
                "callsign": cs,
                "uid": uid,
                "last_heard": int(wall - (now - t)),
            }
            for node, (cs, uid, t, _amb) in sorted(self.tr.node_seen.items())
            if now - t < HEARD_WINDOW_S
        ]
        # The radio's thread adds to this table: copy it before walking it.
        newer = {
            node: (name, t)
            for node, (name, t) in list(self.newer.items())
            if node and now - t < HEARD_WINDOW_S
        }
        rows = [r | {"newer": True} if r["node"] in newer else r for r in rows]
        fills = self.filling(now)
        rows = [
            r | fills_row(fills[r["node"]]) if r["node"] in fills else r for r in rows
        ]
        rows += [
            {
                "node": node,
                "callsign": s.name,
                "uid": "",
                "last_heard": int(wall),
                **fills_row(s),
            }
            for node, s in sorted(fills.items())
            if node not in {r["node"] for r in rows}
        ]
        known = {r["node"] for r in rows}
        rows += [
            {
                "node": node,
                "callsign": name,
                "uid": "",
                "last_heard": int(wall - (now - t)),
                "newer": True,
            }
            for node, (name, t) in sorted(newer.items())
            if node not in known
        ]
        tmp = f"{path}.new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        os.replace(tmp, path)

    def write_radio_heard(self) -> None:
        """Record when the radio last heard another radio, for the status page.

        A standby whose radio hears nothing, say for a lost antenna, also hears no
        heartbeat, and could take over from a host that is still running (B-41).
        Monotonic seconds, as heartbeat.json has them: the status page runs on
        the same node and boot.
        """
        path = getattr(self.a, "radio_heard", None)
        if not path or self.radio_opened is None:
            return
        opened, heard = self.radio_opened, self.heard_any
        self._write_json(path, {"opened_monotonic": opened, "heard_monotonic": heard})

    async def watchdog(self) -> None:
        """Tell systemd the event loop still runs; a hang stops the pings.

        Each ping also puts off faulthandler's dump of every thread's stack, so
        an event loop that stands writes where it stands to the journal before
        systemd ends it (BB-121). Quoted from the Python 3.13 documentation,
        faulthandler.dump_traceback_later: "If the function is called twice, the
        new call replaces previous parameters and resets the timeout." and "This
        function is implemented using a watchdog thread."
        """
        ping, dump = watchdog_times(os.environ)
        sd_notify("READY=1")
        while True:
            self.check_radio(time.monotonic())
            sd_notify("WATCHDOG=1")
            if dump is not None:
                faulthandler.dump_traceback_later(dump)
            await asyncio.sleep(ping)

    def check_radio(self, now: float) -> None:
        """End the gateway, naming where, when a radio call has not returned."""
        stuck = getattr(getattr(self, "iface", None), "stuck_s", None)
        if not callable(stuck):
            return
        waited = stuck(now)
        if waited < RADIO_STUCK_S:
            return
        log(
            "radio stuck",
            waited_s=round(waited),
            where=self.iface.where()[-6:],
            exit=RADIO_STUCK_EXIT,
        )
        sys.stdout.flush()
        getattr(self, "exit", os._exit)(RADIO_STUCK_EXIT)

    async def report(self) -> None:
        """Log counters and refresh the heard list every 60 s."""
        while True:
            await asyncio.sleep(60)
            every = round(self.tr.pli_every(time.monotonic()))
            now = time.monotonic()
            use, level = self.tr.load.percent(now), self.tr.busy(now)
            known = None if use is None else round(use, 1)
            log(
                "stats",
                **self.stats,
                position_every_s=every,
                channel_use=known,
                cut_back=level,
            )
            try:
                self.write_heard()
            except OSError as e:
                log("heard list not written", err=str(e)[:120])
            self.write_radio_heard()

    def heartbeat_setup(self, channels: list[tuple[int, int, str]]) -> None:
        """Find the nodes' channel and read the key; without both, no heartbeat.

        ``channels`` is (index, role, name) per slot; role 0 is DISABLED. With
        no nodes' channel or no key, the host sends no heartbeat and the
        standby accepts none, so it never takes over by itself (B-26).
        """
        self.nodes_ch: int | None = None
        self.hb_key = b""
        self.hb_seen: dict[str, int] = {}
        name = getattr(self.a, "nodes_channel", None)
        key_file = getattr(self.a, "heartbeat_key_file", None)
        if not (name and key_file):
            return
        found = [i for i, role, n in channels if role and n == name and i != self.ch]
        try:
            secret = base64.b64decode(Path(key_file).read_text().strip(), validate=True)
        except (OSError, ValueError) as e:
            log("heartbeat off: no key", err=str(e)[:120])
            return
        if len(found) != 1 or len(secret) < 32:
            log("heartbeat off", nodes_channel=name, found=len(found))
            return
        self.nodes_ch, self.hb_key = found[0], heartbeat_key(secret)
        try:
            seen = json.loads(Path(self.a.heartbeat_seen).read_text())
            # A floor set before HEARTBEAT_AHEAD_S existed may be far ahead.
            cap = ahead_floor(time.time())
            self.hb_seen = {str(k): min(int(v), cap) for k, v in seen.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            self.hb_seen = {}

    def accept_heartbeat(self, packet: dict[str, Any]) -> dict[str, Any] | None:
        """Return another node's heartbeat if it is genuine and new, else None."""
        if getattr(self, "nodes_ch", None) is None or packet.get("fromId") == self.me:
            return None
        hb = read_heartbeat(packet, self.nodes_ch, self.hb_key, self.hb_seen)
        if hb is not None:
            self._write_json(getattr(self.a, "heartbeat_seen", None), self.hb_seen)
        return hb

    def next_heartbeat_seq(self) -> int:
        """Return a counter that only grows, across restarts and a wrong clock.

        Kept in --heartbeat-seq and written before the heartbeat goes out. The
        clock is a floor only, so a node whose file was lost still sends
        counters above the ones it sent before, once its clock is right.
        """
        path = getattr(self.a, "heartbeat_seq", None)
        try:
            last = int(Path(path).read_text().strip()) if path else 0
        except (OSError, ValueError):
            last = 0
        seq = max(last + 1, int(time.time()))
        self._write_json(path, seq)
        return seq

    @staticmethod
    def _write_json(path: str | None, value: object) -> None:
        if not path:
            return
        out = Path(path)
        tmp = out.with_suffix(".new")
        try:
            tmp.write_text(json.dumps(value) + "\n")
            os.replace(tmp, out)
        except OSError as e:
            log("heartbeat state not written", err=str(e)[:120])

    def note_clock(self, xml: bytes, now: float) -> None:
        """Record a phone's clock offset and write them now and then."""
        path = getattr(self.a, "clock_samples", None)
        if not path:
            return
        sample = clock_sample(xml, now)
        if sample is None or not sample[0] or self.tr.is_echo(sample[0]):
            return
        # Time since boot: ftx_clock.py drops readings from before it last set
        # the clock, and "at" moves with the clock.
        offset, mono = round(sample[1], 3), round(time.monotonic(), 1)
        before = self.clock.get(sample[0], {}).get("recent", [])
        remember(
            self.clock,
            sample[0],
            {
                "offset": offset,
                "at": int(now),
                "mono": mono,
                "recent": [*before, [offset, mono]][-CLOCK_RECENT:],
            },
        )
        if abs(now - self.clock_written) >= CLOCK_WRITE_S:
            self.clock_written = now
            self.clock = {
                uid: s for uid, s in self.clock.items() if now - s["at"] < 3600
            }
            self._write_json(path, self.clock)

    def note_fix(self, xml: bytes, mono: float) -> None:
        """Remember where a phone is, for the nodes' own places."""
        if not getattr(self.a, "phones_near", None):
            return
        try:
            fix = phone_fix(xml)
        except ET.ParseError:
            return
        if fix is None or self.tr.is_echo(fix[0]):
            return
        remember(self.fixes, fix[0], (fix[1], fix[2], mono))

    def update_places(self, mono: float, now: float) -> list[bytes]:
        """Place the nodes by the phones near them; return their markers."""
        try:
            got = json.loads(Path(self.a.phones_near).read_text())
            near = got["nodes"] if 0 <= mono - got["mono"] < PHONES_NEAR_S else []
            places = place_nodes(self.places, near, self.fixes, mono, now)
        except (OSError, ValueError, TypeError, KeyError) as e:
            log("nodes not placed", err=repr(e)[:120])
            places = place_nodes(self.places, [], self.fixes, mono, now)
        if places != self.places:
            self.places = places
            self._write_json(getattr(self.a, "node_places", None), places)
        names = {p["name"] for p in places.values() if p["here"]}
        return [
            build_node_place(box, p, names) for box, p in places.items() if "point" in p
        ]

    async def show_nodes(self) -> None:
        """Keep the nodes on the TAK map, and on that of people on radio only."""
        try:
            self.places = json.loads(Path(self.a.node_places).read_text())
        except (OSError, ValueError, TypeError):
            self.places = {}
        while True:
            await asyncio.sleep(PLACES_S)
            markers = self.update_places(time.monotonic(), time.time())
            for xml in markers:
                await self.tak_send(xml, hold=False)
            if self.relaying():
                for pin in self.tr.mule_pins(markers, time.monotonic()):
                    self.lora_send(pin)

    def heard_heartbeat(self, hb: dict[str, Any]) -> None:
        """Record the newest host heartbeat for ftx_failover.py to read."""
        path = getattr(self.a, "heartbeat_file", None)
        if not path:
            return
        out = Path(path)
        tmp = out.with_suffix(".new")
        try:
            tmp.write_text(
                json.dumps({**hb, "heard_monotonic": time.monotonic()}) + "\n"
            )
            os.replace(tmp, out)
        except OSError as e:
            log("heartbeat not recorded", err=str(e)[:120])
        log("heartbeat heard", frm=hb["from"], epoch=hb["epoch"], state=hb["state"])

    def own_epoch(self) -> int:
        """Return this deployment's takeover number as this node knows it."""
        try:
            return int(Path(self.a.epoch_file).read_text().strip())
        except (OSError, ValueError, TypeError, AttributeError):
            return 0

    def send_heartbeat(self, state: str) -> None:
        """Put one host heartbeat on the nodes' channel, if there is one."""
        if getattr(self, "nodes_ch", None) is None:
            return
        self.to_radio(
            time.monotonic(),
            heartbeat_payload(
                self.own_epoch(),
                state,
                self.hb_key,
                self.me,
                self.next_heartbeat_seq(),
                blocked_digest(getattr(self.a, "blocked_map", None)),
            ),
            leave=0,
            destinationId="^all",
            portNum=HEARTBEAT_PORT,
            channelIndex=self.nodes_ch,
            wantAck=False,
        )

    async def heartbeat(self) -> None:
        """As the TAK host: say so on LoRa once a minute (backlog B-26).

        While the handover file exists (ftx_handover.py), send three handover
        heartbeats and then nothing, so the standby takes over at once. When the
        file is gone the handover was called off, and this host is "up" again.
        While --gate-failed-file exists, say nothing: a host whose start-up
        check failed serves nobody, and its standby must hear silence (B-37).
        It does speak while the check runs, which is how an older host that is
        starting at the same time learns that it must step down.
        --address-lost-file does the same for a host that lost its address and
        cannot get it back (BB-104).
        """
        handover = Path(getattr(self.a, "handover_file", None) or "/nonexistent")
        silent = [
            Path(name)
            for name in (
                getattr(self.a, "gate_failed_file", None),
                getattr(self.a, "address_lost_file", None),
            )
            if name
        ]
        said = 0
        while True:
            if handover.exists():
                if said < HANDOVER_REPEATS:
                    self.send_heartbeat("handover")
                    said += 1
                    await asyncio.sleep(HANDOVER_REPEAT_S)
                else:
                    await asyncio.sleep(FAILED_POLL_S)
                continue
            if said:
                log("handover called off")
                said = 0
            if any(file.exists() for file in silent):
                await asyncio.sleep(FAILED_POLL_S)
                continue
            self.send_heartbeat("up")
            await asyncio.sleep(HEARTBEAT_S)

    async def run(self) -> None:
        """Run until killed, reconnecting across authority swaps."""
        # Quoted from the Python 3.13 documentation, faulthandler.enable: "install
        # handlers for the SIGSEGV, SIGFPE, SIGABRT, SIGBUS and SIGILL signals to
        # dump the Python traceback. If all_threads is True, produce tracebacks
        # for every running thread." systemd's watchdog sends SIGABRT, so the
        # journal names the line every thread was on (BB-121).
        faulthandler.enable(all_threads=True)
        loop, inbox = asyncio.get_running_loop(), asyncio.Queue()
        self.radio_up(loop, inbox)
        self.write_radio_heard()
        tasks = [
            self.pump_lora(inbox),
            self.keepalive(),
            self.report(),
            self.forwarder_send(),
            self.radio_send(),
            self.send_notices(),
            self.watchdog(),
        ]
        if getattr(self.a, "standby_while_reachable", None):
            tasks.append(self.probe())
        if getattr(self.a, "heartbeat_send", False):
            tasks.append(self.heartbeat())
        if getattr(self.a, "phones_near", None):
            tasks.append(self.show_nodes())
        self.background = [asyncio.create_task(c) for c in tasks]
        for task in self.background:
            task.add_done_callback(task_ended)
        if self.multicast:
            await self.multicast_session()
            return
        await self.tak_loop()

    async def tak_loop(self) -> None:
        """Keep the server session up, waiting longer after each failed try."""
        failures = 0
        while True:
            connects = self.stats["connects"]
            try:
                await self.session()
            except (OSError, ConnectionError, asyncio.LimitOverrunError) as e:
                log("tak disconnected", err=str(e)[:120])
            if self.writer is not None:
                self.writer.close()
            self.writer = None
            failures = 1 if self.stats["connects"] != connects else failures + 1
            await asyncio.sleep(reconnect_delay(failures))


def main() -> None:
    """Parse arguments and run the gateway."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="tak.field")
    p.add_argument("--port", type=int, default=8089)
    p.add_argument("--cert", help="client certificate (server mode)")
    p.add_argument("--key", help="client key (server mode)")
    p.add_argument("--ca", help="CA certificate (server mode)")
    p.add_argument(
        "--tak",
        choices=["server", "multicast"],
        default="server",
        help="where TAK traffic comes from: a TAK server (default), or ATAK's "
        "standard multicast on the local network, for a node with no server",
    )
    p.add_argument(
        "--multicast-if",
        help="the IPv4 address of the interface to join multicast on",
    )
    p.add_argument(
        "--standby-while-reachable",
        metavar="HOST:PORT",
        help="relay only while this TAK server cannot be reached",
    )
    p.add_argument(
        "--no-hostname-check",
        action="store_true",
        help="for a backend whose certificate does not name tak.field",
    )
    p.add_argument("--dev", default=None)
    p.add_argument("--callsign", default="FML-GW")
    p.add_argument(
        "--node-name",
        help='this node\'s name, as its answer to an emergency gives it ("mule-1")',
    )
    p.add_argument("--uid", default="fml-bench-gw")
    p.add_argument(
        "--room",
        action="append",
        help='relayed room, repeatable (default: "All Chat Rooms")',
    )
    p.add_argument("--lora-format", choices=["tak", "text"], default="tak")
    p.add_argument("--channel", default=CHANNEL, help="relayed channel name")
    p.add_argument(
        "--allow-primary",
        action="store_true",
        help="allow the relayed channel to be the primary, if its key is private",
    )
    p.add_argument(
        "--relay-node-positions",
        action="store_true",
        help="show plain Meshtastic radios' own GPS positions on the TAK map",
    )
    p.add_argument("--pli-interval", type=float, default=60.0)
    p.add_argument(
        "--pli-spacing",
        type=float,
        default=0.0,
        help="seconds of LoRa each person's position gets, so positions slow down as "
        "people join; --pli-interval is then the fastest (0: always that)",
    )
    p.add_argument(
        "--refused-radios",
        help="file of radio node ids (!xxxxxxxx) whose traffic is dropped",
    )
    p.add_argument(
        "--pins-iphone-only",
        help="while this file exists, send pins in the iPhone app's form only, "
        "which carries about twice as many",
    )
    p.add_argument("--heard", help="where to write the TAK users heard on LoRa")
    p.add_argument(
        "--radio-heard",
        help="where to write when the radio last heard another radio (B-41)",
    )
    p.add_argument(
        "--clock-samples",
        help="as the TAK host, where to write the phones' clock offsets "
        "(os/ftx-2027-iec/ftx_clock.py)",
    )
    p.add_argument(
        "--phones-near",
        help="as the TAK host, which phones each node hears, so the map shows "
        "each node at its strongest phone (os/ftx-2027-iec/ftx_where.py)",
    )
    p.add_argument(
        "--team-marker",
        help="the setting for one marker for each node's team over LoRa (B-48)",
    )
    p.add_argument("--node-places", help="where to keep the nodes' last places")
    p.add_argument(
        "--heartbeat-send",
        action="store_true",
        help="as the TAK host, send a heartbeat on LoRa once a minute (B-26)",
    )
    p.add_argument("--heartbeat-file", help="where to record host heartbeats heard")
    p.add_argument(
        "--blocked-map",
        help="as the TAK host, the blocked-users.map whose digest each "
        "heartbeat carries, so the standby can tell its copy is current",
    )
    p.add_argument(
        "--nodes-channel",
        help="the nodes' own channel, which carries the heartbeat (B-26)",
    )
    p.add_argument(
        "--heartbeat-key-file",
        help="file holding the nodes' shared secret, base64 (NODES_KEY)",
    )
    p.add_argument("--heartbeat-seq", help="where to keep the heartbeat counter")
    p.add_argument(
        "--heartbeat-seen", help="where to keep the last counter accepted per radio"
    )
    p.add_argument("--epoch-file", help="the deployment's takeover number")
    p.add_argument("--handover-file", help="if it exists, send handover heartbeats")
    p.add_argument("--gate-failed-file", help="send no heartbeat while this exists")
    p.add_argument("--address-lost-file", help="send no heartbeat while this exists")
    p.add_argument(
        "--note-stop",
        metavar="FILE",
        help="record in FILE why systemd stopped the gateway, then exit "
        "(the unit's ExecStopPost)",
    )
    a = p.parse_args()
    if a.note_stop:
        note_stop(a.note_stop, dict(os.environ), time.time())
        return
    a.room = a.room or [ALL_CHAT]
    if a.tak == "server" and not (a.cert and a.key and a.ca):
        p.error("server mode needs --cert, --key and --ca")
    if a.tak == "multicast" and not a.multicast_if:
        p.error("multicast mode needs --multicast-if")
    asyncio.run(Gateway(a).run())


if __name__ == "__main__":
    main()
