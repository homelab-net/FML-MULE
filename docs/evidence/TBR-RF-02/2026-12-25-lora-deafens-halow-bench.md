# LoRa on 919.875 MHz interrupts HaLow on 925 MHz; on 902.875 and 906.875 MHz it did not

**Trade:** `TBR-RF-02`.
**Date:** 2026-12-25, 15:31 to 20:32 local time; result 4 on 2026-12-26, 07:10 to 08:51.
**Taken by:** a Claude Code session for the Program Owner, over SSH.
**Status of this artifact:** `MEASURED` on one bench, as counts of lost packets and
messages. It is **not** a sensitivity figure and does not meet the closure gate:
antenna type, separation, orientation and enclosure were not recorded.

## Question

HaLow alone between two nodes lost TAK traffic in the first one-hour soak. Why?

## Setup

| Item | Value |
| --- | --- |
| Nodes | Two Raspberry Pi 4s, Raspberry Pi OS trixie, FTX branch at `541daa4`, with the HaLow MTU set to 1500 |
| HaLow | Heltec HT-HC01P V2, driver 1.17.9 with this repository's patch, channel 46, operating class 2: 924 to 926 MHz |
| LoRa | One Meshtastic radio on each node by USB, firmware 2.7.26, LongFast (250 kHz), 30 dBm set in both |
| Region profile | `us-915` |
| Other links | The ALFA Wi-Fi mesh off and no cable, so only HaLow joined the nodes |
| Load | `test/ftx-2027-iec/load_run.py`, 5 simulated people sending positions and chat, some through a relay on the second node |
| Probe | On each node, one ping a second to the other node, and one mesh-level ping |

The host's supply was under-voltage in most of the runs. The second node's was not in
any of them, and both lost packets alike.

## Result 1: the outages follow LoRa

Probe, in one run. "Outage" is more than 2.5 s without an answer.

| LoRa | Pings unanswered, host / second node | Outages | Longest |
| --- | --- | --- | --- |
| 919.875 MHz, 13 min | 128 of 870 / 130 of 879 | 20 / 20 | 22 s |
| Gateways stopped, 8 min | 0 of 499 / 0 of 500 | none | none |

In the first part 6.7% of pings were lost within 3 s of a LoRa send, and 0.7% were lost
12 to 25 s after one.

## Result 2: moving LoRa away stops them

One continuous load, with both LoRa radios moved and moved back. Nothing else changed.

| LoRa | Gap between the two signals | Pings unanswered, host / second node | Outages | Longest | LoRa messages heard by the second node |
| --- | --- | --- | --- | --- | --- |
| 902.875 MHz (slot 4), 9.5 min | 21 MHz | 0 of 569 / 1 of 569 | none | none | 47 |
| 919.875 MHz (slot 72), 9.5 min | 4 MHz | 83 of 601 / 83 of 596 | 10 / 10 | 21 s | 42 |
| 902.875 MHz (slot 4), 9.5 min | 21 MHz | 0 of 569 / 1 of 569 | none | none | 43 |

## Result 3: TAK deliveries

| Run | LoRa | Deliveries lost | Unplanned cut-offs | Longest gap |
| --- | --- | --- | --- | --- |
| One hour | 919.875 MHz | 21 of 251 | 7 | 124.5 s |
| 8 min | 919.875 MHz | 17 of 90 | 0 | 58.2 s |
| 10 min, no probe | 919.875 MHz | 0 of 113 | 0 | 30.9 s |
| One hour | Gateways stopped | 0 of 716 | 0 | 11.8 s |
| One hour | 902.875 MHz | 0 of 712 | 0 | 12.2 s |

In the last hour, with LoRa on 902.875 MHz, the probe had 3 of 3,645 and 7 of 3,647
pings unanswered and one outage of 5 s. LoRa sent 329 messages in that hour and the
second node's radio heard 321 or more.

TAK repeats what is not acknowledged, so a short outage shows as a delay and not a loss.
The probe is the better measure. During the first hour the test tool's own relay stopped
at 15:49 after one failed connection, which locked out the people sent through it. It is
fixed, and that hour's loss count is therefore too high. The cut-offs that stopped the
relay were real.

## Result 4: 906.875 MHz, the public mesh's frequency (2026-12-26)

Same bench and load. Both nodes were on `caab933`, which sets slot 20, sends at the same
30 dBm and relays only our own packets. Each radio's settings were read back.

One continuous load, with both radios moved and moved back:

| LoRa | Gap between the two signals | Pings unanswered, host / second node | Outages | LoRa messages the host sent |
| --- | --- | --- | --- | --- |
| 906.875 MHz (slot 20), 10 min | 17 MHz | 0 of 599 / 1 of 599 | none | 53 |
| 902.875 MHz (slot 4), 10 min | 21 MHz | 0 of 599 / 1 of 599 | none | 54 |
| 906.875 MHz (slot 20), 10 min | 17 MHz | 0 of 599 / 1 of 599 | none | 55 |

That load, 37 minutes in all, lost 0 of 438 TAK deliveries, with no cut-off.

Then one hour on 906.875 MHz. The marks were set before it ran:

| Mark | Result |
| --- | --- |
| No TAK delivery lost | 0 of 716, no cut-off, longest gap 12.4 s |
| No HaLow outage over 5 s | None over 2.5 s; 6 of 3,669 and 6 of 3,670 pings unanswered |
| No card errors | None in either node's kernel log |
| LoRa crosses both ways | Host to second node: 331 messages sent, 324 TAK packets and 61 heartbeats heard. Second node to host: a position a minute, 57 passed on to TAK |

In that hour the second node's gateway was stopped and its radio used as a person's
radio (`pli` packets a minute on our own channel), so that both radios sent. The host's
supply was under-voltage.

How busy the public frequency was, and whether a public radio relayed anything, was not
measured.

## Same bench, same day: the largest packet, sign-up and the ALFA link

These are other results from that day, kept here because the setup is the one above.

| Check | Result |
| --- | --- |
| 40 pings of 1,472 bytes over HaLow, its MTU at 1560 | 0 answered |
| 60 of the same, HaLow MTU at 1500 | 60 answered |
| Simulated phone over HaLow alone, `onboarding_run.py` from the second node's Wi-Fi | 33 of 33 checks |
| ALFA link turned on and off, 5 changes, both links otherwise up | In use 7 to 13 s after turning on, HaLow about 2 s after turning off, no silence over 0.7 s |

At 1560 the kernel log of the sending node had `morse_pageset_write Data larger than
pagesize: [1634:1632]` for each full packet. Only unicast pings were tried.

## What it does and does not show

- It shows that these LoRa radios on 919.875 MHz interrupt HaLow on this bench, and that
  a gap of 17 MHz or more was enough to stop it here.
- It does not say how: strong nearby signals can overload a receiver, and a transmitter
  also makes noise beside its own channel. Nothing here separates the two.
- It does not show the reverse, what HaLow does to LoRa reception, which is this trade's
  own question.
- It does not cover other radios. A person's own LoRa radio close to a node is the
  same threat at the old frequency, and was not tried.
- The enclosure puts the antennas at other distances. Repeat this there.

## Ruled out on the way

- **802.11s path loss.** During an outage the HaLow peer stayed established, and frames
  sent directly to it failed too. `mesh_nolearn=1` on both nodes changed nothing and was
  put back.
- **The ALFA link or a cable carrying the good runs.** Neither was up.
