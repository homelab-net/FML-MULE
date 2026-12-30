# Bench

Bench procedures and instrumentation notes: how a measurement is taken, with
what, and what makes it repeatable.

**Twenty-five procedures and seventeen helpers.** Hardware measurements have been taken,
by the three `-real` procedures below and recorded in
`docs/evidence/TBR-RF-01/2026-10-11-two-node-80211s-batman-real-radio.md` and
`docs/evidence/TBR-RF-01/2026-10-17-two-bearer-failover-80211s-and-wired-vlan.md`, and by
the `sdr-rf-witness.sh` and `lora-tx-burst.py` pair recorded in
`docs/evidence/TBR-RF-02/2026-10-16-lora-channel-rf-witness.md`; the
repository's formal `HARDWARE-VERIFIED` tier is nonetheless still held, for the
reasons that artifact's `Tier:` line gives. Everything else here remains
`SIMULATED` or untaken. The helpers are `operator-view.py` and `udpflow.py`, each
driven by the shell procedure beside it, and `capture-telemetry.py`,
`eud-chat-id-capture.py`, `lora-geochat-eud.py`, `lora-tx-burst.py`,
`tak-eud-ip.py`, `browser-login-offline.py`, `tak-probe.py`, `tak-sim.py`,
`fml-lora-gw.py`, `tak-partition-eud.py`, `tak-partition-probe.py`,
`tak-blackhole-relay.py`, `tak-partition-analyze.py`,
`tak-partition-sweep-analyze.py` and `wintak-export.js`, which are run directly.
`unishox2_decode.py` is not run; it is the module `fml-lora-gw.py` imports to read compressed strings.
`team_marker.py` is not run: `fml-lora-gw.py` imports it
to send one marker for a node's team.
`tak_alerts.py` is not run: `fml-lora-gw.py` imports it
to send emergencies at once and show each one once.
`medevac.py` is not run: `fml-lora-gw.py` imports it
to send a medevac request as one short message and its pin.
`atak_forwarder.py` is not run either: `fml-lora-gw.py` imports it to carry map pins on Meshtastic's
ATAK_FORWARDER port in the forms the ATAK plugin and the iOS app use (FTX backlog B-20).
Two of the procedures emit
`SIMULATED` transport numbers (below), which by rule say nothing physical, one
serves the operator status view from the node's real readings, one induces a
bridging loop and detects it live, and one captures a state snapshot for the
evidence pipeline.

`80211s-mesh.sh` exercises 802.11s association and batman-adv over it using
`mac80211_hwsim`, with no radio. It is a procedure rather than a measurement:
it asserts that the stack composes and that a mesh point reports carrier only
once joined, which `FML-ADR-059` depends on. It produces no number.

`--line` builds three nodes where node 1 cannot hear node 3, so reaching it
requires node 2 to relay. **That is multi-hop over real 802.11s**, which
nothing else here demonstrates: `.github/workflows/mesh-probe.yml` proves
multi-hop over `veth`, which is not wireless.

The line is made by channel separation rather than by `wmediumd`, which Debian
does not package. Node 2 carries a radio on each segment with both in one
`batman-adv` interface, which is not a trick to make a test pass: a node with
several bearers joined into one mesh is what `FML-ADR-045` describes and what
`os/config/networkd.conf.template` configures.

It does not run in CI and cannot: a hosted runner's kernel has no wireless
stack at all. Run it on a development machine, as root. See
`docs/dev-machine.md`.

