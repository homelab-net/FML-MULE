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
feeds: []
requires-hardware: partly
evidence: docs/evidence/TBR-DATA-01/
adr: [FML-ADR-072, FML-ADR-085]
target-date: TBD-SRR
---

# TBR-DATA-01 How is a US reference-point corpus built, kept and cut to a node's AOR at setup

## Question

How does a node give its phones the hospitals, fire stations, landing sites and
other fixed points of its own area of operations, from a US corpus the program
builds and keeps, cut at setup to the 50 by 50 mile AOR the deployer picks?

## Why it matters

A phone on a MULE gets offline maps of its AOR at setup (`AOR_SIDE_MILES` and
`aor_bbox` in `os/ftx-2027-iec/ftx_setup.py`, the square the Program Owner set
on 2026-12-14) but no points on them: nothing marks the nearest hospital, a
helipad, a fire station or a shelter site. The survey committed with this trade
found no free, public, national overlay pack for TAK. The packs that exist are
licensed for personal use, and the wildfire feeds need an agency account
(`docs/evidence/TBR-DATA-01/2026-12-21-source-survey.md`). Public US sources do
hold the points, each in its own format, with its own age and its own terms. The
one federal aggregate, HIFLD Open, closed in August 2025.

Today the only place list is `tools/ftx-map-places.py`, which reads a state's
OpenStreetMap file so `tools/ftx-map-plan.py` can draw sharper photos near
hospitals and helipads. It reaches no phone.

Nothing in the CONOPS requires this; it is a new capability. It bears on CONOPS
section 41 (losing the WAN removes no local service), which argues for points a
node carries rather than points it must fetch, and on `FML-ADR-072`, which makes
what is provisioned before deployment the baseline and WAN fetch only an
enrichment. Under the feature rule in `AGENTS.md`, building it waits until the
Program Owner judges it necessary for a hardware demonstration. This trade is
the analysis that judgement needs. Nothing is blocked while it is open.

## Options

The Program Owner set one requirement on 2026-12-21 that holds for every
option: **the package a phone receives holds only the entities inside the
node's AOR**, the square `ftx_setup.aor_bbox` returns, and nothing outside it.
The options are about where the corpus lives, how much of it a node downloads,
and how a phone receives the result.

### A. Where the corpus is kept

1. **A manifest in the repository and the built corpus as a release file.** The
   repository holds the build script and a manifest: the layers, each source's
   URL, licence and field mapping, and, for each build, the as-of date and each
   file's SHA-256. CI rebuilds the corpus from the sources on a schedule and
   opens a pull request with the manifest change and the count added and removed
   per layer; the built files are published with that commit. A node checks
   every file against the manifest before using it. Reviewed and pinned like
   code, without each refresh adding the corpus to git history. The right answer
   if the corpus is refreshed more than a few times.
2. **The built corpus committed in the repository**, under Git LFS. The
   simplest to reason about. Every refresh adds its size to history and to LFS
   bandwidth. The right answer if the corpus is small and rarely refreshed.
3. **No corpus: each source queried by bounding box at setup.** The freshest,
   and nothing to keep. Needs WAN at setup, sends the exact AOR to every
   source's server, and breaks when a source moves or closes, as HIFLD did.

### B. What a node downloads at setup

The national corpus is small. From the survey's counts, about 200,000 USGS
structure points once cemeteries are left out, about 19,500 FAA landing
facilities, and the FCC's built towers make an estimated 10 to 20 MB
compressed. Bridges, if included, would add an estimated 10 to 20 MB more. One
AOR's share is kilobytes to a few megabytes.

1. **Cells.** The corpus is split into 1 by 1 degree cells, one file per cell
   and layer. In the lower 48 a cell is about 69 miles north to south and at
   least 50 miles east to west, so a 50 mile square touches at most four cells.
   The node downloads only those, checks them against the manifest, and cuts
   them exactly to the AOR square. The release host learns which cells were
   fetched. The setup's map pull already sends the exact AOR to the map source,
   so cells disclose less than setup already does. The right answer if setup has
   WAN, which the map pull needs anyway.
