# HaLow channel width and the driver's rate control, simulated

**Date:** 2026-12-20. **Status:** `SIMULATED`. No radio transmitted; nothing
here is a range, sensitivity or throughput measurement. **Trade:** TBR-RF-02
owns the HaLow default channel (`regions/us-915/profile.yml`,
`halow.default_channel: TBD`); the "no high-rate bearer" option is TBR-RF-01's.

## Question

Can a HaLow mesh on the Heltec HC01P V2 trade throughput for range by itself,
so that one operating channel width serves both near and far nodes? Or is the
width a choice the deployment has to make?

## What was read

Morse Micro's driver at the commit the HAT bundle builds
(`os/ftx-2027-iec/halow-hat/build-bundle.sh`, `DRIVER_COMMIT`
`7a636e45833a5855bab20da72eb037562578c866`, "Morse Micro package release
1.17.9"), and its rate-control submodule `mm_rate_control`. The FTX build sets
`CONFIG_MORSE_RC=y`, so the rate control is MMRC, not Minstrel (`mac.c`, at
`morse_rc_init`).

1. **Unicast can step down in width per packet.** `rc.c` `morse_rc_sta_add`
   gives every peer a rate table holding every width from the operating width
   down to 1 MHz ("Configure STA for support up to 8MHZ": `op_bw_mhz` halved to
   1). The rate control picks width and MCS together for each frame.
2. **Broadcast and multicast do not.** `mac.c`, before `morse_mac_fill_tx_info`:
   "Mesh and IBSS modes currently do not need to interoperate and prefer full
   bandwidth." Frames with no station, and non-QoS-data frames, take the basic
   rate (`rc.c` `morse_rc_use_basic_rates`), which `morse_rc_sta_fill_basic_rates`
   sets to MCS0 at that full width. batman-adv's OGMs are broadcast, so in a
   mesh the routing layer hears its neighbours at MCS0 across the whole
   operating width, whatever the unicast rate control could reach.
3. **Multicast can follow the weakest peer, if enabled.** With the module
   option `enable_mcast_rate_control` (default off; `morse_mac_init_mcast_rate_ctrl`
   accepts a mesh interface), multicast uses the lowest "best rate" among
   peers. Beacons and peering frames are not covered by it as far as this
   reading goes.
4. **MCS10 is off by default and is the driver's, not the rate control's.**
   MMRC never samples MCS10 (`mmrc.c`: `if (random.rate == MMRC_MCS10)
   continue;`). The driver adds it with the module option `mcs10_mode`
   (`mac.c` `morse_mac_apply_mcs10`: 0 off, the default; 1 forced, every
   1 MHz MCS0 becomes MCS10; 2 auto, later 1 MHz MCS0 retries become MCS10).
   The HAT installer writes only `bcf` and `country`
   (`install-on-pi.sh`), so the FTX build runs with MCS10 off.

## What was run

The rate control itself, unmodified, compiled in user space with a small shim
(`2026-12-20-halow-width-rate-control-sim-osal.h`) and driven by a harness
(`2026-12-20-halow-width-rate-control-sim.c`) that gives it the same feedback
the driver does: the chain it chose, then the total attempts
(`rc.c` `morse_rc_sta_set_rates`). The harness also applies the driver's
`mcs10_mode` to each chain. One peer, 1000-byte unicast frames, 60 s of
simulated time per case, the last 30 s measured, three seeds, median shown.
`2026-12-20-halow-width-rate-control-sim.py` fetches the pinned driver,
builds both and reprints `...-sim-results.txt`; a second run from a clean
fetch printed the same table.

The link model is an **estimate** and the weakest part of this record:

- signal to noise at width *b* = signal to noise at 1 MHz − 10·log10(*b*);
- packet error per MCS on a logistic curve, 50% at 2, 5, 7.5, 10.5, 14, 18,
  19.5 and 21 dB for MCS0 to 7 and −1 dB for MCS10 (MCS0 sent twice), about
  2 dB from 90% to 10% error;
- optional slow fading, a Gaussian of 3 dB every 50 ms;
- airtime per attempt = payload over the 802.11ah PHY rate plus 900 µs at
  1 MHz or 500 µs wider (preamble, ack, backoff);
- `max_retries` 2 per rate, as `MMRC_MAX_CHAIN_ATTEMPTS`; the card's real
  value comes from firmware and was not read.

## Results

Goodput in kb/s, no fading, by signal to noise at 1 MHz (dB). Full tables,
with 3 dB fading, are in `...-sim-results.txt`.

| Width, MCS10 | −2 | 0 | 2 | 4 | 6 | 10 | 14 | 22 | 30 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 MHz, off | 0 | 5 | 139 | 271 | 315 | 804 | 1043 | 2044 | 2243 |
| 2 MHz, off | 0 | 5 | 145 | 273 | 461 | 1149 | 1712 | 3406 | 4622 |
| 4 MHz, off | 0 | 5 | 140 | 271 | 459 | 1151 | 2310 | 5266 | 7303 |
| 8 MHz, off | 0 | 5 | 138 | 270 | 470 | 1121 | 2402 | 6680 | 9307 |
| 2 MHz, auto | 7 | 119 | 146 | 171 | 211 | 1149 | 1712 | 3406 | 4622 |
| 8 MHz, auto | 9 | 124 | 145 | 168 | 206 | 1121 | 2402 | 6680 | 9307 |

1. **For unicast, a wide channel costs nothing at the edge.** At every weak
   level a 2, 4 or 8 MHz channel delivered what a 1 MHz channel did, by falling
   to 1 MHz MCS0, and at strong levels it delivered 2 to 4 times more. In this
   model the rate control already makes the trade the program asked about, per
   peer and per frame, with no channel change.
2. **MCS10 auto moves the unicast edge by about 2 dB** (about 120 kb/s at 0 dB,
   where off delivers 5), at a cost: between about 4 and 8 dB it delivered up to
   about 2.3 times less, because failed MCS0 frames retry at the slower
   MCS10. Forced is worse in that band. With fading, auto's gain at the edge mostly goes.
3. **A 1 MHz channel was not clearly better anywhere.** At the very edge with
   fading it was ahead by a few tens of kb/s at most, and between 6 and 14 dB it
   was sometimes well behind a wider one. That dip comes from the rate control's
   handling of a one-width table and was not studied further.
4. **The library trips its own assert** when its sampling draws the row one
   past the table (`osal_mmrc_random_u32` is inclusive); it then uses row 0.
   Seen only with an 8 MHz table. The kernel build would `WARN_ON_ONCE`.

## What it means for the width

The unicast result is not the whole answer, because of reading 2. With
multicast rate control off (the default), batman-adv's OGMs, ARP and ATAK's
multicast all go at MCS0 across the full operating width. Under this model's
thresholds, broadcast at MCS0 needs about 5, 8 and 11 dB at 1 MHz equivalent
for 2, 4 and 8 MHz, against about 2 dB for unicast's 1 MHz MCS0. So batman-adv
would lose a neighbour about 3, 6 or 9 dB before unicast could no longer carry
it. That is about 1.2, 1.5 and 1.8 times less ground range at a path-loss
exponent of 3.5 (an estimate). **The operating width sets the mesh's reach;
the rate control sets the speed within it.**

So, as far as source and simulation go:

- **2 MHz** loses about 3 dB of mesh reach against 1 MHz and roughly doubles
  the speed of strong links. It is the Program Owner's FTX choice (channel 46,
  operating class 2, 2026-12-18) and stays the provisional one.
- **A wide channel that is also a long-reach channel** depends on
  `enable_mcast_rate_control` working in a batman-adv mesh, and on beacons and
  peering reaching as far as unicast does. Neither has been tried.
- **BATMAN IV ranks links by loss, not rate** (`FML-ADR-053`). A link the rate
  control has dropped to 1 MHz MCS0, about 140 kb/s here, looks as good to it
  as a 9 Mb/s link.

## Not tested, and what would test it

No mesh, no batman-adv, no firmware, no RF. The conducted bench test added to
owner test O-15 (`os/ftx-2027-iec/halow-hat/README.md`, step 9) measures, on
the two HATs through attenuators:

- the attenuation at which the peer drops, at 1, 2 and 4 MHz;
- whether unicast really steps down in width in mesh mode (the rate-control
  table in debugfs shows width and MCS per peer);
- whether batman-adv drops the neighbour before unicast fails, and whether
  `enable_mcast_rate_control=1` and `mcs10_mode=2` change that;
- TAK traffic near the drop point, and LoRa reception while HaLow transmits.
