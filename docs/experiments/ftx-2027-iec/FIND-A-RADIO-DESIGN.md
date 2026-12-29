# Find a radio (B-52): design for review

EXPERIMENTAL TRACK. Nothing here is built or tested. The Program Owner's direction, 2026-12-28:
find VHF, UHF, Wi-Fi, Bluetooth and sub-GHz radios with the MULE set, rule out our own people, and
put a zone or a possible contact on everyone's TAK map by itself. Search and rescue is the main
use.

## What has to change first

The baseline leaves this out today, so it starts with a change request and not with code:

- CONOPS v1.2 section 81 excludes an emitter location derived from a link report, persistent
  tracking of a non-participant, raw IQ and message content (`CCR-05`, `docs/NON-GOALS.md`).
- `FML-REQ-039`: a link report is not presented as the location of an emitter.
- The 2026-09-23 direction leaves out generic direction finding "unless separately authorized,
  legally reviewed, and justified". The Program Owner's direction above is the first of those.

**Proposed for the change request:** allow an estimated area, made from many measurements, labeled
as an estimate and citing them. Keep the other exclusions: no content, no raw IQ stored, no
cellular identity, no lasting track of someone who is not part of the mission. A search has a
named purpose and an end time, and only an authorized person starts one. A lawyer reviews it
before any sale.

## What each radio type needs

| Target | Equipment | What it can give | Can our own people be ruled out? |
| --- | --- | --- | --- |
| Meshtastic, our own channel | None new: the LoRa radios we have | An area, from signal strength at many places | Yes, by radio ID |
| Meshtastic, strangers on our channel setting | Probably none new, by the radio's log (see below). Otherwise a second LoRa radio | An area, from signal strength at many places | Yes, by radio ID |
| Other sub-GHz, 902 to 928 MHz | Receiver and directional antenna | A bearing by hand | Partly: our own radios are in this band too |
| Wi-Fi and Bluetooth | A small receiver with a directional antenna on an ESD | A bearing and an area, at short range | Yes for phones on our Wi-Fi, by address. Bluetooth: not yet known |
| VHF and UHF handhelds | The NESDR SMArt v5 we own and a directional antenna, or a five-channel direction finder such as KrakenSDR | A bearing by hand, or live bearings | Not by ID: analog voice carries none we can count on. Only by time and place |
| Drones that send Remote ID | A Wi-Fi and Bluetooth receiver | The place the drone itself reports. It can be faked | Yes, by its ID |

