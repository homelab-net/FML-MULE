# Places downloaded for a square, 2026-12-22

**Tier:** `SIMULATED`

The first build of `TBR-DATA-01`: `os/ftx-2027-iec/ftx_points.py` and
`ftx_places.py`. The downloads below are real; the node, the phones and the
exercise area are not. Nothing here ran on a Pi. An iPhone opened three trial
packages and two made by the node's own code, below.
The area is the synthetic point 38.03, -98.02 used throughout the tests. It is
not an exercise location.

## What was run

A development machine with internet ran:

```sh
python3 os/ftx-2027-iec/ftx_points.py --bbox=-98.93871,37.30634,-97.10129,38.75366 --out DIR
```

The kinds and lists grew over the day. The last run asked every list of all 25
kinds, and every one answered. "Before" is the run before the extra lists
were added, for the same square. A higher count is not proof of a better one.

| Kind | Lists joined | Before | Now |
| --- | --- | ---: | ---: |
| Hospitals | CMS provider list served by HRSA; USGS National Structures Dataset; OpenStreetMap | 29 | 42 |
| Clinics | CMS rural health clinics; HRSA health centers; Veterans clinics (HRSA); OpenStreetMap; Overture | 50 | 109 |
| Pharmacies | USDA SNAP drugstores; OpenStreetMap; All the Places; Overture | 40 | 156 |
| Fire and EMS | USGS; OpenStreetMap; Overture | 192 | 215 |
| Airports and heliports | FAA 28-day airport file | 30 | 30 |
| Water points | USGS place names (springs); OpenStreetMap | 95 | 94 |
| Food stores | USDA SNAP retailers; OpenStreetMap; All the Places; Overture | 124 | 311 |
| Fuel stations | OpenStreetMap; All the Places; Overture | 249 | 365 |
| High-hazard dams | USACE National Inventory of Dams | 26 | 26 |
| Hazardous chemical sites | EPA Risk Management Plan sites; EPA Toxics Release Inventory | 177 | 258 |
| Possible shelter sites | FEMA and American Red Cross shelter list | 318 | 318 |
| Police | USGS; OpenStreetMap; Overture | 85 | 115 |
| Drinking-water plants | EPA Facility Registry; OpenStreetMap | 4 | 79 |
| Wastewater plants | EPA wastewater permits, two services; OpenStreetMap | 78 | 111 |
| Schools and colleges | USGS; NCES public, private and college lists; OpenStreetMap | 323 | 609 |
| Nursing homes | CMS; OpenStreetMap; Overture | 70 | 122 |
| Prisons and jails | USGS; OpenStreetMap; Overture | 11 | 18 |
| Community centers and places of worship | OpenStreetMap; Overture | 710 | 1,504 |
| Hardware and building supply | OpenStreetMap; All the Places; Overture | 41 | 126 |
| Boat launches and marinas | OpenStreetMap | 37 | 37 |
| Campgrounds | USGS; OpenStreetMap; Overture | 22 | 93 |
| Trailheads | USGS; OpenStreetMap | 3 | 21 |
| Bridges closed or with a limit | FHWA National Bridge Inventory, served by US DOT | 1,313 | 1,313 |
| Power plants | EIA-860, served by EPA; OpenStreetMap | 31 | 47 |
| Radio and cell towers | FCC antenna structure registrations; OpenStreetMap | 552 | 642 |
| **All** | | **4,610** | **6,761** |

Terms, as read on the day:

| Source | Terms |
| --- | --- |
| CMS and HRSA lists | "Usage limitations: None" (`data.hrsa.gov/data/about`) |
| USGS structures and place names | "free and in the public domain" (USGS National Map terms FAQ) |
| EPA lists, and EIA-860 as EPA serves it | "by default in the public domain" (EPA data licence) |
| FHWA bridges | "available for unrestricted public use" |
| FAA airport file | no limit stated in its readme or on its page |
| USDA SNAP retailers | public item with no licence text |
| USACE dams | no licence text found on the service |
| NCES school lists | no terms found on its locations page; its data portal showed no text to read |
| FEMA shelters | none found on the service; the 2019 copy says "None (Public Use)" |
| FCC towers | unknown; FCC's site refused its policy, developer and download pages |
| OpenStreetMap | ODbL, with credit |
| Overture Maps places | CDLA-Permissive-2.0, Apache-2.0 or CC0, by contributor |
| All the Places | CC0 |

FAA, USDA and USACE data are works of US agencies. That no limit was found is
what this records, not that there is none.

## What the sources turned out to be like