2. **The whole corpus**, carried on the node image or downloaded whole, and cut
   on the node. Discloses nothing, and works with no WAN at all (CONOPS section
   41). The right answer for a node set up without WAN, and the fallback to B1.
3. **One state at a time**, as `ftx-map-places.py` reads today. An AOR near a
   state line needs two or more, and the state names the area more closely than
   a cell does. Not proposed.

### C. How a phone receives it

1. **One TAK data package built on the node:** a KML file per layer, an icon
   set, an attribution file and a package manifest. The node uploads it to
   OpenTAKServer marked to install when a phone connects. OpenTAKServer 1.8.4
   has `install_on_connection` and `install_on_enrollment` on its data packages;
   that was read from its source and has not been run. The node status page that
   participants read also links the package for import by hand (ATAK: Import,
   Local SD; iTAK: the layers tool). Static reference data travels as a KML
   overlay, which a user can hide as one layer, rather than as live markers.
2. **CoT markers sent by the server.** Every phone would hold several hundred
   live items in its marker list and the server's history. Not proposed.
   `FML-ADR-085` puts observations on CoT; a fixed reference point is not an
   observation.
3. **A KML network link to the node.** ATAK refreshes one on a timer; iTAK's
   support is unknown. Worth keeping for a layer that changes in the field, not
   for this one.

### D. Do nothing

Phones keep their maps and no points; people find a hospital by eye on the
imagery. The right answer if no hardware demonstration needs the points.

### Proposed, for the Program Owner's decision

A1, B1 with B2 as the no-WAN fallback, and C1. In the setup page, once the AOR
is picked: a checklist of layers, each with its count in that AOR and its
source date, Tier 1 ticked by default. The same cut can also give
`ftx-map-plan.py` its place list, in place of the OpenStreetMap read, for the
layers the corpus holds.

### Layers proposed

Every entity carries its source, the source's own date for that record where it
has one, and the corpus build date, in the point's description. This applies to
reference data the rule `TBR-OBS-01` sets for observations: a reader can always
see how old a point is and where it came from. National counts are from the
survey; `est.` marks an estimate not measured.

| Tier | Layer | Source | US count | Terms |
| --- | --- | --- | ---: | --- |
| 1 | Hospitals, each marked with or without an emergency department | USGS National Structures Dataset, joined to the CMS hospital list | 6,581 | public domain; CMS public |
| 1 | Fire and EMS stations | USGS NSD | 52,002 | public domain |
| 1 | Law enforcement | USGS NSD | 19,992 | public domain |
| 1 | Heliports, including hospital helipads, and airports | FAA NASR airport data, 28-day cycle | 19,451 | US government; to confirm |
| 1 | Pre-identified shelter sites | FEMA National Shelter System | not counted | to confirm |
| 1 | Schools and colleges, as shelter and reunification sites | USGS NSD | 97,962 | public domain |
| 2 | Trailheads | USGS NSD | 13,739 | public domain |
| 2 | Campgrounds | USGS NSD | 10,384 | public domain |
| 2 | Dialysis centres and nursing homes | CMS provider files | est. 7,500 and 15,000 | public; addresses only |
| 2 | 911 answering points | FCC PSAP registry | est. 6,000 | public; addresses only |
| 3 | Registered towers, generally over 200 feet, built | FCC antenna structure registrations | from a 38 MB national file | public |
| 3 | Dams, with hazard rating | USACE National Inventory of Dams | est. 92,000 | public |
| 3 | Power plants | EIA-860 | est. 12,000 | public domain |
| 3 | Bridges, with condition | FHWA National Bridge Inventory | est. 620,000 | public |

Left out of the corpus:

