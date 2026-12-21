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

### USDA SNAP authorized retailers

- **Page:** `https://www.fns.usda.gov/snap/retailer/historicaldata`, offering
  `snap-retailer-locator-data2005-2025.zip`; the locator page says the data is
  current to 2025-12-31 and gives each store's latitude and longitude. Reached
  on 2026-12-21; the file was not downloaded or counted.
- Every store authorised to take SNAP benefits, from supermarkets to
  convenience stores, so it is the public list of where food is sold.
- **Terms:** USDA public data; to be read before a build.

### HRSA health centres

- **Page:** `https://data.hrsa.gov/data/download`, offering "Health Center
  Program Service Delivery and Look-Alike Sites". Reached on 2026-12-21; not
  downloaded or counted.
- Federally funded community health centres, which often stay open, or open
  first, when hospitals are overwhelmed.
- **Terms:** HRSA public data; to be read before a build.

### Symbols

- NAPSG Foundation public-safety symbol set: PNG and SVG, CC BY 4.0. No TAK icon
  set is published; one would be built from it, with the attribution carried in
  the package.

## Sources not measured

Named in the trade with estimated counts, marked `est.` there: the CMS hospital,
dialysis and nursing-home files, the FCC PSAP registry, the USACE National
Inventory of Dams, EIA-860 power plants, the EPA Toxics Release Inventory and
Facility Registry Service, the FHWA National Bridge Inventory and the NCES school
files. The USACE National Levee Database (`levees.sec.usace.army.mil`) did not
answer from the survey machine on 2026-12-21. OpenStreetMap (Overpass and
Geofabrik) was not reachable from the survey machine; it is the only open source
found for pharmacies, fuel stations, water points, places of worship and boat
launches.

## Sources not usable

| Source | Why not |
| --- | --- |
| HIFLD Open | The federal aggregate closed in August 2025. |
| District47 TAK packs | Licensed for personal use. |
| WFTAK feeds | Need an agency account. |
| Repeater directories | Their terms forbid redistribution. |

OpenStreetMap was listed here as not usable in the first draft, because its
share-alike licence would attach to a stored corpus. On 2026-12-21 the Program
Owner directed that it be used, kept in its own file under that licence; see the
trade.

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
- **Showing and hiding layers:** in ATAK-CIV's source,
  `FeatureSetHierarchyListItem` (the overlay list's entry for an imported file
  and for each folder in it) implements `Visibility`, so each file and each
  folder has its own switch. Read from source, not run.
- **iTAK's Layers screen**, seen in a screenshot from the Program Owner's phone
  on 2026-12-21 (iTAK version not recorded; the picture is not committed,
  because its map shows a location). Its add menu offers Add Tactical 12, Add
  Shape, Add Ruler, Add Route, **Add Overlay** and **Add Mission Package**, so a
  KML file and a data package are both imported from this screen. The screen
  also has switches for **Clustering**, which groups nearby markers, and
  **Points Of Interest**, which appears to be the base map's own places from
  the online map provider (not checked offline). The Markers row carries a round
  mark that shows or hides it. No overlay had been imported, so how an imported
  file's row switches, and whether folders inside a file switch, was not seen.
- **iTAK's Add Mission Package**, in a second screenshot the same day: Local
  Device, Download from Server, Create New.
- **iTAK, one package with layers and a map source: failed.** On 2026-12-21
  the Program Owner imported a test mission package on iTAK (Layers, Add Mission
  Package, Local Device; iTAK version not recorded). It held a manifest, two KML
  files (one with two folders) and a custom map source file, and no connection.
  iTAK listed the package by name with no geospatial elements, loaded neither
  layer nor the map source, and closed during the import; on reopening, the
  package was listed and nothing else had changed. The likely reading, not yet
  confirmed, is that iTAK takes only TAK items (CoT markers and shapes) from a
  mission package, not files. Four smaller tests were sent the same day to
  separate the causes: CoT markers in a package, one KML in a package, a bare
  KML through Add Overlay, and a bare map source file.
- **iTAK in public sources.** iTAK's source is not public and there is no public
  user manual. Its App Store version notes (read 2026-12-21; latest 2.12.3,
  08/08/2025; `https://apps.apple.com/us/app/itak/id1561656396`) say:
  - 2.8.1 "Adds the functionality for KML/KMZ files import for a network link to
    be automatically synced at a user specified interval" and "Adds
    functionality to import an Overlay from a network link" (checked on the
    page).
  - 2.9.4/2.9.5: "Resolved issue where mission packages that only contained a
    basemap would fail to import" (checked on the page), so a package can carry
    a basemap.
  - Other notes found by a research agent and not checked one by one: 2.9.0
    added a Files tool that loads files from the device or a remote link; 2.9.6
    fixed a crash parsing certain KML; 2.10.0 reworked Layers into folders by
    object type; 2.11.0 fixed map objects in received packages not rendering;
    2.12.3 added QR codes in the TAK registration JSON format.

  The wildland fire TAK programme's iTAK training page
  (`https://wftak.wildfire.gov/pages/itak-training`, spring 2024; not opened
  here, found by the research agent) says KML is imported through the Layers
  tool and is not shared through Data Sync. A third-party guide
  (`https://mytecknet.com/creating-tak-data-packages-for-enrollment/`, October
  2024) says the iTAK connection zip "requires the certs and config.pref files
  only" at its root. No public source says iTAK installs KML, a map source,
  preferences or certificates from inside a mission package, or that it asks a
  server for device profiles or packages on connection.
- **One ATAK file for connection, map and points.** OpenTAKServer's
  `certificate_authority.generate_zip` (1.8.4) makes the ATAK connection file as
  a mission package: a `MANIFEST/manifest.xml` listing `preference.pref` and two
  `.p12` certificates, wrapped in an outer package for WinTAK. Its preferences
  turn on `deviceProfileEnableOnConnect`. ATAK-CIV's `MissionPackageExtractor`
  passes every listed file to the import sorters from
  `ImportFilesTask.GetSorters`, which include `ImportPrefSort`, `ImportCertSort`,
  `ImportKMLSort` and `ImportLayersSort`. The iTAK file is a flat zip of
  `config.pref` and the two certificates, with no manifest. Read from source,
  not run.
- **OpenTAKServer's device-profile endpoint** (`device_profile_marti_api.py`,
  1.8.4): on enrollment it adds map source files (this deployment turns that off,
  `os/ftx-2027-iec/ots_config.py`, because its sources are on the internet) and
  data packages marked `install_on_enrollment`; on connection it adds data
  packages marked `install_on_connection`, filtered to those published since the
  phone's last sync. Read from source, not run.
