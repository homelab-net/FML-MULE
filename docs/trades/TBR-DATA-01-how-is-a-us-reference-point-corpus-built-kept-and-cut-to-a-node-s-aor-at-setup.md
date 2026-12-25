---
id: TBR-DATA-01
title: How is a US reference-point corpus built, kept and cut to a node's AOR at setup
status: OPEN
owner: Cameron Zobrist
area: DATA
priority: 99
function-owner: Mission services
critical-path: false
depends-on: []
feeds: [TBR-OBS-01]
requires-hardware: partly
evidence: docs/evidence/TBR-DATA-01/
adr: [FML-ADR-025, FML-ADR-072, FML-ADR-085, FML-ADR-092]
target-date: TBD-SRR
---

# TBR-DATA-01 How is a US reference-point corpus built, kept and cut to a node's AOR at setup

## Question

How does a node give its phones the fixed places of its own area of operations
that a team needs, from medical care, water, food and fuel to hazards, from a US
corpus the program builds and keeps, cut at setup to the 50 by 50 mile AOR the
deployer picks?

## Why it matters

A phone on a MULE gets offline maps of its AOR at setup (`AOR_SIDE_MILES` and
`aor_bbox` in `os/ftx-2027-iec/ftx_setup.py`, the square the Program Owner set
on 2026-12-14) but no points on them. The survey committed with this trade found
no free, public, national overlay pack for TAK. The packs that exist are
licensed for personal use, and the wildfire feeds need an agency account
(`docs/evidence/TBR-DATA-01/2026-12-21-source-survey.md`). Public US sources do
hold the points, each in its own format, with its own age and its own terms. The
one federal aggregate, HIFLD Open, closed in August 2025.

The corpus has to serve two ends of one range. In a **standard exercise** the
institutions work, and the useful places are the ones an incident command
uses: hospitals, helipads, fire stations, shelters. In a **grid-down event with
no rule of law**, Katrina or worse, a team is on its own for medical care, water,
food and fuel. The hospital may be flooded and the police absent. What keeps
people alive then is where the pharmacies, food stores, fuel, water and hazards
are, and whether each one still works. A list of institutions alone would be an
exercise prop.

Today the only place list is `tools/ftx-map-places.py`, which reads a state's
OpenStreetMap file so `tools/ftx-map-plan.py` can draw sharper photos near
hospitals and helipads. It reaches no phone.

Nothing in the CONOPS requires this; it is a new capability. It bears on CONOPS
section 41 (losing the WAN removes no local service) and on `FML-ADR-072`, which
make what a node carries the baseline and a WAN fetch only an enrichment. Under
the feature rule in `AGENTS.md`, building it waits until the Program Owner
judges it necessary for a hardware demonstration. For FTX 2027 that case is
made by an exercise task that uses the points, such as moving a casualty to the
nearest emergency department; without one, the trade stays parked. Nothing is
blocked while it is open.

## Program Owner direction, 2026-12-21

The Program Owner set the scope on 2026-12-21, after an audit of the first draft
against both ends of the range:

1. **The package a phone receives holds only entities inside the node's AOR**,
   the square `ftx_setup.aor_bbox` returns, with one exception: the beyond-AOR
   layer (item 5).
2. **Layers for a team on its own** are in scope: pharmacies, health centres,
   food stores, fuel, water, aid hubs and hazards, not only institutions.
   OpenStreetMap is used for the layers only it holds, kept as a separate file
   under its own licence.
3. **Every point has a stable ID**, so a field report can say what state a place
   is in (open, closed, overwhelmed, unsafe) under `TBR-OBS-01`.
4. **The node carries the whole national corpus** and cuts it on the node. No
   download at setup is needed.
5. **A beyond-AOR layer** holds hospitals with an emergency department and
   public-use airports to 150 miles from the AOR's centre, because when local
   hospitals fail the nearest working one is often outside the square.
6. **The deployer picks layers at setup** by checkbox, per data type, grouped by
   tier, and each phone user can show or hide each layer in the TAK app.
