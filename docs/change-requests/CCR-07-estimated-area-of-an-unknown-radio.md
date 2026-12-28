# CCR-07 Estimated area of an unknown radio

**Type:** CONOPS change request
**Status:** `OPEN`. Drafted for the Program Owner's review. Not accepted, and nothing is built.
**Target version:** the CONOPS issue after v1.2
**Sections affected:** 28A, 49, 78, 79, 81, 85
**Raised by:** the Program Owner's direction, 2026-12-28 (FTX backlog B-52)
**Decision:** none. How it is built is left to later trades.

## Statement

The Program Owner wants mules, sensors (ESDs) and people to find a radio that is not ours, and
to have the area it is probably in appear on every member's TAK map. Search and rescue is the
main use: a lost person's handheld, phone or mesh radio. The order given is Meshtastic first,
then VHF and UHF, then the rest.

CONOPS v1.2 excludes this. This request proposes the narrowest change that allows it.

## 1. Sections affected

- A new section after 28A, numbered at reissue: the estimated area of an unknown radio.
- Section 81: one exclusion is narrowed. The other five from `CCR-05` stay as they are.
- Section 49: direction finding becomes an optional sensor, off unless the mission turns it on.
- Section 78, 79 and 85: one criterion and one row for each new `[SHALL]`.

## 2. Current text

Section 81 lists as out of scope:

- "interception of communications content not addressed to the mission;"
- "persistent tracking of a third party who is not a mission participant;"
- "collection of raw IQ;"
- "an emitter location derived from a link report;"
- "collection of credentials from an observed network;"
- "collection of a cellular identity, including an IMSI;"

Section 28A says a report that a link was heard is not presented as the location of an emitter
(`FML-REQ-039`). The 2026-09-23 direction leaves out "generic direction finding" and "precise
emitter geolocation" unless "separately authorized, legally reviewed, and justified."

## 3. Proposed text

### Estimated area of an unknown radio

[SHALL] A search for an unknown radio shall name its purpose, its bands, the team it is for and
the time it ends. Only a person with authority to task a sensor shall start one.

[SHALL] An estimated area shall be made from bearings, or from measurements at three or more
different places. One report that a radio was heard shall not be shown as a place on the map.

[SHALL] An estimated area shall be shown as an estimate, with its size, the time of its newest
measurement and the number of measurements. It shall not be shown as a confirmed location, as a
confirmed identity, or as friendly or hostile, unless a person marks it so.

[SHALL] A radio known to belong to a mission participant shall be left out. Where a kind of radio
carries no identity, the area shall say that it may be a participant's.

[SHALL] A search shall only listen. It shall not transmit to make another radio answer, and shall
not imitate a network.

[SHALL] A search shall not record, decode or present what was said or sent. Signal samples shall be
used to measure strength or direction and then discarded.

[SHALL] When a search ends, its measurements and areas shall be deleted after the time the mission
profile sets, unless an authorized person keeps them as part of the rescue record. That choice
shall be recorded.

### Section 81

"an emitter location derived from a link report" becomes:

"an emitter location derived from a link report, except the estimated area of an unknown radio
that a named search allows;"

## 4. What this request deliberately does not say

- It does not allow message content, raw IQ kept, credentials, cellular identities or lasting
  tracks of people outside the mission.
- It does not change section 28A. One link report is still not a location.
- It does not choose a receiver, an antenna, a method, a wire format or a TAK marker.
- It does not enter the January 2027 exercise. There, only the strength of our own radio is
  recorded, against its own position, and nothing is shown on the map.
- It does not cover direction finding of a radio that is transmitting on purpose for a rescuer to
  find, such as a distress beacon. That has its own services and rules.

## 5. Operational rationale

A search team that knows which hillside a handheld is on has a smaller search. The mules, the mesh
and TAK already carry small reports and show areas to everyone. The danger is false confidence: a
sharp point on the map sends people to the wrong place. The text above therefore asks for an area,
its age and its size, and rules out a mark from one report.

The same tool can follow people who did not agree to it. The named purpose, the end time, the
deletion and the limit on who may start one are there for that reason.

## 6. Legal review

Not done. Before acceptance, or at the latest before anyone outside the program uses it, a lawyer
should answer at least:

1. Which rules on receiving other people's radio signals apply to signal strength, bearing and a
   packet's unencrypted header, with no content kept?
2. Does a search and rescue purpose, or a public agency as the customer, change that?
3. What may a product sold to private buyers do that one sold to agencies may, and the reverse?
4. Do export rules on direction-finding equipment apply to the finished product?

## 7. Downstream documents, if accepted

| Document | Change |
| --- | --- |
| CONOPS | Reissued with section 3's text. v1.2 stays the historical copy. |
| `docs/NON-GOALS.md`, `THREAT_MODEL.md` | The narrowed exclusion, and misuse of a search as a threat. |
| `docs/verification/requirements.md` | One row for each `[SHALL]`. |
| Trades | One for how an area is worked out and shown, and one for the VHF and UHF receiver. |
| `mule/` | No change by acceptance alone. |

## 8. Verification impact

| `[SHALL]` | Method |
| --- | --- |
| Purpose, bands, team and end; authority | Demonstration: a search missing one is refused, and so is a person without authority. It stops at its end time. |
| Bearings or three places | Demonstration: reports from two places without bearings put nothing on the map. |
| Shown as an estimate | Inspection on ATAK and iTAK: size, age and count are there, and the marker is unknown. |
| Participants left out | Demonstration with a participant's Meshtastic radio, phone and handheld. |
| Only listens | A receiver beside the sensor hears nothing from it during a search. |
| No content | Inspection of the stored records. |
| Deleted at the end | Demonstration: gone after the set time, or kept with a record of who chose it. |

How close an area comes to the real place is measured, not promised. The first measurement is the
range walk (FTX test O-26), with one of our own radios.

## 9. Approval

Open. The Program Owner decides. Like any change to a `[SHALL]` or to section 81, it also needs the
stakeholders' approval (CONOPS section 86).
