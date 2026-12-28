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
| Meshtastic, same channel settings | None new: the LoRa radios we have | An area, from signal strength at many places | Yes, by radio ID |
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
3. **Meshtastic area on the map**, for radios we own.
4. **Wi-Fi and Bluetooth ESD** with a directional antenna, and drone Remote ID.
5. **VHF and UHF:** first a person with the NESDR SMArt v5 and a directional antenna, typing a
   bearing into a page. Then a direction finder that sends bearings by itself.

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
- Whether the gateway's radio passes on packets from channels it has no key for.

## Questions for the Program Owner

1. Should an area appear on everyone's map at once, or on the administrator's first? Proposed: at
   once, marked unknown and as an estimate.
2. Which comes first after Meshtastic: Wi-Fi and Bluetooth, or VHF and UHF? Proposed: VHF and UHF
   by hand if search and rescue teams are the first customers, because the receiver is already
   owned.
