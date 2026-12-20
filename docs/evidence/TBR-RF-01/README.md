# Evidence for TBR-RF-01

**Trade:** High-rate mesh implementation

**Trade file:** `docs/trades/TBR-RF-01-high-rate-mesh-implementation.md`

**Priority:** 10 of 16 (SAD v0.31 section 30.2). **Function owner:** Network + RF.
**Named owner:** Cameron Zobrist.

**Current contents:** the following artifacts. This trade remains `OPEN`;
an artifact's presence is not owner acceptance.

- [2026-09-14-mesh-multihop-latency-hwsim.md][artifact-1]
- [2026-09-14-voice-data-contention-hwsim.md][artifact-2]
- [2026-10-11-two-node-80211s-batman-real-radio.md][artifact-3], a real-radio
  result; tier deferred, node-local, one hop.
- [2026-10-17-two-bearer-failover-80211s-and-wired-vlan.md][artifact-4],
  failover and best-path selection between the 802.11s bearer and a wired
  second bearer to the same neighbour, at two `orig_interval` values; tier
  deferred, node-local, two nodes.
- [2026-10-18-third-node-over-vxlan-and-multi-bearer-tak-chat.md][artifact-5],
  the bench mule joined as a third node over a VXLAN tunnel (an **emulated**
  bearer), two hops to pi-mule-1 through pi-mule-2, and a real iTAK <-> WinTAK
  exchange across a 2.4 GHz access point, the tunnel and 802.11s; tier deferred,
  throttled nodes, no capacity or failover figure.
- [2026-12-19-ftx-5-ghz-against-2-4-ghz-through-three-walls.md][artifact-6], the
  802.11s link on both bands at one indoor spot, and the link ranking
  `os/ftx-2027-iec/ftx_mesh.py` uses, in virtual links; tier deferred,
  node-local, one spot.
- [Physical infrastructure-WiFi trial][wifi-trial], shared evidence for the
  Linux/radio boundary; not selected 802.11s qualification.
- [2026-10-10-awus036acm-one-hop-mesh-card.md][card-1], a bench card, not a
  result: one-hop 802.11s, SAE and batman-adv between the two Pi 4Bs on the two
  ALFA AWUS036ACM adapters. Not yet run.

[artifact-1]: 2026-09-14-mesh-multihop-latency-hwsim.md
[artifact-2]: 2026-09-14-voice-data-contention-hwsim.md
[artifact-3]: 2026-10-11-two-node-80211s-batman-real-radio.md
[artifact-4]: 2026-10-17-two-bearer-failover-80211s-and-wired-vlan.md
[artifact-5]: 2026-10-18-third-node-over-vxlan-and-multi-bearer-tak-chat.md
[artifact-6]: 2026-12-19-ftx-5-ghz-against-2-4-ghz-through-three-walls.md
[card-1]: 2026-10-10-awus036acm-one-hop-mesh-card.md
[wifi-trial]: ../TBR-LINUX-01/2026-10-01-infrastructure-wifi-prototype.md

This directory exists before the work does, deliberately. The closure gate is
written in the trade file before evidence is gathered, so the result cannot be
graded against a standard invented after seeing it.

## What belongs here

Read the **Closure evidence** and **Closure gate** sections of the trade file
named above. Those sections are transcribed from the SAD and are authoritative;
this file does not restate them, so that the two cannot drift apart.

Every artifact follows the naming and recording rules in
`docs/evidence/README.md`:

- `YYYY-MM-DD-<what>-<node-or-configuration>.<ext>`
- Measurements record instrument, date, node, image build, configuration,
  ambient conditions, and who took them.
- Vendor datasheets go in `datasheets/` with a `.SOURCE.md` recording the
  URL, retrieval date, and document revision. Archive them when you cite them;
  vendors delete PDFs. SAD section 34 is the program's external source register.
- Nothing real: no deployment location, member identity, callsign, credential,
  or operational capture. Strip photograph metadata. See `SECURITY.md`.

**Requires hardware:** Requires at least two nodes with the candidate high-rate radio. The prototype

## Closing

Evidence here is necessary and not sufficient. SAD section 30.2: a TBR closes
only when its listed evidence exists, **the named owner accepts the evidence**,
and the resulting architecture decision is entered into the persistent ADR
register.

Closing a trade whose named owner is still `TBD-SRR` is not possible, because
there is nobody to accept the evidence. This trade's owner was named on
2026-10-02, so that bar is cleared; it says nothing about whether the evidence
below meets the gate.
