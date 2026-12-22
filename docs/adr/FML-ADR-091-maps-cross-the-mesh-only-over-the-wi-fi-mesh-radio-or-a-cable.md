---
id: FML-ADR-091
title: Maps cross the mesh only over the Wi-Fi mesh radio or a cable
status: SUPERSEDED
date: 2026-12-21
supersedes: none
superseded-by: FML-ADR-092
trades: [TBR-RF-01]
verification: TBD
---

# FML-ADR-091 Maps cross the mesh only over the Wi-Fi mesh radio or a cable

## Context

A node's maps are large: the FTX 2027 setup pulls up to the 25 GB card limit
(`os/ftx-2027-iec/ftx_setup.py`), and an access node that has no internet copies
the host's stores across the mesh (`ftx_setup.py sync`). On 2026-12-14 the
Program Owner chose that such a node copies the host's stores over HaLow.

A node can reach the host by three bearers: the 2.4/5 GHz Wi-Fi mesh radio
(`FML-ADR-025`, high throughput, short range), the HaLow radio (long range, low
throughput, `TBR-RF-01`), and an Ethernet cable, which is how a client first
joins the host. LoRa carries no IP (`FML-ADR-026`). A multi-gigabyte copy over
HaLow holds that link, and the TAK traffic sharing it, for hours to days, and
HaLow is the bearer the program keeps for range when Wi-Fi is out of reach.
CONOPS section 40 already prefers high-throughput IP for large files.

batman-adv joins the bearers under one interface (`bat0`), so the copy itself
cannot pick a bearer; the route does. What a node can see is its next hop and the
interface the best route to the host leaves by, not the path beyond it.

## Decision

On 2026-12-21 the Program Owner directed that maps and the reference-point
package move between nodes only over the 2.4/5 GHz Wi-Fi mesh, never over HaLow,
LoRa or a WAN overlay. Asked the same day whether an Ethernet cable counts, the
Program Owner chose that it does.

A node shall copy a map store from another node only while the best route to
that node leaves by the Wi-Fi mesh radio or the Ethernet uplink. It shall check
before each store and at least every 64 MiB during a copy, and shall stop,
keeping the part copied, when the route leaves by any other interface or cannot
be read. A node with its own internet may still download the same area from the
map source itself; that crosses no mesh link.

## Status

`SUPERSEDED` by `FML-ADR-092` on 2026-12-22. Selected by the Program Owner's
direction of 2026-12-21, it supersedes the
HaLow copy rule of 2026-12-14, which was a recorded choice and not an ADR.

## Consequences

- An access node joined to the host only by HaLow gets no maps from it. It shows
  why in `sync-waiting.txt` in its setup state directory, and copies once a Wi-Fi
  mesh or cable path exists. The deployment guide tells the deployer to stage
  maps with the nodes side by side, or by cable, before they spread out.
- The setup wizard reads the route through `ftx_mesh.py`, which runs as root
  every 10 s and writes the interface of the best route to the host to
  `/run/fml-ftx/route-to-host.json`; batman-adv's originator and translation
  tables need `CAP_NET_ADMIN` to read (`net/batman-adv/netlink.c`,
  `GENL_UNS_ADMIN_PERM`), which the wizard's user does not have.
- A copy that stops part way resumes by HTTP range request on the next run, so
  a Wi-Fi link that comes and goes costs time, not the bytes already copied.

## Accepted cost

- **Only the first hop is checked.** A route whose first hop is Wi-Fi or cable
  and whose later hop is HaLow passes. Closing that needs the path, which
  batman-adv does not show a node; it is `UNVERIFIED` on any line of three nodes
  or more.
- **The route is batman-adv's, not the copy's.** BATMAN_IV chooses by link
  quality, not throughput, so with both radios up it can route to the host over
  HaLow, and the maps then wait although Wi-Fi is in range. A per-interface hop
  penalty would bias routing toward Wi-Fi, but it changes the path of all TAK
  traffic; it is left to `TBR-RF-01`.
- Nodes deployed out of Wi-Fi range of every node holding the maps, with no
  internet, have only what they were given before they left.

## Fallback

If HaLow proves able to carry a copy without harming TAK traffic (measured under
`TBR-RF-01`, O-15), a superseding ADR can admit HaLow with a rate limit. The
check is one set of bearer names (`MAP_COPY_BEARERS` in `ftx_setup.py`), so the
code change is small.

## Superseded by

`FML-ADR-092`.

## Verification dependency

`TBD`. The unit tests in `test/unit/test_ftx_setup.py` and
`test/unit/test_ftx_mesh.py` are `SIMULATED`: they replace batctl and the route
with fakes and a batctl capture from `mac80211_hwsim`. Nothing has run on real
radios. The owner test that would confirm it: an access node joined by Wi-Fi
copies; the same node with its Wi-Fi mesh radio removed and HaLow up writes the
waiting note and copies nothing; restoring Wi-Fi finishes the copy from where it
stopped. `TBR-RF-01` defines the radio test bench it runs on.
