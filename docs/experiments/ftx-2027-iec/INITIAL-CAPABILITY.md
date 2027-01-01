# FTX 2027 initial capability: requirements, architecture and deviations

**Status:** experimental, `SIMULATED` where exercised at all. Written
2026-12-13 for the late-January 2027 winter field exercise, on the Program
Owner's direction of the same date ("Simplify implementation, not capability").
This document records what the prototype is, where it departs from the
production architecture, and the upstream facts it depends on. It changes no
ADR, trade or CONOPS text.

## 1. Requirements and how each is met

| # | Owner requirement | How the prototype meets it | Evidence today |
| --- | --- | --- | --- |
| R1 | Two initial Raspberry Pi infrastructure nodes | One **authority** node (OpenTAKServer, maps, gateway) and one or more **access** nodes, installed by `os/ftx-2027-iec/install.sh` on Debian 13 or Raspberry Pi OS (trixie) | Lab install on x86 only |
| R2 | Wi-Fi HaLow IP connectivity | The Heltec HT-HC01P HAT already owned on each Pi (Morse Micro MM6108), on Morse's patched kernel installed beside the stock one; the nodes link by 802.11s with batman-adv on top (`bat0`, bridged with the access point) (Program Owner, 2026-12-14: no HaLowLink 2; 2026-12-15: batman-adv) | Kernel and driver bundle builds in the lab; nothing run on a Pi or a card (owner test O-15). At boot from the setup page: built and `SIMULATED` with a Wi-Fi mesh standing in, once the region profile permits HaLow (B-13) |
| R3 | Conventional Wi-Fi for Android and iOS | `hostapd` on the Pi's onboard radio, bridged with the batman-adv mesh interface into one LAN; channel and country from `regions/us-915/profile.yml` | Rendered and unit-tested; not run on a Pi |
| R4 | Independent Meshtastic interoperability | (a) the bench LoRa gateway (`test/bench/fml-lora-gw.py`) as an OpenTAKServer client on the authority's USB radio, and on an access node's radio as a standby LoRa fallback (section 5); (b) phones may also use the Meshtastic apps' own built-in TAK servers with no MULE at all | Gateway: unit tests plus an independent end to end run on simulated `meshtasticd`; phone path: source-read only |
| R5 | OpenTAKServer hosting and administration | OpenTAKServer 1.8.4 from PyPI, pinned, with its web UI, behind nginx; four upstream processes minus the unauthenticated one | Lab: 24 of 24 end to end checks |
| R6 | ATAK and iTAK as primary interfaces | Enrollment over 8446 and mutual-TLS CoT on 8089, the flow ATAK and iTAK use | Lab, synthetic clients; real phones not yet |
| R7 | Position and text exchange | GeoChat to All Chat Rooms and direct messages; position (PLI) | Lab: chat and position relayed between two enrolled clients |
| R8 | GPS-equipped standalone Meshtastic devices | The gateway's `--relay-node-positions` turns a radio's own position report into a TAK marker labelled as a radio fix | Unit tests; simulated radio run (verification record) |
| R9 | Local maps and downloadable offline imagery | Martin 2.1.0 serves per-map MBTiles as `z/x/y` behind nginx; the same files download for offline import; `tools/ftx-mbtiles.py` builds them from USGS public-domain services | Lab: tiles byte-identical to the store |
| R10 | Authorized offline enrollment through a local AP | WPA3 access point where the radio can, else WPA2 (B-75), plus a per-person OpenTAKServer account; enrollment by username and password or QR token | Lab: enrollment works and a wrong password is refused |
| R11 | Automatic startup | systemd units for every service, enabled by the installer, `Restart=on-failure` | Units rendered; never booted under systemd (the lab has no systemd as PID 1) |
| R12 | Reproducible installation | One installer, pinned versions and SHA-256 checks, idempotent (run seven times in the lab) | Lab |
| R13 | Additional authorized Pi nodes | A new node is a new `nodes/<name>.yml` and credentials scoped to its role. Only the standby receives replica access through the wizard. DHCP ranges, names and time are derived per node | Renderer tests for nine nodes |
| R14 | No internet | No internet needed in the field: no upstream DNS, no internet map sources while serving; OpenTAKServer plugin and map-source downloads turned off. Before the exercise a node with internet over a USB tether or adapter pulls its maps over it, for itself only (section 3) | Lab ran with the node isolated on its own bridge |