7. **The closure gate checks that places still exist**, not only where they are.
8. **The first build uses few sources**, and every layer is independent, so a
   source that closes loses one layer and not the build.
9. **The package and the maps move only over 2.4 and 5 GHz, or a cable:** the
   node's own access point, the 2.4/5 GHz mesh, or the Ethernet uplink. Never
   HaLow, LoRa or the WAN overlay. `FML-ADR-092` decides this for map copies
   between nodes, and the code enforces it there; the package has no code yet.
10. **One download makes a phone ready.** A person signs in on the node's page,
    takes one file, drops it into the TAK app, and has the server connection,
    the map and the points. Where an app cannot take all three from one file,
    the fewest files that work.

### Direction, 2026-12-22

The Program Owner directed a first build for January 2027 and changed five of
the items above. The list above is kept as it was given.

| Item | Now |
| --- | --- |
| 1 | Every ticked layer covers the 100 by 100 mile square round the AOR (`ftx_setup.region_bbox`), not only the AOR |
| 4 | The node carries no national corpus. It downloads the square's places at setup, so a new area needs internet |
| 5 | No beyond-AOR layer. Everything stops at the square, 50 miles from the centre at its sides, because the node's map stops there |
| 8 | Eighteen sources, not six, at the Program Owner's direction to strengthen the list and then to "capture as many as possible" in the same kinds. Added: the USACE dam inventory, EPA wastewater permits, chemical sites and Facility Registry, FEMA's shelter list, USGS place names, the FHWA bridge inventory, the EIA plant list, FCC's towers, the NCES school lists, Overture Maps and All the Places. EPA's fuel tank list is a backup only |
| 9 | The package may also cross HaLow, never LoRa or the WAN overlay (`FML-ADR-092`, 2026-12-22). Maps still may not |
| 10 | Not met. The places are apart from the connection file, so a bad layer cannot stop a person joining and the places do not follow that file across HaLow |

Later the same day the Program Owner set what the phone format has to do, with
the format itself to be worked out afterwards for ATAK, iTAK and WinTAK: each
place appears as a dot on the map, "as a waypoint or point"; the places can be
turned on or off; and a user has "the option to add notes for each one". The KML
layers built so far are meant to give the first two. Whether a user can add a note to
a place in one is not shown, and is part of B-45. For iTAK they were replaced the
same evening by packages of markers (section C).

**Also settled that day by the Program Owner:** a note on a place is private until
its author sends it, except an edit to a place in the team's own mission, which is shared by
itself (BB-82); and a sent note may use any link, LoRa included, while the
place lists still may not use LoRa; special units are labelled, not hidden; the two plant
kinds stay in tier 2; and place files stay within the exercise teams, because
their licences are mixed. A sent note is a report about a place (section E), so
its age, source and state stay with `TBR-OBS-01`. Taking packages through the TAK
server waits until after the exercise: only the host runs one, so other nodes'
phones would pull the files across the mesh by any bearer. (The standby copy now
checks the bearer for a file over 50 MB, `FML-ADR-092`.)

**Asked for later that day:** a point a person adds reaches every phone with its
note; each person can turn those points off on their own phone, as they can the
places; people are told when a point is updated; and none of it asks extra steps
of someone new to TAK. A phone that was away is now sent what it missed
(`SIMULATED`). The rest waits for the bench test O-25
(`docs/experiments/ftx-2027-iec/TEAM-POINTS-BENCH.md`).

Items 2, 3, 6, 7 and 9 stand. The Program Owner chose to build it with no
exercise task, as an exception to the feature rule in `AGENTS.md`: a January
stretch goal that no owner test waits for (B-45, O-24).

Built the same day as `os/ftx-2027-iec/ftx_points.py` and `ftx_places.py`,
`SIMULATED` (`docs/evidence/TBR-DATA-01/2026-12-22-places-download.md`). The
trade stays open.