`mesh-traffic.sh` reuses that line topology to answer the transport half of the
two open questions in `docs/architecture/roip-voice-data-flow.md`. `latency`
reads per-hop RTT from `ping -D` wire timestamps (one and two hops). `contention`
runs a voice-profile UDP flow (`udpflow.py`, stdlib only) against a saturating
bulk flow over an **imposed** `tc` bottleneck -- imposed because `hwsim` has no
capacity of its own, so nothing contends without it -- and shows the voice flow's
latency and jitter collapsing in one FIFO (`FML-ADR-021`'s "routing starves
first") and recovering when the voice class is protected. The QoS arrangement is
illustrative, not a decision: `TBR-RF-01` owns the mechanism. Both modes are
`SIMULATED`, advance `TBR-RF-01`, and cannot close it; results in
`docs/evidence/TBR-RF-01/`. It selects its radios from the `mac80211_hwsim`
device tree under `/sys`, never by name.

`80211s-mesh-real.sh` and `mesh-traffic-real.sh` are the real-radio
counterparts, and they exist because neither script above can be pointed at
hardware: `80211s-mesh.sh` runs every node as a namespace on one host, and
`mesh-traffic.sh` refuses outright to move a real radio. These run once per node
on two separate hosts. `80211s-mesh-real.sh` brings up one mesh node and gates on
a single ICMP echo crossing -- the gate `docs/bench-hardware-bringup.md` requires
before anything multi-node -- selecting its radio by driver and **refusing an
`mac80211_hwsim` phy**, the inverse of the guard above, because a `SIMULATED`
figure recorded as real-RF evidence is the one failure that would matter.
`mesh-traffic-real.sh` ports the `contention` phases only; `latency` needs the
three-node line that two nodes cannot form. It reports loss and jitter but
**withholds one-way latency**, which across two hosts is a clock-offset artefact
by `udpflow.py`'s own account, and substitutes `ping -D` RTT. It also refuses to
print a figure when no packets arrived or when a receiver outlived its phase,
because both look like loss and are neither. Results are real RF rather than
`SIMULATED`, but node-local, and their tier is deferred like every other
real-hardware result here; they live in `docs/evidence/TBR-RF-01/`.

`mesh-vxlan-node.sh` puts the bench mule on the batman-adv mesh as a third node
over a unicast VXLAN tunnel to pi-mule-2, because neither of its Wi-Fi radios can
be an 802.11s mesh point. That is an **emulated** IP-tunnel bearer, and results
over it are labelled so. On a host that also serves other users, its guard lets
only the bench access point's clients reach the bench TAK servers' 8089 across
the mesh and nothing from the mesh reach the host; `mule1-down` and `pi-down`
remove everything. Addresses come from an uncommitted `/etc/fml/mesh.env`.
Results: `docs/evidence/TBR-RF-01/2026-10-18-third-node-over-vxlan-and-multi-bearer-tak-chat.md`.

`fml-lora-gw.py` is a bench IP<->LoRa gateway that joins a TAK server as an
ordinary TLS client (PyTAK, `FML-ADR-033`), so it follows whichever server is
authoritative. It relays only configured rooms (default "All Chat Rooms"; a
gateway on a server with users outside the test must name a bench-only room),
resolves direct messages fail-closed with `mule/recipients.py`, refuses
anything over the 231-byte payload, and opens one server session per EUD behind
a remote node, because a server routes a direct message only to the connection
bound to the recipient. It carries each sender's own uid in
`Contact.device_callsign`, so a user is one identity whether reached over IP or
LoRa, and it refuses a carried uid that already belongs to a local client.
Meshtastic's iOS app sends a GeoChat's `messageId` after the uid, as
`<uid>|<messageId>`. The gateway splits the two at the first `|`, keeps that
`messageId` on the GeoChat it relays, and drops repeats by sender and
`messageId`. What the Android app sends there has not been checked.

With `--refused-radios`, the gateway tracks atomically replaced files even
if the timestamp stays the same. A running gateway keeps the last loaded
refusals if the file disappears. Publish an explicit empty list to clear it.
A fresh process has no remembered list. See FTX backlog B-18.

With `--standby-while-reachable HOST:PORT` it relays nothing while it can reach
that server and takes over after about 30 s without it; with `--tak multicast`
its TAK side is ATAK's default mesh multicast on one interface instead of a
server. Together they are the FTX access node's LoRa fallback
(`docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md` section 5).

It reads upstream's compressed `TAKPacket` strings as well as plain ones,
honouring `is_compressed`, through a bounded pure-Python Unishox2 decoder
(`unishox2_decode.py`, ported from the reference implementation) and
upstream's own field limits. It sends plain strings. OpenTAKServer's Meshtastic
path decompresses every string, so the gateway must not share a channel with
one. Bare Meshtastic text is attributed to a TAK sender only when its node sent
a `TAKPacket` with exactly one identity just before; that is how
OpenTAKServer's room chat arrives. A uid the gateway itself put on the air is
refused if it comes back. Its decisions are pinned by
`test/unit/test_fml_lora_gw.py` and the decoder by
`test/unit/test_unishox2_decode.py`. It is **not** the `FML-ADR-048` gateway, which
stays README-only under `services/gateways/`; it does not yet relay only while
partitioned, so two of them on one server duplicate traffic. Results are in
`docs/evidence/TBR-NET-02/2026-10-18-lora-gateway-as-a-tak-client.md`. Set the
radio's own `lora.hop_limit`: the firmware treats a client's `hopLimit=0` as
unset.

`lora-geochat-eud.py` is a synthetic TAK EUD on the Meshtastic bearer. It sends
and receives `FML-ADR-070`'s encoding -- the sender in `Contact.callsign`, the
recipient in `GeoChat.to` -- as a `TAKPacket` on the ATAK plugin port. That is
the same assertion `geochat-survival.sh` makes over a docker bridge, with a real
radio in the path instead of a perfect wire. The EUD is this script, not ATAK,
so it exercises the ENCODING and the bearer, never a TAK application and never
enrollment.

`listen` transmits nothing and is safe on any channel. `send` resolves channels
by NAME rather than index, because an index silently shifts when a channel is
added, and it **refuses index 0** unless explicitly overridden: index 0 is the
public LongFast channel, on this bench it carries roughly eighty third-party
nodes, and a LoRa transmission cannot be recalled. The public mesh being a
legitimate contingency BEARER for the program is a separate question from
whether synthetic test chatter belongs on other people's radios. One radio
proves only that a packet was handed to it; delivery needs a second node running
`listen`, which the bench does not yet have.

`sdr-rf-witness.sh` and `lora-tx-burst.py` are a pair, run on two different
nodes, and they close the gap the paragraph above ends on. One radio proves a
packet was handed to it -- so the transmitting device's own account is the only
account, and `airUtilTx` does not improve on it, because it arrives in periodic
telemetry rather than being observed. The witness is a receive-only RTL-SDR on a
third node: it reports energy in a frequency span in a one-second interval, by
an instrument that is not the device under test. Both take the same start epoch
and align on NTP time, so neither signals the other.

It is still not a delivery test, and it is a weaker claim than `listen` would
make, not a stronger one. Energy detection recovers no payload, no addressing
and no channel identity, so it cannot say which radio transmitted; attribution
comes from correlating a known send schedule, never from energy alone. Two
controls are therefore part of the procedure: the same schedule with the span
moved several MHz away, which catches an instrument merely responding to any
nearby transmitter, and the same span with nothing transmitting, which measures
how often the channel lights up by itself. `rtl_power`'s dB values are
uncalibrated and are not dBm, so they support a contrast within one capture and
no absolute power, path-loss or sensitivity claim. Gain is pinned at the
minimum on purpose, which makes this a local witness and leaves it deliberately
blind to the distant traffic a spectrum survey would want to see.

`wan-gateway-sharing.sh` exercises `batman-adv` gateway mode over
`mac80211_hwsim`: two gateway-holding nodes and one WAN-less node. It records the
routing-logic half of `TBR-NET-04` -- a client selecting a gateway (through the
DHCP the gateway mode steers, not a route set by hand), reaching a server that
lives only behind that gateway's uplink, failing over to the surviving uplink,
and losing only WAN across an induced partition. It selects no
pooling-vs-failover answer and measures no throughput: `hwsim` has no RF, so
which gateway its equal-TQ tie-break picks is not a real-radio result, and
`FML-ADR-069`'s mechanism stays open. It needs `dnsmasq`, `iptables` and
`busybox` as well as `iw` and `batctl`, and like the others it does not run in
CI.

`wan-overlay-posture.sh` exercises the WAN overlay boundary (`FML-ADR-082`,
`FML-ADR-068`) in `netns` with the concrete form of the commented rules in
`os/config/nftables.conf.template`. One namespace is the MULE with an access point,
an RF mesh (a plain-veth stand-in), a WAN uplink and an overlay interface; it proves
the boundary **fires** by opening the cross-plane paths in a baseline first, then
showing the rules drop overlay-to-AP, overlay-to-mesh and overlay-to-WAN while
admitting only the ingress port on the overlay interface. It is `SIMULATED` and covers
only the **firewall-boundary half**: *which* tailnet peer is the assigned MULE is the
Tailscale policy (`os/config/tailscale-acl.hujson.template`), run on a real tailnet, not
this bench. Evidence: `docs/evidence/stage-06-wan-overlay/2026-09-29-firewall-boundary-flat-sat.md`.
It needs `nft` and `python3`, and does not run in CI.

`map-server-mesh.sh` is the map analog of the gateway bench. A storage node
serves its `z/x/y` tile store over the mesh; a storage-less node fetches a tile
across `batman-adv` and it is byte-identical to the store's copy -- the
map-server-for-the-mesh role `services/map/README.md` names, which is the
`TBR-NET-04` share-a-resource pattern applied to `TBR-MAP-01`
(`docs/evidence/TBR-MAP-01/2026-09-05-map-server-over-mesh-hwsim.md`). It builds
its own store from a raw-PNG encoder, so no imagery is committed, and it selects
its two radios from the `mac80211_hwsim` device tree under `/sys` rather than by
name -- selecting mesh radios by a name or mode match once moved a live radio on
this bench host, and the driver-tree selector by construction cannot name a real
phy. It measures no serve rate: `hwsim` has no medium.

`keyed-mesh.sh` proves that a keyed 802.11s mesh admits only credential
holders, which is what `FML-ADR-061` decides and what `FML-ADR-060` was
superseded for getting wrong. It needs `wpasupplicant` as well as `iw`.

**It exists because the decision came first.** `FML-ADR-061` supersedes another
ADR on the strength of a measurement that, until 2026-08-31, lived only in a
scratch directory: nothing in the repository could reproduce it. A decision
resting on an unreproducible measurement is a decision resting on somebody's
word.

Its assertions read `mesh plink`, `authenticated` and `authorized`, never a
count of peers, because **`iw station dump` lists peers the radio has merely
seen**. A node that failed authentication still appears, in state `LISTEN`.
Counting those lines reports success for a node that got nowhere, and that
mistake was made while producing `FML-ADR-061` and caught only by reading the
flags. The generated credentials are per-run and nothing is committed.

`route-isolation.sh` reproduces the external-network failure and measures the
four candidate mechanisms `TBR-NET-01` has to choose between. It selects
nothing: its useful output is the table, not the exit code. It exists because
`FML-ADR-060` was superseded one day after it was written for deciding
something untested, and the next decision was `TBR-NET-01`'s.

`geochat-survival.sh` verifies that `FML-ADR-070`'s chosen LoRa encoding survives
the Meshtastic bearer: a `TAKPacket` with `Contact.callsign` and `GeoChat.to`
sent between two `meshtasticd` nodes arrives with both fields intact. It is the
bearer half the gateway state study (`docs/evidence/TBR-NET-02/`) left untested,
on upstream's own ATAK plugin port rather than a custom tag. It needs `docker`
(not `podman`: with docker installed, `br_netfilter` sends podman-bridge frames
through docker's default-drop FORWARD chain, so the multicast `meshtasticd` uses
does not cross a podman bridge) and the `meshtastic` client in `.venv-lora`, and
like the others it does not run in CI here -- though `.github/workflows/lora-probe.yml`
runs the same daemon under docker on a hosted runner.

`bearer-failover-real.sh` gives the two-node 802.11s mesh a second batman-adv
bearer, a VLAN subinterface of `eth0`, so that CONOPS section 39's failover and
best-path selection can be posed without a third radio. It never reconfigures
`eth0` itself, arms a restorer that removes the bearer if the session is lost,
emulates a silent failure with `tc`, and logs a ping and each node's selected
interface. The second bearer is wired, so it says nothing about a second
radio's physics, and it puts tagged batman-adv frames on whatever LAN `eth0`
reaches. Its header records an instrument defect: `ping -i 0.02` stalled on the
throttled Pi, so outages are cross-checked against the route poll and a
sequence-numbered probe should replace it.

`tak-state.sh` reproduces the two `TBR-TAK-01` findings a decision now rests
on: that OpenTAKServer is three processes and upstream's container runs one, and
that a database-only restore restores every row and authenticates nobody while
reporting healthy. `FML-ADR-034` makes PostgreSQL conditional on that state
study, so the measurement has to be reproducible by somebody other than its
author. It needs Podman and pulls three images, so like the others it does not
run in CI.

`browser-login-offline.py` demonstrates browser-service login with no network
for `TBR-ID-01`, every component a fake: a throwaway PKI made with the
`openssl` CLI, a TLS ingress standing in for `FML-ADR-031` HAProxy, and an
application doing native RBAC from role data held apart from the certificate.
Run it inside `unshare -rn` with `--require-offline`, and it refuses to start
unless loopback is the only interface up and a public address is unreachable,
so "offline" is checked rather than asserted. It needs no root, no radio and no
image, but it starts loopback servers and calls `openssl`, so it is not run in
CI. It proves the mechanism composes with stock OpenSSL; it is not HAProxy, not
a browser and not an EUD, and how a phone presents a client certificate is the
measurement it cannot make. See
`docs/evidence/TBR-ID-01/2026-10-17-offline-client-certificate-login-fakes.md`.

`tak-server-bench-install.sh`, `tak-field-ingress.sh` and
`tak-failover-campaign.sh` stand up and exercise the SAD section 11 and 14 TAK
hosting pattern on two nodes: the official TAK Server on each, either with its
own bench CA or sharing another node's (`own-ca` or `staged-bundle`); a
`tak.field` name resolving to each node's HAProxy ingress, which forwards to
the one backend a registry file names; and trials of shared trust, routing and
administrative promotion, with `tak-probe.py` as the reconnecting client and
`tak-sim.py` as a single-session client for soaks. They are **evaluation
tools**: `FML-ADR-032` prefers OpenTAKServer, the registry file is a stub for
`FML-ADR-049`'s, no state moves between servers, and promotion is
administrative because `TBR-HA-01` has selected no automatic mechanism. The
`.deb` comes from tak.gov under its terms and is never committed. They need
two nodes on a mesh, root and a tak.gov download, so they do not run in CI. See
`docs/evidence/TBR-HA-01/2026-10-17-tak-field-ingress-and-administrative-promotion.md`.

`tak-partition-cut.sh` and its helpers run `TBR-HA-01` option A's measurements:
whether clients carry on peer to peer when their TAK server goes silent, and how
fast a node can tell. The cut, on the server host and as root, has nftables
**drop** every TCP segment to or from the TAK ports on every interface except
loopback, so a client sees a silent partition rather than a refused connection.
Every cut lifts itself through a transient systemd timer, and each transition is
logged with a millisecond UTC timestamp. `tak-blackhole-relay.py` is the no-root
stand-in: a relay in front of the server that goes silent on the same schedule,
which cuts only the clients that connect through it. `tak-partition-eud.py` is a
simulated EUD with a TLS stream and peer-mode multicast, sending each chat on
one named path. `tak-partition-probe.py` is the node's detection probe, an SA
round trip with a sequence number. It differs from `tak-probe.py` on purpose:
that probe has no silence timeout and no sequence number, so it can see neither a
silent cut nor a lost probe. `tak-session-sample.sh` samples the server's
sessions, and `wintak-export.js` exports WinTAK's own log and chat database
on the WinTAK host (Node 22.5 or later). `tak-partition-analyze.py` scores a
trial against its gate checks, and `tak-partition-sweep-analyze.py` replays a
sweep against candidate entry and exit thresholds. They need a TAK server, real
clients and a bench, so they do not run in CI. See
`docs/evidence/TBR-HA-01/2026-10-24-option-a-prototype-peer-mode-under-a-server-cut.md`
and `docs/evidence/TBR-HA-01/2026-10-25-partition-detection-threshold-sweep.md`.

## What can be verified without hardware, and what cannot

Asked directly on 2026-08-31, and worth answering once rather than rediscovering.

**Already done in this program, with no radio:**

| Question | How |
| --- | --- |
| 802.11s association, and carrier only once joined | `80211s-mesh.sh`, `mac80211_hwsim` |
| Multi-hop over real 802.11s | `80211s-mesh.sh --line`, channel separation |
| `batman-adv` routing, `BATMAN_IV`, bring-up order, bridge loop avoidance | bench and `mesh-probe.yml` |
| **Keyed mesh: SAE + AMPE, and exclusion of non-holders** | `hwsim` + `wpa_supplicant`, `FML-ADR-061` |
| Addressing collision, distinct prefixes, routed liaison | `hwsim`, `docs/evidence/TBR-NET-01/`, `TBR-NET-03/` |
| An external route stealing part of the mesh | `veth`, `docs/evidence/TBR-NET-01/` |
| Meshtastic payload limits and tag survival | two `meshtasticd` instances |
| A fresh Debian install building the toolchain | CI job |

That is a larger set than it looks, and it covers most of the **protocol and
configuration** questions this program has asked.

**Two hard limits, both measured rather than assumed:**

**`hwsim` has no medium.** No path loss, no interference, no rate adaptation, no
distance. Every link is a perfect wire, so nothing about range, throughput,
capacity or partition-under-load can come from it.

**`hwsim` has no S1G band.** Checked on this kernel: `iw phy` reports Band 1 and
Band 2 only, 2.4 and 5 GHz. HaLow's 1, 2, 4, 8 and 16 MHz channels are not
available, so **mesh at 1 MHz cannot be simulated** -- and `FML-ADR-062` names
that as the material untested configuration, because HaLow's range argument
depends on it.

Worth knowing separately: **the S1G core is already in the kernel Debian ships**.
`mac80211.ko` carries 53 `s1g` symbols and `cfg80211.ko` 30, so a HaLow driver
does not need a patched kernel for S1G itself. It is `hwsim` that does not
expose the band, not the stack that lacks support.

**Two things would extend the reach, at real cost:**

- **`wmediumd`** gives `hwsim` a medium: per-link path loss and packet loss,
  which buys partition and heal, mobility, asymmetric links, and the
  per-direction `TQ` questions deferred in
  `docs/evidence/TBR-LINUX-01/2026-08-31-originator-count-differs-by-interface-order.md`.
  It is the more useful of the two and it is **not a `git clone` away.**

  **It has no canonical maintained upstream**, checked 2026-08-31. Debian does
  not package it. `bcopeland/wmediumd`, the upstream everything descends from,
  was last pushed 2021-03-02; `cozybit/wmediumd`, the origin, in 2013. The live
  activity is split between `ramonfontes/wmediumd`, one maintainer's fork
  oriented to Mininet-WiFi and last pushed 2026-07-23, and Android platform
  mirrors of `external/wmediumd` carried by several vendors.

  So adopting it means **selecting a fork and pinning it**, which under
  `FML-ADR-058` is a decision rather than a build step: that ADR pins every
  tool this repository installs, and adding an unpinned build from somebody's
  fork would be inconsistent with it. An earlier version of this section said
  the tool "is carried actively as `external/wmediumd` in AOSP", which
  overstated a split and unowned situation.
- **An `hwsim` S1G band** would be a kernel patch. The core support exists, so
  the work is exposing a band rather than implementing S1G. Bounded, real, and
  it would still only exercise the MAC.

**The ceiling, stated plainly.** Both of those produce `SIMULATED` evidence.
Neither answers range, throughput, power draw, thermal behaviour, antenna
performance, or HaLow and LoRa coexisting in one band centimetres apart. Those
are `TBR-RF-01`, `TBR-RF-02`, `TBR-RF-03`, `TBR-PWR-01` and `TBR-THERM-01`, and
they need radios. **Simulation extends what can be decided before the BOM. It
does not remove the BOM.**

## Bench, stage, evidence

Three related things, kept apart on purpose:

- **`test/bench/`**, here: *how* to take a measurement. A procedure, reusable
  across many runs.
- **`test/stages/`**: *what* must be demonstrated to qualify a build, with pass
  criteria.
- **`docs/evidence/<TRADE-ID>/`**: the results that close a trade.
  **`test/results/`**: the results of a stage run.

A bench procedure is written once and cited from wherever it is used. A
procedure copied into three trade documents will diverge in three directions.

## What a bench procedure must contain

- **What is measured**, in terms someone else could repeat.
- **Instrumentation**: instrument class, model, and where calibration matters,
  the calibration expectation. A measurement whose instrument is unrecorded
  cannot be compared with another.
- **Setup**, including a diagram where the physical arrangement matters. For RF
  it always matters: antenna type, orientation, separation, and what else is in
  the room.
- **Conditions to record**: ambient temperature, supply voltage, image build,
  region profile, what else was transmitting.
- **Procedure**, step by step.
- **What to record**, and in what form. Raw output is preferred over a summary.
- **Known sources of error**, and how to avoid them.

## Procedures this program will need

None is written. The trades that will demand them:

| Procedure | Trade |
| --- | --- |
| Throughput and latency between nodes at recorded separation | `TBR-RF-01`, `TBR-RF-03` |
| Receiver sensitivity with and without an in-band interferer | `TBR-RF-02` |
| Current draw at idle, at duty cycle, and at sustained maximum | `TBR-PWR-01` |
| Pack discharge to protection cutoff under representative load | `TBR-PWR-01` |
| Internal, component, cell and surface temperature under load | `TBR-THERM-01` |
| Real-time clock drift over a recorded interval and temperature range | `TBR-TIME-01` |
| Service and network plane resource use under load and at peak | `TBR-COMP-01` |

## The measurement rule

An unlabelled number in a text file is not evidence. Every measurement records
what was measured, the instrument, the date, the node, the image build, the
configuration, the ambient conditions, and who took it. See
`docs/evidence/README.md`.

Coexistence measurements in particular must be taken **in the assembled
enclosure**, at the antenna separations physically achievable there. A bench
measurement with the radios far apart does not answer `TBR-RF-02`.

`eud-chat-id-capture.py` registers an **obviously fake** EUD against the plain
CoT port so a real client can address it, then reports the `<__chat id>` of any
GeoChat that arrives. Its fake identity's UID and callsign differ on purpose:
that is the entire discriminator, and the 2026-09-28 run could not answer the
question because it used `id == callsign`.

It is a listener with a registration, not a decision: it sends no LoRa traffic,
and it exists so a human with a phone can produce one fact. It does **not**
scrub what it prints -- a live client's identity belongs to the Owner and
`AGENTS.md` forbids committing a callsign -- so read its output, do not redirect
it into `docs/evidence/`.

**It has been run and it answered nothing**, which is recorded because the next
person will otherwise repeat it: the probe registered (the server's `euds` table
carries it) and received no CoT in 55 seconds. The question it was written for
was instead answered from state the server had already stored, in
[`2026-10-03-live-client-chat-id-capture.md`][chatid]. Why a registered client on
the plain port receives no stream is still open.

[chatid]: ../../docs/evidence/TBR-NET-02/2026-10-03-live-client-chat-id-capture.md

`capture-telemetry.py` is the instrumentation harness for the evidence-led phase
(`AGENTS.md`, "The current objective"). It snapshots node state as one
machine-readable JSON document -- radio enumeration, interface/routing/BATMAN
tables, per-interface station signal, the `dmesg` tail, CPU/memory, thermal zones
and power-supply readings -- so a later hardware test can be reconstructed rather
than recounted. It is honest about absence: a missing command or `sysfs` node is
recorded as absent with a reason, not omitted (on this box `rfkill` and
`/sys/class/power_supply` are). Its `manifest` block is the `docs/evidence/`
recording metadata (captured-at, node, kernel, image build). **A capture contains
the node's real MAC and IP addresses and its kernel log; scrub it and record what
was scrubbed before filing it as evidence (`SECURITY.md`).** It records state, not
throughput or latency -- those are a test's own outputs and sit beside it.

`loop-detect.sh` builds the bridging loop `FML-ADR-056` forbids -- two nodes,
802.11s plus a `veth` shared segment, `bat0` and the veth in one bridge on both,
`bridge_loop_avoidance` off (its being off is the point) -- and then runs
`mule/loops.py:loop_signatures` **live** over `mule/mesh.py` inside a node
namespace, asserting a signature fires. It is the "detector runs" half of the
`FML-ADR-056` verification whose "loop appears" half is
`docs/evidence/TBR-NET-01/2026-08-30-loop-detected-on-the-bench.md`; the live run
is `docs/evidence/TBR-NET-01/2026-09-15-loop-detector-runs-live.md`. It selects
its radios from the `mac80211_hwsim` device tree, never by name.

`operator-view.sh` demonstrates the operator status view (`FML-ADR-046`, CONOPS
section 67) over a live hwsim mesh: it runs `operator-view.py` inside a node
namespace, which assembles `Observations` from the node's real readings (sysfs
thermal and clock, the `mule/timekeeping.py` assessment, bearer and mesh liveness
over `iw`/`batctl`, honest `None` for power), calls `mule/status.py:derive`, and
serves `NodeStatus` as JSON over loopback plus a minimal render showing the live
mesh link. It is the buildable Phase-1 slice of the Status Aggregator, unblocked
when `TBR-TAK-01` closed; it is a bench increment, not a fielded daemon, serves
exactly the `NodeStatus` schema (`shared_data_authoritative`/`data_stale` explicit
`null` until `TBR-HA-01`), and promotes no production mesh-links reader. Evidence:
`docs/evidence/status-view/`.