## 2. Experimental architecture

```text
   Phones (ATAK, iTAK)           Phones (ATAK, iTAK)        Meshtastic radios
        | Wi-Fi                        | Wi-Fi                 (phones' own, trackers)
   +----+----------------+       +-----+--------------+              ^
   | Node A: authority   |       | Node B: access     |              | LoRa 915 MHz
   |  hostapd  br0+bat0  |       |  hostapd  br0+bat0 |              |
   |  dnsmasq  chrony    |       |  dnsmasq  chrony   |       +------+------+
   |  OpenTAKServer      |       |  Martin + maps     |       | USB radio   |
   |  Martin + maps      |       |  status page       |       | on node A   |
   |  LoRa gateway ------+-------+--------------------+------>| (gateway)   |
   |  status page        |       |                    |       +-------------+
   +----+----------------+       +-----+--------------+
        | wlan1                        | wlan1
   [HaLow HAT]  ~~ HaLow mesh under batman-adv ~~  [HaLow HAT]
   [Alfa USB]   ~~ Wi-Fi mesh under batman-adv ~~  [Alfa USB]
   [LoRa USB]   ~~ separate non-IP fallback    ~~  [LoRa USB]
```

- **One layer 2 segment.** Each node bridges its access point and
  `bat0` in `br0`. HaLow and Alfa are separate mesh members. The
  provisioning cable also joins through the mesh (`FML-ADR-056`).
  Remove the cable for radio acceptance. All nodes share the deployment
  prefix and issue addresses from disjoint pools.
- **One authority.** Node A hosts OpenTAKServer initially. Node B is
  the designated standby for B-26. Test takeover, credential continuity
  and return of the original host in O-22. Both nodes serve local maps,
  names, participant access and status.
- **Time.** Node A is the deployment's clock (chrony, local stratum); the others
  follow it. Its own time comes from network time, else the administrator's
  phone on the setup page, else three TAK phones that agree, or one or two that
  show it behind after a start (`ftx_clock.py`; Program Owner, 2026-12-18 and
  2026-12-22, no RTC module).
- **LoRa.** Both nodes have radios. The access gateway stays on
  standby while the authority is reachable over IP. Section 5 describes
  the limited fallback when both IP paths fail.
- **What runs where** is decided by `ftx_render.py` from three inputs kept apart:
  common software, the shared deployment file, and each node's identity and
  secrets.

### Participant devices and inter-node paths

A phone joins a node over Wi-Fi. The mesh selects an inter-node path.
LoRa carries what the gateway relays, or what a participant's own
radio and Meshtastic app carry. Nothing moves a phone from one to the other.
A participant who walks out of Wi-Fi range keeps the downloaded maps and, with
a paired radio, Meshtastic chat and positions; OpenTAKServer then shows that
person's position from LoRa only if their radio reports it.

## 3. Departures from the production architecture

Each row is a recorded experimental deviation, made on the Program Owner's
2026-12-13 direction. None supersedes the production decision.