- **OpenStreetMap.** Its share-alike database licence would attach to the stored
  corpus. It can stay an optional read at setup, as `ftx-map-places.py` does.
- **Live layers**, such as open shelters and weather alerts. Fetched at setup or
  not at all; a corpus copy would be stale on arrival.
- **Repeater directories.** Their terms forbid redistribution.
- **Every person's name and contact.** FCC registrants and FAA facility
  contacts can be private individuals, so owner and contact fields are dropped
  at build, and the FAA contacts file is not read.

Icons: the NAPSG Foundation's public-safety symbols, CC BY 4.0, with the
attribution in the package.

### Gaps known now

- No openly licensed national list gives trauma-centre levels.
- USGS NSD has no emergency-department field; the CMS join matches by name and
  address and will miss some. NSD records carry their own dates, some of them
  years old.
- Several layers hold addresses, not coordinates, and need geocoding at build.
- Alaska's Aleutians cross 180 degrees. The cells and the AOR square must
  handle a box that wraps, or the corpus leaves those islands out and says so.

## Closure evidence

Committed under `docs/evidence/TBR-DATA-01/`:

1. **Source survey** (`2026-12-21-source-survey.md`, committed with this
   trade): each source's address, format, size, national count and terms, as
   read on the day.
2. **A corpus built for one state,** with its manifest, and a report of each
   layer's count against the source's own count for that state.
3. **The cut, tested with no hardware:** unit tests that place AOR squares
   inside one cell, across a cell edge, across a cell corner and at the edge of
   the corpus, and check that the package holds every corpus entity inside
   `aor_bbox` and none outside. Each test shown to fail without the cut.
4. **A position check:** 50 Tier 1 entities drawn at random from the built
   state, each compared with the feature it names on the offline imagery, with
   the distance recorded.
5. **Delivery on real phones:** the package for one test AOR pushed by
   OpenTAKServer on connection, and imported by hand from the node status page,
   on ATAK and on iTAK. Screenshots of each layer and its icons, with the phone
   and app versions.
6. **What setup sent:** every host and URL the node fetched while building the
   package, from a log of the setup run.
7. **No WAN:** the same package built from the carried corpus with the node's
   WAN removed.

## Closure gate

Thresholds proposed on 2026-12-21, before any of the work, for the Program
Owner to accept or change:

- For every test AOR, the package holds 100% of the corpus entities whose
  coordinates fall inside `aor_bbox`, and none outside it.
- At least 45 of the 50 sampled Tier 1 positions lie within 100 m of the feature
  they name on the imagery. Every miss is listed with its source.
- The package imports on ATAK and on iTAK, both ways, with every chosen layer
  and its icons shown, or the gap is recorded as a limit of that client.
- Building the package at setup downloads no more than 5 MB under B1, and
  succeeds with no WAN under B2.
- The setup log shows no request that carries the AOR's corners to any host
  other than the map source.
- No person's name or contact appears in the corpus.
- An ADR records the options chosen and cites this evidence.

## Dependencies

- **Depends on:** none.
- **Feeds:** none. It informs `TBR-MAP-01` (the place list for the photo plan)
  and follows the rule `TBR-OBS-01` sets for showing age and source.
- **Related decisions:** `FML-ADR-072` (provisioning is the baseline; WAN fetch
  is enrichment), `FML-ADR-085` (observations travel on CoT; this proposes KML
  for fixed reference points instead).
- **Validating stage:** `TBD`.
- **Requires hardware:** `partly`. The corpus, the cut and the package can be
  built and tested on any computer; delivery needs a node and real phones.

## Frontmatter notes

`priority` is the SAD section 30.2 register position. `function-owner` is the
engineering function accountable for the trade. `owner` is a **named
individual**: SAD section 30.2 makes assigning one, plus a target date, to every
open TBR an SRR exit action, and `TBD-SRR` marks the gap explicitly rather than
hiding it behind a functional organization.