`mule-ap-up.sh` brings up the EUD access point on the bench in the field's own
role model: it reads the `interfaces` map from `nodes/<node-id>/node.yml`
(default `lab-bench`) and configures the `eud_ap` role's device with `hostapd`,
`dnsmasq` and an `nftables` uplink-passthrough table -- the mechanisms the field
`os/config/` templates use -- naming roles, never devices, so the same script
drives the prototype after a descriptor swap (FML-ADR-045). It refuses to run if
`eud_ap` and `wan` resolve to the same device, or if `eud_ap` is the current
default-route device, so it cannot cannibalise the box's uplink. It also refuses
when something already holds `:53` on the wildcard address or on the gateway
address it is about to bind. Unlike the probes above it is an operational
bring-up, not a CI test.

**It had never been run anywhere when that third refusal was added
(2026-10-03).** No evidence artifact records an execution, on the bench or on a
Pi. Two defects were found by reading it against the articles rather than by
running it:

- Both Pi articles ship `dnsmasq` enabled, running and bound to the wildcard
  address, so the second instance this script starts could not bind and exited
  non-zero. Under `set -eu` that aborted the run **after** `hostapd` was up and
  the address was added and **before** `ip_forward`, `nftables` and the `AP UP`
  banner -- an access point with no DHCP, no uplink, and no message, because the
  output went to `/dev/null`. That is now a pre-flight refusal with the command
  to fix it.
- Every failure path discarded its output, so `FAIL: hostapd did not start` was
  the entire diagnostic available on a board nobody had run it on. `hostapd` and
  `dnsmasq` now log to `/run/fml/` and the log is printed on failure.

**Why there is no automated test for this.** The script requires root, a real
radio that can enter AP mode, and -- for the new refusal -- a conflicting
resolver on the same host. None of those exists in CI, which has no radios. The
detection was instead verified on all three lab machines: it refuses on both Pis
(wildcard `0.0.0.0:53`) and on the bench (a `dnsmasq` holding `10.41.0.1:53`,
the exact address the script binds), and a negative control against a port
nothing holds stays clear, so the check discriminates rather than always firing.
Testing only for the wildcard was a false negative on the bench and was found
that way.