- **OpenStreetMap.** `overpass-api.de` reset every connection from this machine.
  `overpass.private.coffee` answered 200 with a page saying its database was
  missing. `overpass.openstreetmap.fr` answered, so it is tried first and the
  main server second. The French server's
  page on the OpenStreetMap wiki, last edited in 2022, says "You are welcome to
  use that API for any purpose", that above 1,000 queries a day a project might
  be banned, and asks automatic users to add a contact address. A download sends
  it a few queries and no contact, because the node must not send who runs it.
- **FAA.** Its map service refused every request (429). Its airport file, 8.5
  MB, downloaded for the editions of 2026-11-26 and 2026-12-24. The file is the
  whole country, so FAA learns nothing of the area. An earlier header-only
  request to it returned 503.
- **Backup lists.** Each was asked for the same box. DOT's copy of the dam
  inventory, code 4, gave the same 39 high-hazard dams as the Corps' own service.
  DOT's copy of FAA's list carries FAA's columns, edition 2026-11-26. USGS lists
  36 hospitals in the 2 by 2 degree box. In one run FCC refused the file and the
  towers came from OpenStreetMap instead, 384 of them, marked as a backup.
- **Every federal backup was asked** for the 2 by 2 degree box and answered. The
  same place kept the same number for 215 of 215 fire stations, 106 of 106 police
  stations, 41 of 41 campgrounds, 3 of 3 trailheads, 39 of 39 dams, 391 of 395
  shelters and 1,816 of 1,896 bridges (US DOT's June 2023 copy). Hospitals and
  chemical sites come from a different list and carry different numbers.
- **Fuel tanks.** EPA's list, collected 2018 to 2021, has 628 places in the box
  with a tank in use. One of the first twelve is a hospital, one a city and one a
  grain company. It is used only when no other fuel list answers.
- **Shelters.** The list has 71,940 sites nationally. The record read carries a
  2018 date. Its contact columns are not read. NASA's copy of other closed
  HIFLD lists could not be reached from this machine.
- **Pharmacies on the USDA list** are picked by name, so a drugstore that does not
  take SNAP, or has another kind of name, is missing.
- **FCC.** Its server answered 403 to a request with no `Accept` header and 200
  with one. The file is the whole country, 38 MB, so FCC learns nothing of the
  area. It names the people who signed and the owners; those columns are not
  read.
- **Bridges.** Sorted by its own two names, a page took 14 s; by object number,
  2 s. Status codes are Item 41 of FHWA's Recording and Coding Guide (1995).
- **Power plants.** Esri hosts a richer copy with each plant's fuel, under its own
  licence, so it is not used. EPA's has no fuel. Planned and retired plants are
  dropped by status.
- **911 centres.** FEMA Region 9's copy of the closed HIFLD list has 485 points
  nationally, and the record read was dated 2008-03-31. Not used.
- **Hospitals.** The list has no emergency-department field. 507 of its 6,761
  records have no type; 163 of the 167 with VA or Veteran in the name are among
  them, beside closed military hospitals. Those are kept and marked "not
  confirmed open".
- **Dams.** `NIDID` is not unique: 496 records in a New York box shared 480.
  `FEDERAL_ID` is used.
- **Drinking-water plants.** An earlier version of this file said no federal list
  with positions was found. That was wrong: EPA's Facility Registry Service has
  one. In a 2 by 2 degree box it had 232 records, 142 of them active. Most are
  placed by address, which may be the utility's office, and each point says so.
- **Overture Maps.** Release 2026-12-16.0 had 52,476 places of every sort in the
  square: 9 requests, 12.4 MB. It is one world-wide file read in parts, so the
  parts asked for show its host roughly where the area is. Entries under 0.5
  confidence or marked closed are dropped, and phone numbers, e-mail addresses
  and social accounts are not read. Its entries read by eye were good for shops
  and poor for institutions: "Precious Gems" and single doctors were listed as
  hospitals, so hospitals, schools and boat launches do not use it. Some wrong
  ones will remain in the kinds that do. Each point says it is unchecked.
- **All the Places.** 3,237 places in the square, 6 requests, 1 MB. It covers
  chains only, a new edition each week.
- **The same place on several lists.** The merge rule leaves a few doubles: one
  hospital's two positions are 1.1 km apart, and 8 fire stations, 4 police
  stations and 4 schools share a name with another within 3 km. They are left,
  because chains have real branches that close.
- **A big city.** All 25 kinds for a 100 mile square round New York came to
  75,171 places and 26 MB of files, under the 32 MB cap, in 285 seconds. The
  bridge list took 107 of those and Overture's 279 MB about 60. FEMA's shelter
  list answered 522 (timed out) twice, 47 seconds in all. Its 3,247 sites came
  from the backup list and were marked as possibly incomplete. The program
  peaked at 322 MB of memory on the development machine. The Kansas square took
  about 45 seconds.

## Checks against the sources

Run again on 2026-12-22 for the same square, after the changes below.

| Check | Result |
| --- | --- |
| Places kept from each federal list served by query, against that service's own count for the square | equal for all 31 list queries, from 0 to 1,313. FEMA's timed out once and matched when asked again |
| Places outside the square | 0 |
| The same IDs in two downloads minutes apart | 6,758 of 6,758 |
| Phone numbers and e-mail addresses in the places | none in 6,770 |
| Names of single people | some, now dropped as below |

EPA's list of drinking-water plants had 115 records for 75 plants there. FAA, FCC,
OpenStreetMap, Overture and All the Places give no count to check
against. Two downloads minutes apart do not show that IDs last between a
source's editions.

**Entries that did not belong.** Volunteer and business lists called a speed trap
and a goose-control firm ("Geese Police") police stations, and listed single
doctors as clinics. These are now dropped by name, and so are police
associations, foundations and fire equipment sellers: 1 of 115 police entries for
Kansas, 11 of 1,034 for New York. Official lists are never dropped by name.
Training sites, SWAT, detective and similar units, and fire prevention offices
stay, marked "(may not be a station)": 4 of 115 and 44 of 1,034 police entries.
A person's name with no title before or after it cannot be told from a shop's, so
some may remain.

## What was exercised with fakes

- The whole path: ticks on the setup page, download, root install, the places
  page and its files, and a copy to a second node
  (`test/unit/test_ftx_places.py`, `test_ftx_points.py`). 46 deliberate faults in
  the code were each caught by these tests, 31 more in the joined lists and
  the tile reader (`test_ftx_tiles.py`), and 13 in the name rules, the page and the
  download steps.
- The rendered node-page configuration in nginx 1.24 on the same machine: the
  page is shown, the layer files and `places.zip` are sent as downloads, and a
  node with no places answers 404.
- Size: 34,000 generated places made a 9.3 MB request, installed in under a
  second, and a 0.2 MB `places.zip`. Real names repeat less and compress less.

## Trial packages in iTAK

The Program Owner imported three data packages on an iPhone the same evening
(Layers, Add Mission Package; iTAK version not recorded). They were made by hand
from a real download, before the node could make them: one package for each kind,
each place a CoT spot marker (`b-m-p-s-m`) with its source and ID in the
remarks. The screenshots are not committed, because they show a location.

| Seen | Result |
| --- | --- |
| Each package is a row with its own switch under Layers, Packages | yes |
| With one kind on, only its places are on the map; with all on, all are | yes |
| Each kind keeps its own colour, and each place shows its name | yes |
| The largest kind, 1,613 places, loads and draws | yes; its speed was not reported |
| Places close together | iTAK's clustering shows a green circle with a count |

The node now makes these packages itself (`ftx_places.markers`). The same evening
the Program Owner opened two of them, police and pharmacies, made by that code on
a development machine: both loaded, and a tap on a green circle listed the places
in it. A note added to a place was still there after iTAK was restarted. What a
second import does to a note was not reported.

## Sharing a note (simulated, no phone)

Nothing in this build sends a place or a note anywhere. **iTAK did not send an
edited note by itself.** The Program Owner reported on 2026-12-22 that the iPhone
was connected and sending its position the whole time, and the edited note never
reached the server. Sending the marker by hand was not tried. A place in a mission
behaves differently; see the bench results below.

What happens once one is sent was run on 2026-12-22 on a development machine:
OpenTAKServer 1.8.4 with this track's patches (`patch-ots-position.py`), its own
broker and database, and four simulated phones, each with its own account and
certificate on port 8089. One sent a place from `ftx_places.markers`, with an
invented name and a note.

| Case | Result |
| --- | --- |
| Sent to everyone, another phone connected | the note arrives, with the place's own ID |
| The note is changed and sent again | the new text arrives under the same ID |
| Another person edits the same place and sends it | their text arrives instead of the first |
| Sent to everyone while a phone is disconnected | **that phone never gets it**, unless it is sent again |
| Sent to one named person while they are disconnected | it arrives when they reconnect |
| A phone that connects for the first time later | gets nothing |

The server drops a phone's group subscription when it disconnects
(`unbind_rabbitmq_queues`); only messages addressed to that phone wait for it. It
does keep each sent marker in its database. So notes do not merge, the last one
sent wins, and nobody catches up on what they missed.

**Changed the same day.** The node now sends an arriving phone the latest version
of each point it missed (`ftx_presence.show_points`). Same server and simulated
phones, run with `lab_smoke.check_missed_points`, which CI also runs against the
real server:

| Case | Result |
| --- | --- |
| A phone away while a point was sent and then changed | it gets the latest note, once |
| It comes back again | the point is not repeated |
| A phone that connects for the first time | it gets every point shared so far |
| A point sent to one person, or since removed | not sent |
| The LoRa gateway connecting | gets none, so old points do not use LoRa airtime |
| A phone whose channel for the sender is off | gets none |
| 300,000 stored events | the first point came 1.7 s after connecting |

Without the change the same check fails: the phone gets nothing. The server
deletes events after a week, and at most 300 points are sent to one phone.

### The same through a shared mission (Data Sync)

The Program Owner asked on 2026-12-22 for a touched place to reach people who never
imported its kind, and for Data Sync to be tested. Same server and simulated
phones; the mission calls went to OpenTAKServer directly, with the certificate
header nginx adds on 8443.

| Case | Result |
| --- | --- |
| A place with a note is added to the mission | it arrives at once on the phones that joined, none of which had imported it |
| A phone that was disconnected asks for the mission when it returns | it gets the notes it missed; it must ask, the live stream alone brings nothing |
| A phone that joins later asks | it gets every place and note so far |
| A connected phone that has not joined | gets nothing. The LoRa gateway is such a client, so mission notes would not go to LoRa |
| Several people note the same place | the mission keeps every version, but they share one ID, so a phone would show the last one it reads |

iTAK's App Store release notes, read the same day, list "Automatic updates when
editing markers that are part of a mission" (2.12.0, 2025-05-07) and "adds automatic
Data Sync re-sync support when reestablishing network connection" (2.12.1,
2025-05-30). If they hold with this server, editing a place in the mission shares it
with no send step. No phone has tried it with this server, and nothing here
shows that iTAK can add an imported place to a mission.

