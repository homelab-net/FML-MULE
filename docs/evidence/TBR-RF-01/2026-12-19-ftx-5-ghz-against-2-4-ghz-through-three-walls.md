# 5 GHz against 2.4 GHz between two nodes through three walls

**Tier: deferred (real-hardware bench result; formal `HARDWARE-VERIFIED` held).**
Node-local: the radios' own counters and a TCP test, no independent instrument.

**Trade:** `TBR-RF-01`. **Date:** 2026-12-19, 19:37 to 19:40 MST.
**Taken by:** Cameron Zobrist, with Claude.
**Nodes:** `pi-mule-1` and `pi-mule-2`, Raspberry Pi 4B, `6.18.50+rpt-rpi-v8`,
`batman-adv 2025.4`, FTX build `fa03f5e`, plus the BB-51 clock fix on
`pi-mule-1`.
**Radios:** one ALFA AWUS036ACM (`mt76x2u`) per node, 802.11s with SAE, 20 dBm
reported. Stock antennas; their orientation was not recorded.
**Path:** about 50 feet (estimated) with three walls, indoors, Ethernet out.
**Access points during the test:** channel 6 on `pi-mule-2`, channel 1 on
`pi-mule-1`, each on the Pi's own radio beside the ALFA.

## Result

| | 5 GHz, channel 36, 80 MHz | 2.4 GHz, channel 11, 20 MHz |
| --- | --- | --- |
| Signal average at `pi-mule-1` | -60 dBm | -49 to -51 dBm |
| TCP from `pi-mule-2` | 113.9 Mbit/s | 6.7, 7.2 and 6.6 Mbit/s |
| TCP to `pi-mule-2` | 111.9 Mbit/s | 3.3 and 3.4 Mbit/s |
| 100 pings, simulated phones running | 0 % lost, 2.4 ms average | 0 % and 15 % lost, 15 and 39 ms average, 753 ms worst |

- Changing band on both nodes at once broke the mesh for about 10 s each way.
- A desktop on `pi-mule-2`'s channel 6 access point got 53 Mbit/s with the
  2.4 GHz mesh lightly used and 52 Mbit/s with it busy.
- All 977 messages sent between simulated phones during the test arrived, the
  latest 25 s after it was sent.

## What this does not establish

- **Range.** One spot, where 5 GHz still works well. Whether 2.4 GHz outlasts
  5 GHz further out is the question that matters, and it is untested.
- **Why 2.4 GHz was slow.** The signal was strong, so distance does not explain
  it. Other 2.4 GHz networks, and each node's own access point radio beside the
  ALFA, are likely causes. Neither was isolated.
- **2.4 GHz at 40 MHz**, which would overlap the phones' channels.

## Link order in virtual links

On `pi-mule-2`, pairs of network namespaces with two `veth` links each, one
losing packets (`tc netem`, both ways) and one clean. Which link carried the
route over 30 s, by the clean link's per-interface hop penalty:

| Loss on the preferred link | Penalty 0 | 64 | 100 | 128 |
| --- | --- | --- | --- | --- |
| 0 % | preferred | preferred | preferred | preferred |
| 5 % | clean | preferred | preferred | preferred |
| 20 % | clean | clean | mostly clean | preferred |
| 35 % | clean | clean | clean | mostly clean |
| 50 % | clean | clean | clean | clean |

With the preferred link losing everything, the route moved in 2 s at penalty 0
and 5 s at the others. `ftx_mesh.py` therefore gives HaLow 128. One run of
each; no radio was in it, so it says nothing about HaLow's own loss.
