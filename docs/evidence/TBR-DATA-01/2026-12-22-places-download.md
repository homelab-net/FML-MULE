# Places downloaded for a square, 2026-12-22

**Tier:** `SIMULATED`

The first build of `TBR-DATA-01`: `os/ftx-2027-iec/ftx_points.py` and
`ftx_places.py`. The downloads below are real; the node, the phones and the
exercise area are not. Nothing here ran on a Pi, and no phone has opened a layer.
The area is the synthetic point 38.03, -98.02 used throughout the tests. It is
not an exercise location.

## What was run

A development machine with internet ran:

```sh
python3 os/ftx-2027-iec/ftx_points.py --bbox=-98.93871,37.30634,-97.10129,38.75366 --out DIR
```

All 13 kinds of tiers 1 and 2 came, in 7 seconds. Tier 3 was added later the same
day, then seven more kinds and more sources. The last run asked for all 25 kinds
and got every one from its usual lists in 26 seconds. The counts are from it.

| Kind | Source | Places | Terms, as read on the day |
| --- | --- | ---: | --- |
| Hospitals | CMS provider list, served by HRSA | 29 | "Usage limitations: None" (`data.hrsa.gov/data/about`) |
| Clinics | The same, rural health clinics, with HRSA health center sites | 50 | the same |
| Fire and EMS | USGS National Structures Dataset, from two servers | 192 | "free and in the public domain" (USGS National Map terms FAQ) |
| Police | the same | 85 | the same |
| Schools and colleges | the same | 323 | the same |
| Airports and heliports | FAA 28-day airport file | 30 | no limit stated in its readme or on its page |
| Food stores | USDA SNAP retailer list | 124 | public item with no licence text |
| High-hazard dams | USACE National Inventory of Dams | 26 | no licence text found on the service |
| Wastewater plants | EPA wastewater permits | 78 | "by default in the public domain" (EPA data licence) |
| Pharmacies | OpenStreetMap, with drugstores on the USDA list | 40 | ODbL, with credit; as food stores |
| Fuel stations | OpenStreetMap | 249 | ODbL, with credit |
| Water points | OpenStreetMap, with named springs from USGS place names | 95 | ODbL, with credit; as fire |
| Drinking-water plants | OpenStreetMap | 4 | ODbL, with credit |
| Hazardous chemical sites | EPA Risk Management Plan sites | 177 | "by default in the public domain" (EPA) |
| Possible shelter sites | FEMA and American Red Cross shelter list | 318 | none found on the service; the 2019 copy says "None (Public Use)" |
| Nursing homes | CMS provider list, served by HRSA | 70 | as hospitals |
| Prisons and jails | USGS National Structures Dataset | 11 | as fire |
| Community centers and places of worship | OpenStreetMap | 710 | ODbL, with credit |
| Hardware and building supply | OpenStreetMap | 41 | ODbL, with credit |
| Boat launches and marinas | OpenStreetMap | 37 | ODbL, with credit |
| Campgrounds | USGS National Structures Dataset | 22 | as above |
| Trailheads | the same | 3 | as above |
| Bridges closed or with a limit | FHWA National Bridge Inventory, served by US DOT | 1,313 | "available for unrestricted public use" |
| Power plants | EIA-860, served by EPA | 31 | as the EPA wastewater permits |
| Radio and cell towers | FCC antenna structure registrations | 552 | no limit read; FCC's site refused the page |

FAA, USDA and USACE data are works of US agencies. That no limit was found is
what this records, not that there is none.

## What the sources turned out to be like

- **OpenStreetMap.** `overpass-api.de` reset every connection from this machine.
  `overpass.private.coffee` answered 200 with a page saying its database was
  missing. `overpass.openstreetmap.fr` answered, so it is tried first and the
  main server second. No use policy was found for the French server.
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
  grain company. It is used only when OpenStreetMap fails.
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
- **Drinking-water plants.** Four in the square, two with no name. No federal
  list with positions was found. A blank map proves nothing here.

## What was exercised with fakes

- The whole path: ticks on the setup page, download, root install, the places
  page and its files, and a copy to a second node
  (`test/unit/test_ftx_places.py`, `test_ftx_points.py`). 46 deliberate faults in
  the code were each caught by these tests.
- The rendered node-page configuration in nginx 1.24 on the same machine: the
  page is shown, the layer files and `places.zip` are sent as downloads, and a
  node with no places answers 404.
- Size: 34,000 generated places made a 9.3 MB request, installed in under a
  second, and a 0.2 MB `places.zip`. Real names repeat less and compress less.

## Not shown

- Any phone. That ATAK imports `places.zip`, that each file is one switch, and
  that a second import replaces the first are read from ATAK-CIV source. Whether
  iTAK opens one of these files has not been tried. Owner test O-24.
- That the places are where the lists say, or still open.
- Speed on a Pi, and a copy over a real Wi-Fi mesh.