Deferred, not dropped: a printed sheet and a plain list on the status page cut
from the same data, for the paper half of the PACE plan (CONOPS section 4).

## Options

### A. Where the corpus is kept

1. **A manifest in the repository and the built corpus as a release file.** The
   repository holds the build script and a manifest: the layers, each source's
   URL, licence and field mapping, and, for each build, the as-of date and each
   file's SHA-256. CI rebuilds the corpus from the sources on a schedule and
   opens a pull request with the manifest change and the count added and removed
   per layer; the built files are published with that commit. A node checks
   every file against the manifest before using it. Reviewed and pinned like
   code, without each refresh adding the corpus to git history. **Proposed.**
2. **The built corpus committed in the repository**, under Git LFS. The
   simplest to reason about. Every refresh adds its size to history and to LFS
   bandwidth. The right answer only if the corpus is rarely refreshed.
3. **No corpus: each source queried by bounding box at setup.** The freshest,
   and nothing to keep. Needs WAN at setup and breaks when a source moves or
   closes, as HIFLD did. Not proposed on 2026-12-21; **directed, 2026-12-22,**
   with that cost: a source that is down on setup day leaves its layer out.

### B. What a node holds

The national corpus is small next to the maps. From the survey's counts, the
public-domain layers are an estimated 10 to 20 MB compressed; the OpenStreetMap
layers and the USDA food-store list together are an estimated 30 to 80 MB more
(`est.`, not built). The AOR's maps are 10 to 27 GB.

1. **The whole national corpus on the node**, in the mission configuration
   package or the image, refreshed when the node has WAN. The node cuts the
   package from it at setup, with no WAN, and can cut again for a new AOR when a
   team relocates, which in a large event is the norm. It discloses nothing to
   anyone. **Directed, 2026-12-21; withdrawn for the first build, 2026-12-22.**
   What a node holds instead is one square's places. Most sources learn roughly
   where the square is, from a box rounded out to whole degrees.
2. **Cells.** The corpus split into 1 by 1 degree cells, and setup downloading
   only the four or fewer a 50 mile square touches. Saves tens of megabytes of
   download at the cost of a cell index, a WAN dependency at setup and edge-case
   tests. Not proposed.
3. **One state at a time**, as `ftx-map-places.py` reads today. An AOR near a
   state line needs two or more. Not proposed.

### C. How a phone receives it

1. **One TAK data package built on the node:** one KML file per data type, an
   icon set, an attribution file and a package manifest. One file per type is
   what lets every phone user show or hide each type: ATAK's overlay list offers
   a visibility switch on each imported file and on each folder inside it
   (`FeatureSetHierarchyListItem` implements `Visibility`, read from ATAK-CIV
   source, not run). iTAK imports an overlay or a data package from its Layers
   screen, where each layer is a row with a mark that shows or hides it; how an
   imported file's row switches, and whether folders inside it do, has not been
   seen (survey, 2026-12-21). iTAK's Clustering switch also groups nearby
   markers, which eases the clutter of a dense layer. Each file
   is named with its tier first, so the list sorts by tier. Static reference
   data travels as KML, which a user can hide one type at a time, rather than
   as live markers. **Proposed.**
2. **CoT markers sent by the server.** Every phone would hold hundreds of live
   items in its marker list and the server's history. Not proposed.
   `FML-ADR-085` puts observations on CoT; a fixed place is not an observation,
   but a report about one is (section E).
   **Changed for iTAK, 2026-12-22.** The Program Owner asked for the places to
   be switched under Layers, Packages, and three trial packages of CoT markers
   showed that iTAK gives each its own switch there. These markers are files a
   person imports, not items the server sends, so the objection about the
   server's history does not apply. The phone's own marker list does grow.
3. **A KML network link to the node.** ATAK refreshes one on a timer; iTAK's
   support is unknown. Kept in reserve for a layer that changes in the field.

### D. How the package reaches the phone, and over what