**This made the server look better than it is with iTAK.** The simulated phone
named the mission in the marker, which iTAK does not do.

### iTAK and a shared mission, on the bench

Measured on 2026-12-22 by the session that runs the Program Owner's bench, and
reported to this one: iTAK 2.12.3 (651), iOS 27.2.1, OpenTAKServer 1.8.4 on a real
node, one real iPhone and one simulated phone. The causes were then read here in
the server's source.

| Case | Result |
| --- | --- |
| Imported places added to a mission by hand | works |
| The note of a place in the mission is changed, without Send | reaches the server within seconds, 2 of 2 |
| The other phone in the mission, connected | gets a notice of a change, but no marker and no note |
| That phone, away and then back, asks for the mission | gets nothing. iTAK sends the marker without the mission's name, so the server does not file it under the mission |
| A place is removed from the mission | the server answers with an error, 9 of 9 (`verify_itak_certificate` returns a row, not the role) |

`check_permission` also looks as if it lets an iTAK user who has not joined a mission
read it: a refusal is a tuple, and the test is for a response. Read, not run.
Adding places by hand means picking from one unsorted list of every imported
marker, which the Program Owner rejected as a step for people new to TAK.

### A channel as the switch for team points (simulated)

The Program Owner's requirements of 2026-12-22: the thousands of places stay
something each phone turns on or off; a point a person adds reaches every phone
with its note; that point can also be turned on or off on each phone; and people are
told when a point is updated. iTAK's release notes say markers received from a
channel are removed on unsubscribing. Same server and simulated phones, with a
channel "Team points" beside the main one, `__ANON__`:

| Case | Result |
| --- | --- |
| The channel is turned off | team points stop, ordinary pins still arrive; still off after reconnecting |
| It is turned on again | nothing until a point is sent again |
| A person is in "Team points" only | **they stop getting everyone's ordinary pins** |
| Two phones share one login | both take the same setting after reconnecting |
| The channel is off and a point is sent to that phone by ID | it still arrives |

What iTAK does is not known. The test is in
`docs/experiments/ftx-2027-iec/TEAM-POINTS-BENCH.md`.

The LoRa gateway's own code (`Translator.from_tak`) was given 2,271 places from
the download, each with a 60-character note. All fit. Most cost ten radio packets,
and the gateway's budget is 30 in ten minutes, so about three such notes go out in
that time and the rest are dropped. When 42 hospitals were sent at once, 4 went
out and 2 packets were left for everyone's real pins. So a phone that sent a whole
kind by itself would block pins: O-24 checks for that first.

## Not shown

- Any phone. That ATAK imports `places.zip`, that each file is one switch, and
  that a second import replaces the first are read from ATAK-CIV source. Whether
  iTAK opens a package downloaded from a real node has not been tried. Owner test
  O-24.
- That the places are where the lists say, or still open.
- Speed on a Pi, and a copy over a real Wi-Fi mesh.