| Production decision | Experimental implementation | Why, and what it costs |
| --- | --- | --- |
| `FML-ADR-079`, `FML-ADR-081`, `FML-ADR-088`: mkosi-built, reproducible Debian image | Stock Debian 13 or Raspberry Pi OS plus `install.sh` with pinned versions | The image pipeline is not finished. Cost: the base OS is not byte-reproducible; drift between nodes is possible. |
| `FML-ADR-029`: rootless Podman Quadlets, digest-pinned images | Native processes under systemd: OpenTAKServer in a virtualenv as user `ots`, Martin as a SHA-256-checked binary with `DynamicUser` | OpenTAKServer's published containers float on `:master`. Cost: weaker isolation than rootless containers. |
| `FML-ADR-035`, `FML-ADR-046`, `FML-ADR-049`: service controller, status aggregator, service authority registry | One predefined authority; systemd `Restart=on-failure`; a 30 s status page | Their trades are open. Cost: no failover of the TAK service. |
| `TBR-HA-01` open: production units carry no `Restart=` | Units restart on failure. On the Program Owner's 2026-12-14 direction (backlog B-22): the LoRa gateway also restarts when its radio goes or its loop hangs (systemd watchdog), a timer on the host restarts an OpenTAKServer process that runs but stops answering on its port, and the board's hardware watchdog reboots a hung node | Native supervision is what the tasking asks for. Cost: a fault that recurs becomes a restart loop instead of a stop, and a restart drops every TAK connection for a few seconds. |
| `TBR-HA-01` open; Program Owner's 2026-10-18 disposition: no node starts a TAK server of its own during a partition | Automatic failover of the TAK host, on the Program Owner's 2026-12-15 direction ("I want it to be auto", with LoRa heartbeats, then "Use the defaults"), backlog B-26. The host export and node 2 pull timers each request work every 5 minutes. The copy includes the database and FML-ADR-071's out-of-SQL durable set (config.yml, the CA with its key, uploads) and the host's own files. Automatic takeover requires a matching copy and heartbeat number. Node 2 takes the host's address and reuses its CA on a current handover heartbeat or after 3 minutes without either IP or LoRa contact following prior heartbeat reception. The older host steps down when it hears a current serving heartbeat with a higher takeover number. Since 2026-12-18 the heartbeat rides the nodes' own LoRa channel with a keyed hash and a counter, so a participant radio can neither forge nor replay it. | The tasking and the Program Owner want no single host to end the exercise. Changes absent from the last successfully transferred snapshot can be lost, including revocations, chat and uploads. There is no measured upper bound on loss. Both nodes hold the CA private key. Split data stays in a separate file. Verify one active authority under FML-ADR-049 after recovery. The timers alone cannot prevent conflicting hosts during a partition. |
| `FML-ADR-024`, `FML-ADR-053`, `FML-ADR-056`: 802.11s plus batman-adv on the host, and only access points beside the mesh in the bridge | **No longer a departure** (Program Owner, 2026-12-15: batman-adv for the exercise): HaLow as a mac80211 802.11s interface on the HAT (`FML-ADR-062`) and the Ethernet port, both batman-adv hard interfaces of `bat0`, which `br0` bridges with the access point; BATMAN-IV and bridge loop avoidance off, set in networkd as `os/config/networkd.conf.template` has them. Before 2026-12-15 this row recorded HaLow bridged straight into `br0` with no batman-adv, and before 2026-12-14 an external HaLowLink 2 bridge | What remains different: addresses are the FTX's fixed plan, not `TBR-NET-01`'s; br0 and bat0 take per-node MAC addresses from the deployment and node index, not from an identity. A dummy interface, `bat0anchor`, is each node's first bat0 member and holds its originator address, and `ftx_mesh.py`, not networkd, adds the cable and radios after it (2026-12-18). `SIMULATED` on `mac80211_hwsim` (`mesh-hwsim-2026-12-15.json`); batman-adv on Morse's kernel has not run. |
| `FML-ADR-047`, `FML-ADR-087`, `FML-ADR-084`, `FML-ADR-038`: Mission Trust Service, signed roster, isolated onboarding network, EAP-TLS | WPA3 or WPA2 access point with one password (B-75) plus OpenTAKServer's own accounts and certificate enrollment | Application-native authentication, as the tasking allows. Anyone with the Wi-Fi passphrase reaches the portal and maps. The December 16 exercise goal replaces the December 14 public signup decision with administrator-issued TAK accounts. Prior accounts require review. On December 19 the Program Owner chose joining with a callsign and one exercise code, as an exercise deviation (`FML-ADR-090`, proposed). |
| `THREAT_MODEL.md`, Program Owner principle of 2026-08-31 ("anything that leaves a MULE is encrypted", the access point "not open"), and `GAP-09E` ("An open AP is a defect") | A new node's access point is open until whoever provisions it sets its Wi-Fi password on the setup page (Program Owner, 2026-12-18) | The admin joins with nothing to look up first. Limited to setup mode: the page takes only the password, once, and the renderer refuses an open access point on a configured node. Cost: anyone in range can set it first. The production principle is unchanged. |
| `FML-ADR-042`: battery-backed RTC, credential validity fails closed | chrony from the authority; its time from network, the administrator's phone or three agreeing TAK phones (`ftx_clock.py`); no RTC module | A Pi 4 has no RTC. Cost: a wrong clock makes positions look stale (see the backlog). |
| `FML-ADR-063`: per-deployment field prefix from the mission package | Per-deployment prefix from `deployment.yml` | Same intent, simpler input. |
| `FML-ADR-068`, `FML-ADR-069`: WAN forwarding and pooling | No WAN forwarding: a WAN link (USB tether or adapter) serves only the node's own map pull | The exercise is offline by design. |
| `FML-ADR-072`: WAN tile fetch is guarded enrichment, not a provisioning path | The setup page provisions the maps over WAN: the host pulls the area picked, and an access node with internet downloads the same area itself, otherwise it copies the host's stores, over the Wi-Fi mesh or a cable only (`FML-ADR-092`, 2026-12-21; the HaLow copy of 2026-12-14 is withdrawn). Accepted by the Program Owner on 2026-12-14 | Maps are pulled at setup, as the Program Owner chose. Cost: a node set up with no internet anywhere has no maps until it can copy them, and the pulled stores are not the ephemeral cache class `FML-ADR-072` describes; they are kept until space runs short. |
| `FML-ADR-072`, again: provisioning over WAN | The setup page also downloads places (hospitals, water, fuel and so on) for the 100 mile square, from public sources, once, when the administrator asks (`TBR-DATA-01`; Program Owner, 2026-12-22) | The phones use only the node's copy, so losing WAN removes nothing. Cost: a new area needs internet, a source that is down leaves its layer out, and most sources learn roughly where the area is. |
| `FML-ADR-072`, a third time: provisioning over WAN | After its maps are in use the setup page goes on downloading sharper satellite pictures for the squares that matter, for hours, while there is internet (B-65; Program Owner, 2026-12-29) | The phones use only the node's copy, so losing WAN stops the sharpening and removes nothing. Cost: the pictures are kept, not the ephemeral cache class, and Microsoft's photo service learns where the area is. |
| `FML-ADR-073`: one MBTiles per mission behind ingress | Several MBTiles per deployment behind nginx at `/tiles/<map>/z/x/y` | Imagery and topography are separate stores. Interface unchanged. |
| `FML-ADR-048`: gateway translation upstream-first | The bench gateway (option 3) fielded experimentally | Option 1 (OpenTAKServer's Meshtastic path) still garbles uncompressed packets and drops LoRa chat; option 2 (TAK Meshtastic Gateway 1.1.0) still has the reboot and channel defects, both unchanged upstream since October. The bench gateway is the only one that has carried two-way chat across real LoRa (`docs/evidence/TBR-NET-02/2026-10-18-itak-reply-rule-and-two-way-dm-across-lora.md`). |
| `AGENTS.md`: production code never imports from `test/` | The node runs `test/bench/fml-lora-gw.py` directly | It is a bench instrument fielded for an experiment, not promoted to `services/gateways/`. Promotion would need its own ADR. |
| `FML-ADR-078`: a node runs only services in the catalog; `FML-ADR-029`: rootless containers | MediaMTX 1.23.0 for live video (B-51), as a SHA-256-checked binary under systemd with `DynamicUser`, only while the administrator has video on. It records to the node's own card only while recordings are on too (B-90). Its catalog entry is a contract that is not enabled | The Program Owner chose live video for the exercise on 2026-12-29, and recordings on 2026-12-30. Cost: weaker isolation than a rootless container, one UDP port open to the exercise Wi-Fi while it is on, and people's faces kept on the card for 30 days while recordings are on. |
| `FML-ADR-031`: one service name per service behind ingress | Fixed names `ots.`, `maps.`, `enroll.`, `status.` under the deployment domain | Same intent. |

### Conflicts raised, not resolved silently

`AGENTS.md` says a new feature increment should wait unless it serves the next
hardware demonstration. This track is a hardware demonstration the Program Owner
scheduled, so it meets that test; its software lives outside `mule/` and
`services/` so that nothing production depends on it. The Program Owner should
decide, after the exercise, which parts graduate through ADRs.

The LoRa fallback (section 5) bridges ATAK multicast to LoRa in the bench
gateway. `AGENTS.md` rule 6 and `FML-ADR-048` prefer upstream, and the TAK
Meshtastic Gateway already bridges multicast to LoRa. Its version 1.1.0 lists
no option to stand by or relay only when a server is unreachable (its PyPI page,
read 2026-12-13), and it is set up around one TAK client's address. With HaLow
up it would put every message on the air a second time; that is why the
fallback is in the bench gateway instead. If that gateway gains a standby, or a
supervisor starting and stopping it proves simpler, the upstream route should
replace this one.

## 4. Upstream facts the design rests on

Each fact was read in source or official documentation on 2026-12-13 and checked
again by a separate verification agent. The full record, with file and line
references, is in `VERIFICATION-AND-BACKLOG.md` section 2.

1. **The Meshtastic ATAK plugin works only with old Android apps.** Plugin
   1.1.42 binds a service the Android app renamed in 2.7.14 and stopped
   exporting in 2.8.0; Meshtastic's own documentation says not to install it.
   So positions and chat from Android off the Wi-Fi go through the app's
   built-in TAK server (fact 2), and map pins from Android need the plugin with
   an app older than 2.7.14; whether that pairing works with 2.7.26 radios is
   owner test O-20, and until it passes pins from Android off the Wi-Fi are
   not counted on (DEPLOYMENT-GUIDE.md section 7).
2. **Both phone apps now carry a TAK server.** Meshtastic-Android 2.8.5 and
   Meshtastic-Apple 2.7.30 each run a mutual-TLS TAK server on 127.0.0.1:8089
   that stock ATAK or iTAK on the same phone connects to by importing a data
   package. That is how a participant uses TAK over LoRa with no MULE. A phone
   can hold that connection and the MULE's OpenTAKServer connection as two
   servers; whether ATAK and iTAK handle both at once is an owner test.
3. **Firmware 2.7.26 is the stable line; 2.8.x is alpha.** On 2.7.x the apps
   carry TAK as `TAKPacket` V1 on port 72, positions and GeoChat only. 2.8.x
   moves to port 78 and cannot talk V1-compressed traffic. **Every radio in the
   exercise shall run the same 2.7.26 firmware.**
4. **On 2.7.26 the TAK and TAK_TRACKER roles break the TAK path.** Their
   compression step fails to encode (`PB_VALIDATE_UTF8`, enabled from 2.7.23)
   and sends an empty payload; this reproduced in the pinned 2.7.26
   `meshtasticd` image. Uncompressed packets from a **CLIENT**-role radio arrive
   intact. So phone radios use the CLIENT role, standalone GPS units send
   ordinary position reports (CLIENT or TRACKER role), and TAK_TRACKER is not
   used. This rests on the simulated daemon and shall be confirmed on one real
   radio first (owner test O-3).
5. **The private channel matters twice.** On a default channel the firmware
   stretches position reports to at least an hour, and the iOS app's TAK server
   refuses to send anything. The deployment uses a primary channel with its own
   name and key, and channel position precision 32 (the default, 13, moved a
   simulated radio about 3 km).
6. **OpenTAKServer 1.8.4** creates `administrator`/`password` on first start
   (the installer replaces it), holds callsigns unique (a second device reusing
   a callsign is silently dropped), refuses hyphens in user names, and serves no
   map tiles of its own.
7. **iTAK 2.12.3** has no Meshtastic or Bluetooth radio support and documents
   KML, KMZ, GeoPDF, data packages and custom map sources; whether it imports an
   MBTiles file is not documented. The prototype therefore gives iPhones a map
   source to stream and cache from the node, and gives ATAK the MBTiles file.
8. **ATAK-CIV** reads a raster MBTiles with the plain four-column `tiles` table
   and `name` and `format` metadata (public source, 2024); the map tool writes
   exactly that.
9. **USGS The National Map** imagery and topographic tiles are public domain.
   Esri basemap terms forbid harvesting tiles and OpenStreetMap's tile servers
   forbid offline use; neither is a source here.
10. **Heltec HT-HC01P HAT** with the HC01P V2 card: Morse Micro MM6108 on the
    Pi's SPI bus; Heltec ships an OpenWrt image only, so the Raspberry Pi OS
    route is Morse's patched kernel and out-of-tree driver
    (`VERIFICATION-AND-BACKLOG.md` section 5). FCC grant 2A2GJ-HT-HC01 names
    model HT-HC01; whether it covers the HC01P V2 card is not confirmed: check
    the card's label. The HaLowLink 2, considered until 2026-12-14, is not
    used.

## 5. LoRa fallback between the nodes (built, SIMULATED)

The original scenario below had a single IP radio path. With Alfa and
HaLow available, loss of one path leaves the other carrying IP. Exercise
fallback with both paths interrupted and no provisioning cable. Follow
the [three-path acceptance procedure](BEARER-ACCEPTANCE.md).

The Program Owner asked on 2026-12-13 that the two nodes stay connected over
Meshtastic when HaLow between them drops, with plain relay radios extending the
separation. This follows the production design: LoRa is a separate non-IP
degraded plane that carries only selected traffic (`FML-ADR-026`; CONOPS
sections 35, 36 and 40: PLI, short text, status), and peer ATAK continues where
local networking survives (CONOPS section 21). It is built in the bench gateway
`test/bench/fml-lora-gw.py` and wired into both node roles by the installer.
Nothing about it has met a radio or a phone.

| Part | Design |
| --- | --- |
| Radios | Each node gets its own USB Meshtastic radio and gateway. Relay radios in between need nothing else (`DEPLOYMENT-GUIDE.md` section 7) |
| Node A (authority) | Unchanged: its gateway relays between OpenTAKServer and LoRa all the time |
| Node B (access), HaLow up | Its gateway stands by and drops what it hears either way, so each message crosses LoRa once |
| Node B, HaLow down | It probes `ots.<domain>:8089` every 10 s and becomes active after 3 failures in a row (about 30 s). It then talks to node B's phones over ATAK's default multicast groups: SA on 239.2.3.1:6969 and GeoChat on 224.10.10.1:17012, time-to-live 1, on node B's own address only. Node B has no TAK server, so there is no second authority to reconcile |
| Failback | Standby again after 6 successful probes in a row (about 60 s); phones reconnect to OpenTAKServer on their own |
| What crosses | Positions (one per person every 1 to 10 minutes, less often as people join), GeoChat, and map pins with their edits (30 packets in 10 minutes), both ways. Not files or maps |
| Direct messages | Node B's gateway gives each person behind node A the endpoint `<node B address>:4242:tcp` instead of the server's, and listens there, so a node B phone's direct message reaches it and crosses LoRa to node A's radio only. A direct message for one node B phone goes by TCP to the endpoint that phone gave in its own SA, so the other phones on the Wi-Fi do not receive it; the chat group only if the phone gave none. ATAK listens on TCP 4242 and sends direct CoT to a contact's `host:port:tcp` endpoint (ATAK-CIV source at 889eee2); whether it reads the endpoint from SA that way is owner test O-17 |
| Formats | CoT XML only. A multicast datagram in TAK protocol version 1 (starts with byte `0xbf`) is counted as `multicast_protobuf` and not relayed, because which one ATAK sends on the mesh groups is unconfirmed (owner test O-18) |
| Duplicates | The gateway drops its own echoes and repeated messages for 10 minutes and does not hear its own multicast. A person counts as on the Wi-Fi until their phone has been silent there for 2 minutes; after that their radio's position is theirs (BB-84). A pin is a repeat only when its content is the same (BB-85); TAK clients replace a position by its identity. A message may show twice while a node switches over |
| Coexistence | Independent antennas (CONOPS section 36), both in 902-928 MHz, so the HaLow channel is chosen clear of the LoRa frequency and the antennas mounted apart. With the HAT, HaLow reconnection is `wpa_supplicant_s1g` on the Pi, so the CONOPS priority for LoRa over aggressive HaLow reconnection could be enforced there; nothing does it yet |

The software digital twin run on 2026-12-13 (`VERIFICATION-AND-BACKLOG.md`
section 2) exercised standby, failover, both directions and failback against
two simulated Meshtastic radios, the lab OpenTAKServer and a fake phone in its
own network namespace. That is `SIMULATED`: it says nothing about range,
airtime under load, or what real phones do.

Assumptions still to confirm on phones: ATAK sends and receives the default
multicast groups while also connected to a server, and in XML; iTAK's
multicast support is unknown, so an iPhone on node B may see nothing in
fallback unless it has its own radio; phones must keep receiving multicast
with the screen off. Owner tests O-16 to O-19.

## 6. What is deliberately not in this increment

- No custom protocol, mobile application, mapping engine or orchestration
  framework.
- No batman-adv or second authority (the networked MULE, increment 2, is in
  the backlog). The HaLow driver is on the host, through the HAT.
- No MeshCore (tasking priority 4; not started).
- No automatic switching between bearers for phones. Section 5 switches
  node B between HaLow and LoRa for positions and chat only.
