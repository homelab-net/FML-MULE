# TBR-DATA-01 source survey

**Status:** UNVERIFIED. A desk survey, read from the sources' own services and
files on 2026-12-20 and 2026-12-21 from a cloud machine. Nothing here ran on a
node or a phone.

**Scope:** national figures only. Counts for any one area are not recorded here.

## Sources measured

### USGS National Structures Dataset (NSD)

- **Service:** `https://cartowfs.nationalmap.gov/arcgis/rest/services/structures/MapServer`,
  layer 0 (structure points), queried for counts grouped by feature code.
- **Whole-state files:** GeoPackage zips from The National Map, 27.85 GB for all
  states together, because they carry building outlines as well as points.
  The points alone are a small share of that.
- **Terms:** USGS data, public domain.
- **National point count:** 390,292, of which:

| FCode | Feature | Count |
| ---: | --- | ---: |
| 82010 | Cemetery | 188,205 |
| 74026 | Fire station / EMS station | 52,002 |
| 73003 | School: elementary | 45,557 |
| 73002 | School | 31,839 |
| 74034 | Law enforcement | 19,992 |
| 73004 | School: middle | 14,425 |
| 82047 | Trailhead | 13,739 |
| 82008 | Campground | 10,384 |
| 80012 | Hospital / medical centre | 6,581 |
| 73006 | College / university | 5,358 |
| 82048 | Visitor / information centre | 1,427 |
| 73005 | School: high | 783 |

Without cemeteries, 202,087 points. NSD has no field saying whether a hospital
has an emergency department, and each record carries its own load date, some
years old.

### FAA airport data (NASR, 28-day cycle)

- **File:** `https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip`,
  8.5 MB; the address changes with each cycle.
- **APT_BASE.csv:** 19,451 landing facilities, with `LAT_DECIMAL` and
  `LONG_DECIMAL`, `SITE_TYPE_CODE` (A airport, H heliport, and others),
  `OWNERSHIP` and `FACILITY_USE` (public or private use). Hospital helipads are
  heliports, mostly private use, and are found by name.
- **APT_CON.csv** holds facility contacts, who can be private individuals. A
  corpus build must not read it.
- **Terms:** US government data; the reuse terms were not read and are to be
  confirmed.

### FCC antenna structure registrations

- **File:** `https://data.fcc.gov/download/pub/uls/complete/r_tower.zip`,
  37,987,550 bytes, pipe-separated ULS tables: `CO` coordinates in degrees,
  minutes and seconds, `RA` status, structure type and height, `EN` entities.
- Registration covers structures that need FAA notice, generally those over
  200 feet. Status `C` marks a structure built.
- `EN` names registrants, some of them private individuals. A corpus build drops
  owner fields.
- **Terms:** FCC public data.

### FEMA shelters

- `https://gis.fema.gov/arcgis/rest/services/NSS/FEMA_NSS/FeatureServer`, the
  National Shelter System's pre-identified facilities, and
  `https://gis.fema.gov/arcgis/rest/services/NSS/OpenShelters/FeatureServer`,
  the shelters open now.
- Not counted. Reuse terms not confirmed. The open-shelter layer is live data and
  belongs at setup time, not in a stored corpus.

### Symbols

- NAPSG Foundation public-safety symbol set: PNG and SVG, CC BY 4.0. No TAK icon
  set is published; one would be built from it, with the attribution carried in
  the package.

## Sources not measured

Named in the trade with estimated counts, marked `est.` there: the CMS hospital,
dialysis and nursing-home files, the FCC PSAP registry, the USACE National
Inventory of Dams, EIA-860 power plants, the EPA Facility Registry Service, the
FHWA National Bridge Inventory and the NCES school files. OpenStreetMap (Overpass
and Geofabrik) was not reachable from the survey machine.

## Sources not usable

| Source | Why not |
| --- | --- |
| HIFLD Open | The federal aggregate closed in August 2025. |
| District47 TAK packs | Licensed for personal use. |
| WFTAK feeds | Need an agency account. |
| Repeater directories | Their terms forbid redistribution. |
| OpenStreetMap, stored | ODbL share-alike would attach to the corpus. A read at setup, as `tools/ftx-map-places.py` does, stays possible. |

## How a phone imports an overlay

- **ATAK** (ATAK-CIV user guide, Import tool and Data Package tool): Import from
  local storage, a KML link with a refresh interval, an HTTP address, or another
  app. Formats include KML, KMZ, GPX, shapefiles, imagery and data package zips.
  Data packages also arrive from a contact or a TAK server. ATAK-CIV's own
  start-up import reads only the app's own data folder; there is no drop folder
  a user fills.
- **iTAK:** KML through the layers tool. As of spring 2024 KML was not supported
  through Data Sync. Data packages arrive through the server and contacts tools.
- **OpenTAKServer 1.8.4** (read from source, not run): `/api/data_packages`, with
  `install_on_enrollment` and `install_on_connection` flags. Whether iTAK honours
  them is unknown.
