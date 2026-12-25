---
id: FML-ADR-092
title: Small data may cross HaLow, and maps and large files wait for Wi-Fi or a cable
status: SELECTED
date: 2026-12-22
supersedes: FML-ADR-091
superseded-by: none
trades: [TBR-RF-01]
verification: TBD
---

# FML-ADR-092 Small data may cross HaLow, and maps and large files wait for Wi-Fi or a cable

## Context

`FML-ADR-091` kept both maps and the reference-point package off HaLow. The
package is 32 MB at most (`ftx_places.MAX_BYTES`), a few minutes at 1 Mbit/s,
while a map store is up to 25 GB. It also left one path unlimited: the standby's
copy of the TAK host held every file phones had uploaded, so one large upload
delayed the accounts and points made after it, over any link.

It left the choice between radios and a cable to batman-adv. BATMAN_IV scores
a link by the messages lost on it, not by its speed, so a clean radio link and a
cable tie, and so do HaLow and the Wi-Fi mesh, although HaLow is much slower.

## Decision

On 2026-12-22 the Program Owner directed that 2.4 GHz is the baseline between
nodes, that a cable is the path used when two nodes have one, and that files
over 50 MB move only over 2.4 GHz or a cable. Asked the same day, the Program
Owner chose that pins, notes, positions, chat and the places package may use
HaLow. On 2026-12-25, before any node had run the 2.4 GHz mesh, the Program Owner
kept it on 5 GHz, shown that 2.4 GHz carried about a tenth or less of the
throughput on the bench. The rules below hold for the Wi-Fi mesh on either band.

1. **Maps**, of any size, shall be copied from another node only while the best
   route to it leaves by the Wi-Fi mesh radio or the Ethernet uplink. An unknown
   route holds them back.
2. **Any other file over 50 MB** shall not be copied while that route leaves by
   HaLow. An unknown route does not hold it back, because a standby without its
   copy cannot take over with everything.
3. **Places, accounts, points and messages** may use any of the three.
4. Each check is made before a file and again during it, at least every 64 MiB
   for a map and 16 MiB for an upload.
5. **Uploads are copied one by one, after the accounts and points**, so no file
   holds those back. The TAK host accepts uploads of 50 MB at most.
6. **Each mesh radio carries a batman-adv hop penalty and the cable none, and
   HaLow's is the larger**, so the order between two nodes is a direct cable, the
   Wi-Fi mesh, then HaLow. HaLow takes over when the Wi-Fi link loses much of its
   traffic, not only when it is gone.

LoRa carries no IP (`FML-ADR-026`), so none of this applies to it. A node with
its own internet may still download a map area itself.

## Status

`SELECTED`, by the Program Owner's direction of 2026-12-22.

## Consequences

- A node joined only by HaLow gets places but no maps. The setup page's notes say
  which is waiting and why.
- A takeover while a large upload is waiting loses that file, not accounts or
  points. The restore says how many were missing.
- A phone cannot send a file over 50 MB through the TAK server on any link,
  because the node cannot tell which link another phone will fetch it over.

## Accepted cost

- **Only the first hop is checked**, as before: a route whose first hop is Wi-Fi
  and whose later hop is HaLow passes. `UNVERIFIED` on three nodes or more.
- **The penalty applies to all traffic**, and over several hops a longer cable
  route can lose to one radio hop.
- **How much loss moves traffic to HaLow is a judgement** (`HALOW_PENALTY` in
  `ftx_mesh.py`), tried on simulated links only. Changing over too late leaves
  phones on a poor Wi-Fi link; too early gives up its speed.
- **5 GHz reaches less far than 2.4 GHz.** Which band is better in the field stays
  open in `TBR-RF-01`, until the range walk (O-26).

## Fallback

`mesh_channel` in `os/ftx-2027-iec/owner-decisions.yml` moves the mesh to
2.4 GHz (channel 11 is the one the access points then leave free). `PLACE_COPY_BEARERS` in `ftx_setup.py` and `HALOW_MAX_BYTES` in
`ftx_uploads.py` hold the two HaLow rules.

## Superseded by

None.

## Verification dependency

`TBD`. Unit tests, the simulated-radio run
(`test/ftx-2027-iec/mesh-hwsim.sh`), the choice between radios
(`test/ftx-2027-iec/radio-preference.sh`) and the large-file run
(`test/ftx-2027-iec/large-file-path.py`) are `SIMULATED`. The owner test that would
confirm it: on two nodes, plug in a cable and see traffic move to it, unplug it
and see traffic go on; then with HaLow alone, see a point and the places arrive
while an upload over 50 MB waits. `TBR-RF-01` defines the bench.