- **Meshtastic is the easiest.** Its packet header is not encrypted and holds the sender's number
  and the hop counts ([Meshtastic](https://meshtastic.org/docs/overview/mesh-algo/)). Only a
  packet heard directly counts: a relayed one has the relay's signal strength.
- **Signal strength is coarse.** One study of city LoRaWAN data got a median error of 204 m and a
  mean of 358 m ([arXiv:1908.05085](https://arxiv.org/abs/1908.05085)). Ours may be better or
  worse.
- **Directional Wi-Fi for search and rescue has been shown.** Wi2SAR finds a lost person's phone
  from a drone by signal strength and a lens antenna
  ([arXiv:2604.09115](https://arxiv.org/abs/2604.09115)). It imitates a network the phone knows.
  That transmits, so here it would need its own approval.
- **Phones hide.** They change their Wi-Fi and Bluetooth addresses and may be silent with the
  screen off, so a phone we have never met is hard to follow. A phone that joined our Wi-Fi is
  easier.
- **VHF and UHF work only while someone transmits.** A "hold the button for 10 seconds" call to a
  lost person helps. The antennas are large: half a wavelength is 1 m at 150 MHz and 0.33 m at 450
  MHz.
- **Two mules are not enough by signal strength.** They say which is nearer. An area takes three
  or more places, or one receiver that moves. Two bearings that cross give an area.

## When LoRa is the only path

**Listening still works.** VHF, UHF, Wi-Fi and Bluetooth have their own receivers, so they do not
depend on which path the mesh uses. LoRa only has to carry the result: time, place, band, bearing
and strength. The mule boils many measurements down to one report first.

- **The LoRa radio cannot do the listening for them.** It is tuned to one 915 MHz channel.
- **It shares airtime with positions.** The proposed limit is one position every 12 s for everyone
  together, so one bearing a minute would take one of five places.
- **The mule's own radio may hear strangers without relaying them.** A node's radio is set to
  `LOCAL_ONLY`, and the firmware then drops a broadcast it cannot decrypt before the gateway sees
  it (`RoutingModule.cpp`: "if (!maybePKI) return false;"). But firmware 2.7.26 first writes a
  "Lora RX" log line for every packet (`RadioLibInterface.cpp`), with the sender's number,
  strength, noise ratio and hop counts, and "encrypted" in place of the message. The setting
  `debug_log_api_enabled` sends the log to the gateway. Relaying stays as it is. The log also
  carries text the radio can read, so the gateway must keep only those lines. Tried on pi-mule-2's
  RAK4631 on 2026-12-28 for 150 s: the log named both packets that pi-mule-1's radio sent, marked
  "encrypted", with hop counts, noise ratio and -46 dBm, the same two the radio handed over the
  usual way. The setting was put back. No stranger's radio was heard, so that case is still from
  the source only.
- **If that fails:** a small change to the firmware, which is GPL-3.0 and would be ours to
  maintain, or a second radio set to `CLIENT_MUTE` and `ALL`. Setting the mule's own radio to
  `CLIENT_MUTE` would hear strangers too, but it would stop relaying our own people.
- **It hears one channel setting at a time,** and nothing while the mule itself sends.
- **Someone reached only by LoRa** would get the marker, not the shaded area.

## Who can report

- **Another mule:** by itself, once this is built. It needs the same software and nothing set by
  hand.
- **A person in TAK, today:** by hand. A marker or a drawing with a note, such as "UHF voice,
  bearing 240", reaches everyone who is connected. Over LoRa, only the marker is built to cross.
- **A person's own Meshtastic radio:** not by itself. As far as we know, neither TAK nor the
  Meshtastic app sends the strength of what the radio hears to the TAK server. It would take an
  ATAK plugin or an app of our own, and iTAK is not known to take plugins.

## From measurements to the TAK map

1. Each mule, ESD or walker reports a small record: time, its own place, band, radio ID if there
   is one, signal strength, and a bearing with its error if it has one. No audio and no content.
2. Records cross the mesh to the TAK host. They are small enough to try over LoRa, so a VHF
   bearing can come from a mule with no IP link. They share the airtime limit with positions.
3. The host drops known radios: the exercise's Meshtastic IDs and the phones on our Wi-Fi. For VHF
   and UHF it can only mark a result "may be ours" when a team member is inside the area.
4. The host works out an area from what is left, and sends it to everyone as CoT (`FML-ADR-085`).

| What we have | What TAK shows |
| --- | --- |
| Heard by one or two places, no bearing | No mark on the map. A line on the administrator page: "heard near mule-2" |
| One bearing | A line from the sensor, with its error |
| Three or more places, or crossing bearings | A shaded area and one **unknown** marker: "Possible radio, UHF, 14:32" |
| Drone Remote ID | An unknown marker at the place it reports, named "reported by the drone" |

The marker is never friendly or hostile by itself: a person decides that. It shows the size of the
area, how many measurements made it and their age, and it goes stale when nothing new is heard. A
known false match can be dismissed for everyone.

## Order of work, each step only if the one before it works

1. **Range walk (O-26):** record signal strength against place for a radio we put out ourselves.
   Work out the area afterward and measure how far off it is. No new equipment, nothing on the
   map.
2. **Change request and legal review.**
3. **Meshtastic area on the map**, for radios we own, then strangers.
4. **VHF and UHF:** first a person with the NESDR SMArt v5 and a directional antenna, typing a
   bearing into a page. Then a direction finder that sends bearings by itself.
5. **Wi-Fi and Bluetooth ESD** with a directional antenna, and drone Remote ID.

**Software that exists.** A converter already sends [KrakenSDR bearings to
TAK](https://www.rtl-sdr.com/a-krakensdr-to-tak-interface-converter/), one line at a time. Most
TAK apps do not cross bearings, so the host has to.
[DragonSync](https://github.com/alphafox02/DragonSync) (Apache-2.0) sends drone Remote ID to TAK.
KrakenSDR's direction-finding software is [GPL-3.0](https://github.com/krakenrf/krakensdr_doa),
which matters for a product that is sold.

## Not known yet

- How a mule's own transmitters affect a receiver beside it. An ESD probably has to stand apart.
- How each sensor learns which way it points. A bearing is only as good as its compass.
- Whether iTAK draws the shaded area. The marker is there in case it does not.
- Whether the radio's log keeps up when the channel is busy, and what it costs the gateway.

## Decided by the Program Owner, 2026-12-28

1. An area appears on everyone's map at once, marked unknown and as an estimate.
2. After Meshtastic come VHF and UHF, then Wi-Fi and Bluetooth.