**First build, 2026-12-22:** ATAK takes one data package, `places.zip`, from the
page of the node the phone is on; iTAK takes one data package of
CoT markers for each layer, from the evening of 2026-12-22. The
connection file is not touched. The rest of this section is the analysis before
that.

Under direction 10 the points ride in the file a person already takes to join:
the connection file the setup page makes for each person
(`os/ftx-2027-iec/ftx_person.py`, from OpenTAKServer's `generate_zip`). Under
direction 9 that file is handed over only on the node's own access point, as an
S1-local service like the maps (`services/map/serving-across-the-mesh.md`).

- **ATAK.** OpenTAKServer's ATAK file is a mission package with a manifest. When
  ATAK imports a mission package it passes every file the manifest lists to its
  ordinary import sorters, which include preferences, certificates, KML and map
  layers (`MissionPackageExtractor` with `ImportFilesTask.GetSorters`; ATAK-CIV
  source, not run). So the node can add the map source file
  (`ftx_render.map_source_xml`) and the KML layers to the package OpenTAKServer
  makes, and one import sets up the server, the map and the points. The ATAK
  file also turns on `deviceProfileEnableOnConnect`: on each connection ATAK
  then asks the server's device-profile endpoint, which sends the data packages
  marked `install_on_connection` that were published since the phone last asked
  (OpenTAKServer 1.8.4 source, not run). A new cut can reach ATAK with no user
  step that way, but only where the TAK server runs on the phone's own node; a
  shared server on another MULE reaches phones across the mesh, which may be
  HaLow, and its WAN overlay reaches remote phones.
- **iTAK.** OpenTAKServer's iTAK file is not a mission package: it is a flat zip
  of `config.pref` and two certificates, and it does not turn on the
  device-profile fetch. iTAK imports mission packages from its Layers screen
  (Add Mission Package: Local Device, Download from Server, Create New), apart
  from the connection file. **A first test failed:** a mission package holding
  two KML layers and a map source imported on iTAK with no elements, loaded
  neither, and closed the app (survey, 2026-12-21). iTAK appears to take only
  TAK items from a mission package, not files; four smaller tests sent the same
  day separate the causes. Public sources agree (survey): none says iTAK
  installs files from inside a package, and its connection zip is flat. iTAK
  does, since 2.8.1, import an overlay from a **KML network link** and refresh
  it on a timer. So the fewest iTAK steps are likely three: the connection file,
  the map source file, and one network link to the node's points, which then
  keeps itself up to date with no further step. Whether a link's folders switch
  on their own, or each type needs its own link, is the remaining test.
- **The offline map file** (MBTiles, which ATAK is given today) stays a
  separate, optional download, because it is gigabytes. On the access point a
  phone streams and caches tiles from the node through the map source in the
  package.

A node never sends the package, or a corpus refresh, over HaLow, LoRa or the WAN
overlay. A remote phone on the WAN overlay or on LoRa gets no package from the
MULE. That is the cost of direction 9, and it is stated, not hidden.

### E. A field report about a place

Every point carries a stable ID made from its source and the source's own
record ID (for example `usgs-nsd:<identifier>`, `faa-nasr:<site number>`,
`osm:node/<id>`), printed in the point's description and unchanged across
rebuilds while the source keeps the record. A user who finds the pharmacy
emptied or the hospital closed reports it against that ID, with age and source,
in whatever representation `TBR-OBS-01` chooses. This trade requires the ID and
the link; `TBR-OBS-01` owns the report.

The two carry different risk. The corpus is public data and harmless if a phone
is lost. A report that a pharmacy still has stock, or that a road is safe, is
operational information worth taking. Reports fall under CONOPS sections 69 and
70 (capture and zeroize) and the retention rule of section 56; the corpus does
not.

### F. Do nothing

Phones keep their maps and no points. The right answer if no hardware
demonstration needs them.

## Layers

Every point carries its stable ID, its source, the source's own date for that
record where it has one, and the corpus build date, in its description: a reader
can always see how old a point is and where it came from, the rule `TBR-OBS-01`
sets for observations.

At setup the deployer ticks layers one by one, or a whole tier at once, or one
of two presets: **Exercise / ICS** and **On your own**. A preset ticks its tier 1
layers. Tiers rank how much a layer matters to a team in the first 72 hours on
its own; the ICS preset follows the institutions instead.

**Built 2026-12-22**, twenty-five layers. Tier 1: hospitals (CMS list, with no
emergency-department mark), clinics (HRSA sites and rural health clinics),
pharmacies, fire and EMS, airports and heliports, food stores, fuel, water
points high-hazard dams, hazardous chemical sites (EPA Risk Management Plan
sites) and possible shelter sites (FEMA). Tier 2: police, drinking-water plants
(EPA), wastewater plants (EPA), schools, nursing homes (CMS), prisons and jails
(USGS), community centers and places of worship, hardware stores, and boat
launches. The source named is each layer's first; more are joined to it, as
below. The two plant layers are new, and their tier is a proposal. Tier 3, added
the same day at the Program Owner's direction: campgrounds and trailheads
(USGS), bridges closed or with a posted limit (FHWA), power plants (EIA, served
by EPA) and radio towers (FCC). Only those bridges are shown because the full
inventory is about 7,000 points in a 2 by 2 degree box, most of them of no use
to a driver. 911 centres are left out: the FCC registry was not found with
positions, and the one list that has them holds 485 centres for the whole
country, with a record dated 2008. Nothing is ticked until the deployer ticks
it. The presets and every other layer below wait.

Every list a kind has is asked, and what they give is joined. OpenStreetMap adds
to every kind it has a tag for. Overture Maps (business listings) and All the
Places (chains' own store finders) add to the kinds where a check of their
entries found them good enough. A place on several lists shows once, as the
first list has it: within 40 m whatever the names, within 100 m if one has no
name of its own, and within 400 m if the names agree. Past that both are shown,
so some places appear twice rather than one being lost.

Eleven kinds also have a backup, another agency list or copy, asked only when a
federal list fails or, for fuel, when nothing else answers. Fuel's is EPA's 2018
to 2021 list of tanks in use, which are not all filling stations. Boat launches
have OpenStreetMap alone, with two servers. When one of a kind's lists fails,
what the others gave is kept and marked as possibly incomplete.

Overture is left out of hospitals, schools and boat launches: in the test square
its hospitals included single doctors and a gem shop. Police, fire, prisons and
clinics take only its entries with a fitting name.

The chemical layer uses EPA's Risk Management Plan sites, not the Toxics Release
Inventory the survey below named: those sites hold enough of a dangerous chemical
to need an accident plan, and the inventory's service carried the 2020 report.
The inventory is asked as well, for sites that
plan does not cover. A shelter site is a building once listed; the layer
says none is known to be open. Dialysis centres wait: the server that holds the
other CMS lists has none.

**First build as planned on 2026-12-21**, from six sources:

| Tier | Layer | Source | US count | Presets | Terms |
| --- | --- | --- | ---: | --- | --- |
| 1 | Hospitals, each marked with or without an emergency department | USGS National Structures Dataset (NSD), joined to the CMS hospital list | 6,581 | both | public domain; CMS public |
| 1 | Community health centres | HRSA health centre sites | not counted | On your own | public |
| 1 | Pharmacies | OpenStreetMap | not counted | On your own | ODbL |
| 1 | Food stores, by store type | USDA SNAP authorized retailers | est. 250,000 | On your own | public |
| 1 | Fuel stations | OpenStreetMap | not counted | On your own | ODbL |
| 1 | Drinking water: springs, wells, water points | OpenStreetMap | not counted | On your own | ODbL |
| 1 | Heliports, including hospital helipads, and airports | FAA NASR airport data, 28-day cycle | 19,451 | both | US government; to confirm |
| 1 | Fire and EMS stations | USGS NSD | 52,002 | Exercise / ICS | public domain |
| 2 | Law enforcement | USGS NSD | 19,992 | none | public domain |
| 2 | Aid hubs: places of worship and community centres | OpenStreetMap | not counted | none | ODbL |
| 2 | Schools and colleges | USGS NSD | 97,962 | none | public domain |
| 2 | Hardware and building supply | OpenStreetMap | not counted | none | ODbL |
| 2 | Boat launches and marinas | OpenStreetMap | not counted | none | ODbL |
| 2 | Prisons and jails | OpenStreetMap | not counted | none | ODbL |
| 3 | Trailheads, campgrounds | USGS NSD | 13,739; 10,384 | none | public domain |
| Beyond | Hospitals with an emergency department, and public-use airports, to 150 miles from the AOR's centre | as above | as above | both | as above |

**Later builds**, one source at a time, each added only when its terms are read
and its build is checked:

| Tier | Layer | Source | US count |
| --- | --- | --- | ---: |
| 1 | High-hazard dams | USACE National Inventory of Dams | est. 92,000 (all hazards) |
| 1 | Chemical facilities | EPA Toxics Release Inventory | est. 21,000 |
| 1 | Pre-identified shelter sites (Exercise / ICS) | FEMA National Shelter System | not counted; terms to confirm |
| 2 | Levees | USACE National Levee Database | not counted; not reached in the survey |
| 2 | Dialysis centres, nursing homes | CMS provider files | est. 7,500; est. 15,000 |
| 3 | 911 answering points, towers, power plants, bridges | FCC PSAP registry; FCC antenna structures; EIA-860; FHWA National Bridge Inventory | est. 6,000; national file 38 MB; est. 12,000; est. 620,000 |

**OpenStreetMap** was the only open source this trade had found for pharmacies,
fuel, water points and places of worship. Overture Maps and All the Places,
found on 2026-12-22, cover all of those but water points. OpenStreetMap's
database licence (ODbL) requires that a database derived from it be offered
under the same licence. The plan was to keep every OpenStreetMap layer in its
own file. The build does not: a kind's file joins its lists, and each place
names its own source and licence. The files are made on a node for its own
teams and this repository publishes none of them. Handing one to anyone else
is not settled, and has to be before closure.

**Left out:** live layers such as open shelters and weather alerts (stale on
arrival in a stored corpus); repeater directories (their terms forbid it); and
every person's name and contact. FCC registrants and FAA facility contacts can
be private individuals, so owner and contact fields are dropped at build and the
FAA contacts file is not read. Area features such as flood zones are out of
scope: this corpus is points.

### Gaps known now

- No openly licensed national list gives trauma-centre levels.
- USGS NSD has no emergency-department field; the CMS join matches by name and
  address and will miss some. NSD records carry their own dates, some of them
  years old.
- OpenStreetMap coverage is uneven: a rural county may map few pharmacies or
  water points, and a missing point is not a missing place.
- Several layers hold addresses, not coordinates, and need geocoding at build.
- Alaska's Aleutians cross 180 degrees. The cut must handle a box that wraps, or
  the corpus leaves those islands out and says so.
- How big a map the beyond-AOR layer needs to be useful is a map question,
  raised with the Program Owner on 2026-12-21: points outside the 50 mile
  square show on a blank map until there is a wider, coarser map to put them
  on.

## Closure evidence

Committed under `docs/evidence/TBR-DATA-01/`:

1. **Source survey** (`2026-12-21-source-survey.md`, committed with this
   trade): each source's address, format, size, national count and terms, as
   read on the day.
2. **A corpus built for one state** from the six first-build sources, with its
   manifest, a report of each layer's count against the source's own count for
   that state, and the OpenStreetMap file carrying its licence and attribution.
3. **The cut, tested with no hardware:** unit tests that, for AOR squares across
   a state line and at the edge of the corpus, the package holds every corpus
   entity inside `aor_bbox` and none outside it, and that the beyond-AOR layer
   holds only its own types, all within 150 miles of the centre. Each test shown
   to fail without the cut.
4. **Stable IDs:** two builds of the same state from source files of different
   dates, with the share of entities whose ID is unchanged and a sample of those
   that changed, each explained.
5. **Position and existence check:** 50 tier 1 entities drawn at random from the
   built state. For each, the distance from the feature it names on current
   imagery, and whether the place still operates, confirmed from a current
   public source, with the source and date recorded.
6. **Delivery on real phones:** on ATAK and on iTAK, a person signs in on the
   node's page, takes the file or files, and imports them, and the phone is
   connected, shows the map and shows every chosen layer, with the steps counted.
   On ATAK, a new cut also arrives on connection where the server is on the
   phone's own node. Screenshots of each layer, its icons, and each layer shown
   and hidden on its own in each app, with the phone and app versions.
7. **Bearer:** a capture on a node with HaLow, LoRa and the WAN overlay up while
   a phone takes the package, showing the package crossed only the 2.4/5 GHz
   access point, and that a phone reaching a shared TAK server over HaLow or
   the WAN overlay was not sent it.
8. **No WAN:** the package cut from the carried corpus with the node's WAN
   removed, including a second cut for a new AOR.

## Closure gate

Thresholds proposed on 2026-12-21, before any of the work, for the Program
Owner to accept or change. Items 2, 3 and 8 of the evidence and the first and
sixth thresholds assume a carried corpus and a beyond-AOR layer, which the
direction of 2026-12-22 withdrew. **Accepted in their place by the Program Owner
on 2026-12-22:**
each layer's count for one test square checked against its source's own count;
100% of the places a source returns inside `region_bbox` kept and none outside;
and, with no WAN, every installed layer still served and copied between nodes.
A cut for a new area with no WAN is no longer possible. The 50 tier 1 places, the
phone, bearer and person's-name thresholds and the ADR stand.

- For every test AOR, the package holds 100% of the corpus entities whose
  coordinates fall inside `aor_bbox`, and none outside it except the beyond-AOR
  layer, which holds only its own types within 150 miles of the centre.
- At least 45 of the 50 sampled tier 1 positions lie within 100 m of the feature
  they name on the imagery, and at least 45 of the 50 places still operate.
  Every miss is listed with its source.
- At least 95% of entity IDs are unchanged between the two builds, and every
  change has an explanation.
- On ATAK one imported file leaves the phone connected, with the map and every
  chosen layer and its icons; on iTAK the fewest files that work do, with the
  count recorded. Each layer can
  be shown and hidden on its own, or the gap is recorded as a limit of that
  client.
- The capture shows no byte of the package on HaLow, LoRa or the WAN overlay.
- The package is cut, for the setup AOR and for a second one, with no WAN.
- No person's name or contact appears in the corpus.
- An ADR records the options chosen and the bearer rule, and cites this
  evidence.

## Dependencies

- **Depends on:** none.
- **Feeds:** `TBR-OBS-01`: a field report about a place cites the place's stable
  ID (section E).
- **Related decisions:** `FML-ADR-025` (the 2.4/5 GHz bearer carries map
  packages and large files; direction 9 makes it the only bearer for them),
  `FML-ADR-072` (provisioning is the baseline; WAN fetch is enrichment),
  `FML-ADR-085` (observations travel on CoT; this proposes KML for fixed places
  instead). It informs `TBR-MAP-01` (the place list for the photo plan, and the
  same bearer rule for map tiles).
- **Validating stage:** `TBD`.
- **Requires hardware:** `partly`. The corpus, the cut and the package can be
  built and tested on any computer; delivery and the bearer capture need a node
  and real phones.

## Frontmatter notes

`priority` is the SAD section 30.2 register position. `function-owner` is the
engineering function accountable for the trade. `owner` is a **named
individual**: SAD section 30.2 makes assigning one, plus a target date, to every
open TBR an SRR exit action, and `TBD-SRR` marks the gap explicitly rather than
hiding it behind a functional organization.
