#!/usr/bin/env python3
"""Download the places a team needs round its area, one map layer per kind.

Usage:
    ftx_points.py --list
    ftx_points.py --bbox W,S,E,N --out DIR [--layers hospitals,police]

The setup page (ftx_setup.py) uses this for the kinds the administrator ticks,
over the square region_bbox gives. Each kind is one KML file, so a phone user
can show or hide it on its own (TBR-DATA-01). It needs internet once; after
that the files are on the node. A source that fails loses its own kinds only.

Most sources are asked for the area rounded out to whole degrees, so each one
learns roughly where it is. FAA's and FCC's files are the whole country and tell them
nothing. Some kinds join two lists. Most have a backup, asked only when a usual
list fails.
"""

from __future__ import annotations

import argparse
import csv
import functools
import http.client
import io
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

Box = tuple[float, float, float, float]
#: OpenStreetMap tag keys, each with the values of it that count.
Tags = tuple[tuple[str, tuple[str, ...]], ...]
#: Fetches a URL, with a form body for a POST.
Fetch = Callable[[str, bytes | None], bytes]

#: Rows asked for at a time: the smallest maxRecordCount among SERVICES, read
#: from each layer's own description on 2026-12-22.
PAGE_ROWS = 1000
#: A stop for a server that never says it is done, not an expected size.
MAX_PAGES = 200
#: The most one answer may be, so a wrong one cannot fill the node's memory.
MAX_ANSWER_BYTES = 64 << 20
TIMEOUT_S = 90
#: How long to wait before the one retry a busy or failing server gets.
RETRY_S = 5.0
#: Overpass API servers, the public query services for OpenStreetMap, in the
#: order tried. The French one is first because it answered on 2026-12-22, when
#: the main one reset every connection
#: (docs/evidence/TBR-DATA-01/2026-12-22-places-download.md).
OVERPASS = (
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
#: FAA's airport list, a file for the whole country, new every 28 days.
FAA_FILE = "https://nfdc.faa.gov/webContent/28DaySub/extra/{}_APT_CSV.zip"
#: One edition's date; the others are 28 days apart (NASR Subscription page).
FAA_EDITION = date(2026, 11, 26)
FAA_EVERY = timedelta(days=28)
#: The only file read from it. APT_CON.csv beside it holds people's contacts.
FAA_TABLE = "APT_BASE.csv"
#: FCC's registered antenna structures, a file for the whole country.
FCC_FILE = "https://data.fcc.gov/download/pub/uls/complete/r_tower.zip"
#: The most one table in it may unpack to; the largest read was 56 MB.
FCC_TABLE_BYTES = 256 << 20
#: What a source's bad answer can raise while it is read: it loses its kinds.
BAD_ANSWER = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    http.client.HTTPException,
    zipfile.BadZipFile,
)
#: Seconds the Overpass server may spend on the query (its [timeout:] setting;
#: "The default value is 180 seconds", Overpass QL manual).
OVERPASS_TIMEOUT_S = 60
#: OpenStreetMap's licence asks for this wherever its data is shown.
OSM_CREDIT = "(c) OpenStreetMap contributors, ODbL (openstreetmap.org/copyright)"

_USGS = "https://cartowfs.nationalmap.gov/arcgis/rest/services/structures/MapServer/0"
_USGS_2 = "https://carto.nationalmap.gov/arcgis/rest/services/"
_EPA = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/"
_SNAP = (
    "https://services1.arcgis.com/RLQu0rK7h4kbsBq5/arcgis/rest/services/"
    "snap_retailer_location_data/FeatureServer/0"
)
_DOT = "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/"
_HRSA = (
    "https://gisportal.hrsa.gov/server/rest/services/HealthCareFacilities/"
    "HealthCareFacilities/MapServer/"
)


@dataclass(frozen=True)
class Service:
    """One ArcGIS layer that can be asked for an area, and what to keep of it."""

    prefix: str
    url: str
    credit: str
    #: The field that names a record for good, or several with commas between.
    ident: str
    name: str
    where: str = "1=1"
    address: tuple[str, ...] = ()
    #: Label and field for each fact worth showing.
    facts: tuple[tuple[str, str], ...] = ()
    #: A field that is blank when the source cannot say the place is open.
    confirms: str = ""
    #: A field holding the record's own date, in milliseconds since 1970.
    dated: str = ""
    #: What to sort by, where sorting by ident is slow.
    order: str = ""
    #: Something to say of every place in it.
    says: str = ""
    #: Words for a fact the source gives as a code.
    codes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Layer:
    """One kind of place: a tick on the setup page and a switch on a phone."""

    ident: str
    tier: int
    title: str
    #: KML colour, aabbggrr.
    colour: str
    services: tuple[Service, ...] = ()
    osm: Tags = ()
    #: "faa" or "fcc" when it comes from that agency's file.
    national: str = ""
    note: str = ""
    #: Where to ask when a usual list fails and left nothing: another copy
    #: first, then OpenStreetMap by these tags.
    backup: Service | None = None
    osm_backup: Tags = ()


def _usgs(where: str, url: str = _USGS) -> Service:
    return Service(
        "usgs-nsd",
        url,
        "USGS National Structures Dataset",
        "permanent_identifier",
        "name",
        where,
        ("address", "city", "state"),
        dated="loaddate",
    )


def _usgs_2(layer: int) -> Service:
    """Return one kind from USGS's other map server, which holds more kinds."""
    return _usgs("1=1", f"{_USGS_2}structures/MapServer/{layer}")


def _snap(where: str) -> Service:
    return Service(
        "usda-snap",
        _SNAP,
        "USDA SNAP retailer list",
        "Record_ID",
        "Store_Name",
        where,
        ("Store_Street_Address", "City", "State"),
        (("Type", "Store_Type"),),
    )


def _cms(number: int) -> Service:
    return Service(
        "cms",
        f"{_HRSA}{number}",
        "CMS provider list, served by HRSA",
        "CMS_PROVIDER_NUM",
        "FACILITY_NM",
        address=(
            "CMS_PROVIDER_ADDRESS",
            "CMS_PROVIDER_CITY",
            "CMS_PROVIDER_STATE_ABBR",
        ),
        facts=(("Type", "CMS_PROVIDER_CAT_SUB_TYP_DESC"),),
        confirms="CMS_PROVIDER_CAT_SUB_TYP_CD",
    )


#: Said of every OpenStreetMap layer: a blank place on the map proves nothing.
_VOLUNTEERS = "Mapped by volunteers; many are missing."


#: Item 41 of FHWA's Recording and Coding Guide (1995): "Bridge closed to all
#: traffic", "Posted for load", "Posted for other load-capacity restriction
#: (speed, number of vehicles on bridge, etc.)".
_LIMITS = {
    "K": "Closed to all traffic",
    "P": "Weight limit posted",
    "R": "Other limit posted, such as speed or number of vehicles",
}

#: FAA's list again, from the Department of Transportation.
_AIRFIELDS_DOT = Service(
    "faa",
    f"{_DOT}NTAD_Aviation_Facilities/FeatureServer/0",
    "FAA airport list",
    "SITE_NO",
    "ARPT_NAME",
    order="OBJECTID",
)

#: Every layer, in the order the page and the phone list them. The tiers are
#: TBR-DATA-01's: how much a layer matters in a team's first 72 hours alone.
LAYERS = (
    Layer(
        "hospitals",
        1,
        "Hospitals",
        "ff0000ff",
        (_cms(1),),
        note="The list does not say which have an emergency department. Those "
        "marked not confirmed open have no type in it; most veterans and "
        "military hospitals are among them.",
        backup=_usgs_2(49),
    ),
    Layer(
        "clinics",
        1,
        "Clinics",
        "ff6060ff",
        (
            _cms(4),  # rural health clinics
            Service(
                "hrsa",
                f"{_HRSA}18",
                "HRSA health center sites",
                "BPHC_SITE_NUM",
                "SITE_NM",
                address=("SITE_ADDRESS", "SITE_CITY", "SITE_STATE_ABBR"),
            ),
        ),
        note="Federal health centers and rural health clinics; not urgent care.",
        osm_backup=(("amenity", ("clinic",)),),
    ),
    Layer(
        "pharmacies",
        1,
        "Pharmacies",
        "ff8000ff",
        (
            # Stores that take SNAP, picked by name: the list has no such type.
            _snap(
                "UPPER(Store_Name) LIKE '%PHARM%' OR UPPER(Store_Name) LIKE "
                "'%WALGREEN%' OR UPPER(Store_Name) LIKE 'CVS%' OR "
                "UPPER(Store_Name) LIKE '%DRUG%' OR UPPER(Store_Name) LIKE "
                "'RITE AID%'"
            ),
        ),
        osm=(("amenity", ("pharmacy",)),),
        note=f"{_VOLUNTEERS} Drugstores on USDA's SNAP list are added.",
    ),
    Layer(
        "fire-ems",
        1,
        "Fire and EMS stations",
        "ff0060ff",
        # Ambulance stations are on the second server only.
        (_usgs("fcode=74026"), _usgs_2(50)),
        backup=_usgs_2(51),
        osm_backup=(("amenity", ("fire_station",)),),
    ),
    Layer(
        "airfields",
        1,
        "Airports and heliports",
        "ffff8000",
        national="faa",
        note="Public-use airports, and hospital heliports. Private strips are "
        "left out: many are named for the person who owns one.",
        backup=_AIRFIELDS_DOT,
    ),
    Layer(
        "water-points",
        1,
        "Drinking water, springs and wells",
        "ffffc000",
        (
            Service(
                "usgs-gnis",
                f"{_USGS_2}geonames/MapServer/7",
                "USGS place names",
                "gaz_id",
                "gaz_name",
                "gaz_featureclass='Spring'",
                says="Named spring",
            ),
        ),
        osm=(
            ("amenity", ("drinking_water", "water_point")),
            ("natural", ("spring",)),
            ("man_made", ("water_well",)),
        ),
        note=f"{_VOLUNTEERS} The water may not be safe to drink. Treat it.",
    ),
    Layer(
        "food",
        1,
        "Food stores",
        "ff00c000",
        (_snap("Store_Type IN ('Supermarket','Super Store','Grocery Store')"),),
        note="Supermarkets, super stores and grocers; not convenience stores.",
        osm_backup=(("shop", ("supermarket",)),),
    ),
    Layer(
        "fuel",
        1,
        "Fuel stations",
        "ff00a5ff",
        osm=(("amenity", ("fuel",)),),
        note=_VOLUNTEERS,
        backup=Service(
            "epa-ust",
            f"{_EPA}UST_Finder_Feature_Layer_2/FeatureServer/0",
            "EPA underground tank list, 2018 to 2021",
            "Facility_ID",
            "Name",
            "Open_USTs>0",
            ("Address", "City", "State"),
            order="OBJECTID",
            says="Had fuel tanks in use. It may not sell fuel.",
        ),
    ),
    Layer(
        "dams",
        1,
        "High-hazard dams",
        "ff800080",
        (
            Service(
                "usace-nid",
                "https://geospatial.sec.usace.army.mil/dls/rest/services/NID/"
                "National_Inventory_of_Dams_Public_Service/FeatureServer/0",
                "USACE National Inventory of Dams",
                "FEDERAL_ID",
                "NAME",
                "HAZARD_POTENTIAL='High'",
                facts=(("River", "RIVER_OR_STREAM"),),
                dated="DATA_UPDATED",
            ),
        ),
        note="High hazard: failure would probably kill people. Not a condition.",
        # The same record numbers, so a dam keeps its ID. Code 4 is high: on
        # 2026-12-22 it gave the same 39 dams as the Corps' own list.
        backup=Service(
            "usace-nid",
            f"{_DOT}NTAD_Dams/FeatureServer/0",
            "USACE National Inventory of Dams, served by US DOT",
            "federalId",
            "name",
            "publicHazardId='4'",
            facts=(("River", "riverName"), ("Record dated", "dataUpdated")),
            order="OBJECTID",
        ),
    ),
    Layer(
        "chemicals",
        1,
        "Hazardous chemical sites",
        "ff00d7ff",
        (
            Service(
                "epa-rmp",
                f"{_EPA}FRS_INTERESTS_RMP/FeatureServer/0",
                "EPA Risk Management Plan sites",
                "PGM_SYS_ID",
                "PRIMARY_NAME",
                "ACTIVE_STATUS='ACTIVE'",
                ("LOCATION_ADDRESS", "CITY_NAME", "STATE_CODE"),
                order="OBJECTID",
            ),
        ),
        note="Sites that hold enough of a dangerous chemical to need an EPA plan. "
        "Many are farm ammonia and water treatment. Smaller stores are not listed.",
        backup=Service(
            "epa-tri",
            "https://geodata.epa.gov/arcgis/rest/services/OEI/"
            "TRI_Reporting_Facilities/MapServer/0",
            "EPA Toxics Release Inventory",
            "EPA_REGISTRY_ID",
            "FACILITY_NAME",
            address=("STREET_ADDRESS", "CITY", "STATE"),
            facts=(("Industry", "INDUSTRY"), ("Report year", "REPORTING_YEAR")),
        ),
    ),
    Layer(
        "shelters",
        1,
        "Possible shelter sites",
        "ff00ff80",
        (
            Service(
                "fema-nss",
                "https://gis.fema.gov/arcgis/rest/services/NSS/FEMA_NSS/MapServer/5",
                "FEMA and American Red Cross shelter list",
                "shelter_id",
                "shelter_name",
                address=("address_1", "city", "state"),
                facts=(
                    ("Can hold", "evacuation_capacity"),
                    ("Wheelchair access", "wheelchair_accessible"),
                ),
                says="Listed as a possible site. Not known to be open.",
            ),
        ),
        note="Buildings once listed as possible shelters. None is known to be open.",
        # The same shelter numbers.
        backup=Service(
            "fema-nss",
            "https://services1.arcgis.com/CD5mKowwN6nIaqd8/arcgis/rest/services/"
            "HVRA_Source_Data_National_Shelter_Sysetm_Facilities/FeatureServer/0",
            "FEMA shelter list, 2019 copy held by Oregon State University",
            "SHELTER_ID",
            "SHELTER_NA",
            address=("ADDRESS_1", "CITY", "STATE"),
            facts=(("Can hold", "EVACUATION"), ("Wheelchair access", "WHEELCHAIR")),
            says="Listed as a possible site. Not known to be open.",
        ),
    ),
    Layer(
        "police",
        2,
        "Police stations",
        "ffff4040",
        (_usgs("fcode=74034"),),
        backup=_usgs_2(53),
        osm_backup=(("amenity", ("police",)),),
    ),
    Layer(
        "water-plants",
        2,
        "Drinking-water plants",
        "ffff0000",
        osm=(("man_made", ("water_works",)),),
        note=_VOLUNTEERS,
    ),
    Layer(
        "wastewater",
        2,
        "Wastewater plants",
        "ff408080",
        (
            Service(
                "epa-npdes",
                "https://geodata.epa.gov/arcgis/rest/services/OEI/FRS_Wastewater/"
                "MapServer/1",
                "EPA wastewater permits",
                "NPDES_ID",
                "CWP_NAME",
                "CWP_PERMIT_STATUS_DESC<>'Terminated'",
                address=("CWP_STREET", "CWP_CITY", "CWP_STATE"),
                facts=(("Permit", "CWP_PERMIT_STATUS_DESC"),),
            ),
        ),
        osm_backup=(("man_made", ("wastewater_plant",)),),
    ),
    Layer(
        "schools",
        2,
        "Schools and colleges",
        "ff00ffff",
        (_usgs("fcode IN (73002,73003,73004,73005,73006)"),),
        osm_backup=(("amenity", ("school", "college", "university")),),
    ),
    Layer(
        "nursing-homes",
        2,
        "Nursing homes",
        "ffc080ff",
        (_cms(8), _cms(9), _cms(10), _cms(11)),
        osm_backup=(
            ("amenity", ("nursing_home",)),
            ("social_facility", ("nursing_home",)),
        ),
    ),
    Layer(
        "prisons",
        2,
        "Prisons and jails",
        "ff404040",
        (_usgs_2(54),),
        osm_backup=(("amenity", ("prison",)),),
    ),
    Layer(
        "aid-hubs",
        2,
        "Community centers and places of worship",
        "ffffff80",
        osm=(("amenity", ("community_centre", "place_of_worship")),),
        note=f"{_VOLUNTEERS} Where help often gathers, not where it is promised.",
    ),
    Layer(
        "hardware",
        2,
        "Hardware and building supply",
        "ff2080c0",
        osm=(("shop", ("hardware", "doityourself")),),
        note=_VOLUNTEERS,
    ),
    Layer(
        "boat-launches",
        2,
        "Boat launches and marinas",
        "ffff8080",
        osm=(("leisure", ("slipway", "marina")),),
        note=_VOLUNTEERS,
    ),
    Layer(
        "campgrounds",
        3,
        "Campgrounds",
        "ff008000",
        (_usgs("fcode=82008"),),
        backup=_usgs_2(60),
        osm_backup=(("tourism", ("camp_site",)),),
    ),
    Layer(
        "trailheads",
        3,
        "Trailheads",
        "ff004080",
        (_usgs("fcode=82047"),),
        backup=_usgs_2(61),
        osm_backup=(("highway", ("trailhead",)),),
    ),
    Layer(
        "bridges",
        3,
        "Bridges closed or with a limit",
        "ff0000a0",
        (
            Service(
                "fhwa-nbi",
                f"{_DOT}NTAD_National_Bridge_Inventory/FeatureServer/0",
                "FHWA National Bridge Inventory, served by US DOT",
                # Two states can use one structure number.
                "STATE_CODE_001,STRUCTURE_NUMBER_008",
                "FACILITY_CARRIED_007",
                "OPEN_CLOSED_POSTED_041 IN ('K','P','R')",
                ("LOCATION_009",),
                (
                    ("Status", "OPEN_CLOSED_POSTED_041"),
                    ("Crosses", "FEATURES_DESC_006A"),
                    ("Last inspected (month, year)", "DATE_OF_INSPECT_090"),
                ),
                # By its two names a page took 14 s; by this, 2 s.
                order="OBJECTID",
                codes=_LIMITS,
            ),
        ),
        backup=Service(
            "fhwa-nbi",
            "https://geo.dot.gov/server/rest/services/Hosted/"
            "National_Bridge_Inventory/FeatureServer/0",
            "FHWA National Bridge Inventory, June 2023",
            "state_code,structure_",
            "facility_c",
            "open_close IN ('K','P','R')",
            ("location_0",),
            (("Status", "open_close"), ("Crosses", "features_d")),
            order="fid",
            codes=_LIMITS,
        ),
        note="Every other bridge is left out, and one not shown here may still be "
        "closed. The list can be years old: obey the sign on the bridge.",
    ),
    Layer(
        "power-plants",
        3,
        "Power plants",
        "ff00ffc0",
        (
            Service(
                "eia",
                "https://geodata.epa.gov/arcgis/rest/services/OEI/FRS_INTERESTS/"
                "MapServer/8",
                "EIA power plant list, served by EPA",
                "PGM_SYS_ID",
                "PRIMARY_NAME",
                "PGM_SYS_ACRNM='EIA-860' AND "
                "ACTIVE_STATUS IN ('OPERATING','STANDBY/BACKUP','UNKNOWN')",
                ("LOCATION_ADDRESS", "CITY_NAME", "STATE_CODE"),
                (("Status", "ACTIVE_STATUS"),),
            ),
        ),
        note="Solar and wind farms are included. The list does not say which "
        "kind a plant is.",
        osm_backup=(("power", ("plant",)),),
    ),
    Layer(
        "towers",
        3,
        "Radio and cell towers",
        "ffc0c0c0",
        national="fcc",
        note="Towers registered with FCC, mostly those over 200 feet. Many cell "
        "sites are shorter and not listed.",
        osm_backup=(
            ("man_made", ("communications_tower",)),
            ("tower:type", ("communication",)),
        ),
    ),
)
BY_ID = {layer.ident: layer for layer in LAYERS}


@dataclass(frozen=True)
class Place:
    """One point, with an ID that stays the same between downloads."""

    ident: str
    name: str
    lat: float
    lon: float
    credit: str
    details: tuple[str, ...] = ()


class SourceError(ValueError):
    """A source did not give a whole, readable answer."""


def fetch_http(url: str, body: bytes | None = None) -> bytes:
    """Fetch over HTTPS, trying a busy or failing server once more."""
    request = urllib.request.Request(  # noqa: S310 (fixed https addresses above)
        url,
        data=body,
        # FCC's server answered 403 to a request with no Accept (2026-12-22).
        headers={"User-Agent": "reference-points/1", "Accept": "*/*"},
    )
    for last in (False, True):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as r:  # noqa: S310
                data = r.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as e:
            if last or (e.code != http.HTTPStatus.TOO_MANY_REQUESTS and e.code < 500):
                raise
            time.sleep(RETRY_S)
            continue
        if len(data) > MAX_ANSWER_BYTES:
            raise SourceError("the answer was too large")
        return data
    raise SourceError("no answer")  # unreachable; keeps the return type whole


def _json(data: bytes) -> dict[str, Any]:
    try:
        answer = json.loads(data)
    except ValueError as e:
        raise SourceError("the answer was not JSON") from e
    if not isinstance(answer, dict):
        raise SourceError("the answer was not as expected")
    # ArcGIS reports a refused query inside a 200 answer.
    if "error" in answer:
        raise SourceError(f"the source refused: {str(answer['error'])[:200]}")
    return answer


def _text(value: object) -> str:
    """One line of plain text, without characters XML cannot hold."""
    text = "" if value is None else str(value)
    return " ".join(re.sub(r"[^\x20-\ud7ff\ue000-\ufffd]", " ", text).split())[:200]


def inside(box: Box, lat: float, lon: float) -> bool:
    """Whether a point is in the box, edges included."""
    w, s, e, n = box
    return s <= lat <= n and w <= lon <= e


def rough(box: Box) -> Box:
    """Return the box rounded out to whole degrees, so its centre is not told."""
    w, s, e, n = box
    return (
        max(-180.0, math.floor(w)),
        max(-90.0, math.floor(s)),
        min(180.0, math.ceil(e)),
        min(90.0, math.ceil(n)),
    )


def from_service(service: Service, box: Box, fetch: Fetch) -> list[Place]:
    """Every place one ArcGIS layer has in the box."""
    rows = _rows(service, box, fetch)
    if service is _AIRFIELDS_DOT:  # FAA's own columns, so FAA's own rules
        return [p for row in rows if (p := _faa(row["attributes"]))]
    return [p for row in rows if (p := _from_row(service, row))]


def _rows(service: Service, box: Box, fetch: Fetch) -> list[dict[str, Any]]:
    """Every record one ArcGIS layer has in the box, page by page."""
    out: list[dict[str, Any]] = []
    for number in range(MAX_PAGES):
        query = {
            "where": service.where,
            "geometry": ",".join(f"{v:.6f}" for v in box),
            "geometryType": "esriGeometryEnvelope",
            "spatialRel": "esriSpatialRelIntersects",
            "inSR": 4326,
            "outSR": 4326,
            "outFields": "*",
            # Without an order the pages may overlap or leave rows out.
            "orderByFields": service.order or service.ident,
            "resultOffset": number * PAGE_ROWS,
            "resultRecordCount": PAGE_ROWS,
            "f": "json",
        }
        url = f"{service.url}/query?{urllib.parse.urlencode(query)}"
        answer = _json(fetch(url, None))
        rows = answer.get("features")
        if not isinstance(rows, list):
            raise SourceError("the answer held no list of places")
        out += rows
        if len(rows) < PAGE_ROWS and not answer.get("exceededTransferLimit"):
            return out
        if not rows:
            break
    raise SourceError("the source never finished its list")


def _from_row(service: Service, row: dict[str, Any]) -> Place | None:
    has = row.get("attributes") or {}
    spot = row.get("geometry") or {}
    ident = "-".join(t for f in service.ident.split(",") if (t := _text(has.get(f))))
    try:
        lat, lon = float(spot["y"]), float(spot["x"])
    except (KeyError, TypeError, ValueError):
        return None  # a record with no position cannot go on a map
    if not ident:
        return None
    name = _text(has.get(service.name)) or "Unnamed"
    if service.confirms and not _text(has.get(service.confirms)):
        name += " (not confirmed open)"
    details = []
    if address := ", ".join(t for f in service.address if (t := _text(has.get(f)))):
        details.append(address)
    details += [
        f"{label}: {service.codes.get(t, t)}"
        for label, f in service.facts
        if (t := _text(has.get(f)))
    ]
    if service.says:
        details.append(service.says)
    stamp = has.get(service.dated) if service.dated else None
    if isinstance(stamp, (int, float)):
        day = time.strftime("%Y-%m-%d", time.gmtime(stamp / 1000))
        details.append(f"Record dated {day}")
    return Place(
        f"{service.prefix}:{ident}",
        name,
        lat,
        lon,
        service.credit,
        tuple(details),
    )


def faa_editions(today: date) -> list[str]:
    """Return the addresses of the edition in force and the one before it."""
    now = FAA_EDITION + (today - FAA_EDITION) // FAA_EVERY * FAA_EVERY
    return [FAA_FILE.format(d.strftime("%d_%b_%Y")) for d in (now, now - FAA_EVERY)]


def from_faa(fetch: Fetch, today: date) -> list[Place]:
    """Every public-use airport and hospital heliport in FAA's file."""
    error: Exception = SourceError("no edition")
    for url in faa_editions(today):
        try:
            with zipfile.ZipFile(io.BytesIO(fetch(url, None))) as z:
                if z.getinfo(FAA_TABLE).file_size > MAX_ANSWER_BYTES:
                    raise SourceError("the airport list was too large")
                text = z.read(FAA_TABLE).decode("utf-8-sig", "replace")
            return [p for row in csv.DictReader(io.StringIO(text)) if (p := _faa(row))]
        except BAD_ANSWER as e:
            error = e
    raise SourceError(f"FAA's airport list: {error}")


def _faa(row: Mapping[str, Any]) -> Place | None:
    name, kind = _text(row["ARPT_NAME"]), row["SITE_TYPE_CODE"]
    # Some hospital heliports lack the medical flag, so the name counts too.
    medical = row["MEDICAL_USE_FLAG"] == "Y" or "HOSP" in name or "MEDICAL" in name
    if row["ARPT_STATUS"] != "O" or not (
        row["FACILITY_USE_CODE"] == "PU" or (kind == "H" and medical)
    ):
        return None
    return Place(
        # The site number alone is not unique; with the type it is.
        f"faa:{row['SITE_NO']}{kind}",
        name or "Unnamed",
        float(row["LAT_DECIMAL"]),
        float(row["LONG_DECIMAL"]),
        "FAA airport list",
        (
            f"{_text(row['CITY'])}, {_text(row['STATE_CODE'])}",
            {"H": "Heliport", "C": "Seaplane base"}.get(kind, "Airport"),
            f"Identifier: {_text(row['ARPT_ID'])}",
            f"Record dated {_text(row['EFF_DATE']).replace('/', '-')}",
        ),
    )


#: FCC's codes for a structure's type; the rest are said as "Tower".
_FCC_TYPES = {"POLE": "Pole", "BTWR": "Tower on a building", "MAST": "Mast"}


def from_fcc(box: Box, fetch: Fetch) -> list[Place]:
    """Every tower in the box that FCC's file says is built.

    Columns are read by position: the tables have no heading. RA also names the
    person who signed, and EN the owner. Neither is read.
    """
    spots: dict[str, tuple[str, float, float]] = {}
    out = []
    with zipfile.ZipFile(io.BytesIO(fetch(FCC_FILE, None))) as z:
        for has in _fcc_table(z, "CO.dat"):
            try:
                lat = _degrees(*has[6:10])
                lon = _degrees(*has[11:15])
            except (ValueError, TypeError):
                continue  # some records have no position
            if has[5] == "T" and inside(box, lat, lon):
                spots[has[4]] = (has[3], lat, lon)
        built = 0
        for has in _fcc_table(z, "RA.dat"):
            if len(has) < 33 or has[8] != "C":  # C: constructed
                continue
            built += 1
            if has[4] not in spots:
                continue
            number, lat, lon = spots[has[4]]
            kind, height = _FCC_TYPES.get(has[32], "Tower"), _text(has[30])
            details = [
                t for v in (", ".join(filter(None, has[23:26])),) if (t := _text(v))
            ]
            if height:
                details.append(f"Height: {height} m above ground")
            details.append(f"FCC registration {number}")
            out.append(
                Place(
                    f"fcc:{number}",
                    f"{kind} {number}",
                    lat,
                    lon,
                    "FCC antenna structure registrations",
                    tuple(details),
                )
            )
    if not built:
        raise SourceError("FCC's file held no towers, so its layout has changed")
    return out


def _fcc_table(z: zipfile.ZipFile, name: str) -> Iterable[list[str]]:
    if z.getinfo(name).file_size > FCC_TABLE_BYTES:
        raise SourceError("FCC's file was too large")
    with z.open(name) as f:
        for line in io.TextIOWrapper(f, "latin-1"):
            yield line.rstrip("\r\n").split("|")


def _degrees(d: str, m: str, s: str, side: str) -> float:
    value = int(d) + int(m) / 60 + float(s) / 3600
    return -value if side in ("S", "W") else value


def osm_query(tags: Iterable[Tags], box: Box) -> str:
    """One Overpass query for every kind asked for."""
    w, s, e, n = box
    values: dict[str, set[str]] = {}
    for one in tags:
        for key, wanted in one:
            values.setdefault(key, set()).update(wanted)
    parts = "".join(
        f'nwr["{key}"~"^({"|".join(sorted(wanted))})$"];'
        for key, wanted in sorted(values.items())
    )
    return (
        f"[out:json][timeout:{OVERPASS_TIMEOUT_S}]"
        f"[bbox:{s:.6f},{w:.6f},{n:.6f},{e:.6f}];({parts});out center tags;"
    )


def _elements(body: bytes, fetch: Fetch) -> list[dict[str, Any]]:
    """Return the first server's whole answer to the query."""
    error: Exception = SourceError("no server")
    for server in OVERPASS:
        try:
            answer = _json(fetch(server, body))
            rows = answer.get("elements")
            # Overpass answers 200 with what it had so far and a "remark" when
            # it runs out of time or memory: a remark means places are missing.
            if answer.get("remark") or not isinstance(rows, list):
                raise SourceError(f"stopped early: {_text(answer.get('remark'))}")
        except BAD_ANSWER as e:
            error = e
            continue
        return rows
    raise SourceError(f"OpenStreetMap: {error}")


def from_osm(asked: dict[str, Tags], box: Box, fetch: Fetch) -> dict[str, list[Place]]:
    """Every asked kind's places in OpenStreetMap, from one query."""
    query = osm_query(asked.values(), box)
    body = urllib.parse.urlencode({"data": query}).encode()
    rows = _elements(body, fetch)
    out: dict[str, list[Place]] = {ident: [] for ident in asked}
    for row in rows:
        tags = row.get("tags") or {}
        spot = row.get("center") or row
        try:
            lat, lon = float(spot["lat"]), float(spot["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        for ident, wanted in asked.items():
            kind = next((tags[k] for k, v in wanted if tags.get(k) in v), None)
            if kind is None:
                continue
            details = [_text(kind).replace("_", " ").capitalize()]
            street = [tags.get(f"addr:{p}") for p in ("housenumber", "street", "city")]
            if address := " ".join(t for v in street if (t := _text(v))):
                details.append(address)
            if tags.get("drinking_water") == "no":
                details.append("Marked not for drinking")
            out[ident].append(
                Place(
                    f"osm:{row.get('type')}/{row.get('id')}",
                    _text(tags.get("name")) or details[0],
                    lat,
                    lon,
                    OSM_CREDIT,
                    tuple(details),
                )
            )
    return out


def _merged(places: list[Place]) -> list[Place]:
    """Drop a place two lists both hold: one name, within about 100 m."""
    seen: dict[tuple[str, float, float], Place] = {}
    for p in places:
        seen.setdefault((p.name.casefold(), round(p.lat, 3), round(p.lon, 3)), p)
    return list(seen.values())


def gather(
    wanted: Iterable[str],
    box: Box,
    fetch: Fetch = fetch_http,
    progress: Callable[[str], None] = lambda _title: None,
    today: Callable[[], date] = date.today,
) -> tuple[dict[str, list[Place]], dict[str, str]]:
    """Return each kind's places in the box, and why for each that failed.

    A kind in both is second best: a usual list of its failed. It holds what its
    other lists gave and what its backup added, so it may be incomplete.
    """
    asked = set(wanted)
    layers = [layer for layer in LAYERS if layer.ident in asked]
    wide = rough(box)
    found: dict[str, list[Place]] = {}
    failed: dict[str, str] = {}

    def lost(ident: str, e: Exception) -> None:
        why = _text(e) or type(e).__name__
        failed[ident] = f"{failed[ident]}; then {why}" if ident in failed else why

    def ask(ident: str, source: Callable[[], list[Place]]) -> list[Place] | None:
        """Return one list's places, or None once why it failed is noted."""
        try:
            return source()
        except BAD_ANSWER as e:
            lost(ident, e)
            return None

    def second(layer: Layer) -> list[Place]:
        backup = layer.backup
        if backup is None:
            return []
        return ask(layer.ident, lambda: from_service(backup, wide, fetch)) or []

    osm = {layer.ident: layer.osm for layer in layers if layer.osm}
    for layer in (x for x in layers if x.services or x.national):
        progress(layer.title)
        lists = [ask(layer.ident, one) for one in _usual(layer, box, fetch, today)]
        places = [p for one in lists for p in one or []]
        if None in lists:
            more = second(layer)
            places += more
            if layer.osm_backup and not more:
                osm[layer.ident] = layer.osm_backup
        found[layer.ident] = _merged(places) if len(lists) > 1 else places
    if osm:
        progress("OpenStreetMap")
        try:
            mapped = from_osm(osm, wide, fetch)
        except BAD_ANSWER as e:
            mapped = {}
            for ident in osm:
                lost(ident, e)
        for ident in osm:
            places = found.get(ident, [])
            # A kind whose usual list is OpenStreetMap has not tried its backup.
            if not mapped and BY_ID[ident].osm:
                places = places + second(BY_ID[ident])
            found[ident] = _joined(mapped.get(ident, []), places)
    for ident, places in found.items():
        once = {p.ident: p for p in places if inside(box, p.lat, p.lon)}
        found[ident] = sorted(once.values(), key=lambda p: (p.name, p.ident))
    # Second best and empty is no proof there is nothing: the kind failed.
    found = {k: v for k, v in found.items() if v or k not in failed}
    return found, failed


def _usual(
    layer: Layer, box: Box, fetch: Fetch, today: Callable[[], date]
) -> list[Callable[[], list[Place]]]:
    """Return what to call for each of a kind's usual lists."""
    if layer.national == "faa":
        return [lambda: from_faa(fetch, today())]
    if layer.national == "fcc":
        return [lambda: from_fcc(box, fetch)]
    wide = rough(box)
    return [functools.partial(from_service, s, wide, fetch) for s in layer.services]


def _joined(first: list[Place], second: list[Place]) -> list[Place]:
    """Add to one list what the second has more than about 100 m from it."""
    near = {
        (round(p.lat * 1000) + i, round(p.lon * 1000) + j)
        for p in first
        for i in (-1, 0, 1)
        for j in (-1, 0, 1)
    }
    return first + [
        p for p in second if (round(p.lat * 1000), round(p.lon * 1000)) not in near
    ]


def note(layer: Layer, second_best: bool) -> str:
    """Return what to say of a kind, and that a usual list of its failed."""
    if not second_best:
        return layer.note
    said = "A usual list did not answer, so this may be incomplete."
    if layer.osm_backup:
        said += " It may be from OpenStreetMap, mapped by volunteers."
    return f"{said} {layer.note}".strip()


def area_label(box: Box) -> str:
    """Name an area by its centre, to tell one download's layers from another's."""
    lat, lon = (box[1] + box[3]) / 2, (box[0] + box[2]) / 2
    return (
        f"{abs(lat):.2f} {'N' if lat >= 0 else 'S'} "
        f"{abs(lon):.2f} {'E' if lon >= 0 else 'W'}"
    )


def kml(
    layer: Layer, places: list[Place], day: str, area: str, second_best: bool = False
) -> str:
    """One kind as KML. No icon file is named: a phone has no internet for it."""
    root = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    doc = ET.SubElement(root, "Document")
    # The tier leads the name, so a phone's list sorts by it.
    ET.SubElement(doc, "name").text = f"{layer.tier} {layer.title}, {area}, {day}"
    credit = sorted({p.credit for p in places})
    ET.SubElement(doc, "description").text = "\n".join(
        [
            f"Downloaded {day}. A place may have closed or moved since.",
            *filter(None, [note(layer, second_best)]),
            *credit,
        ]
    )
    style = ET.SubElement(doc, "Style", id="place")
    ET.SubElement(ET.SubElement(style, "IconStyle"), "color").text = layer.colour
    for p in places:
        mark = ET.SubElement(doc, "Placemark")
        ET.SubElement(mark, "name").text = p.name
        ET.SubElement(mark, "description").text = "\n".join(
            [*p.details, f"Source: {p.credit}", f"Downloaded {day}", f"ID {p.ident}"]
        )
        ET.SubElement(mark, "styleUrl").text = "#place"
        point = ET.SubElement(mark, "Point")
        ET.SubElement(point, "coordinates").text = f"{p.lon:.6f},{p.lat:.6f}"
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, "unicode")


def file_name(layer: Layer) -> str:
    """Return a kind's file name; the tier leads so files sort by it."""
    return f"{layer.tier}-{layer.ident}.kml"


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--list", action="store_true", help="show the kinds and stop")
    p.add_argument("--bbox", help="W,S,E,N in degrees")
    p.add_argument("--out", type=Path)
    p.add_argument("--layers", help="kinds, comma-separated (default: all)")
    a = p.parse_args(argv)
    if a.list:
        for layer in LAYERS:
            print(f"{layer.tier}  {layer.ident:14} {layer.title}")
        return 0
    if not a.bbox or not a.out:
        p.error("--bbox and --out are needed")
    w, s, e, n = (float(v) for v in a.bbox.split(","))
    wanted = a.layers.split(",") if a.layers else list(BY_ID)
    if unknown := set(wanted) - set(BY_ID):
        p.error(f"no such kind: {', '.join(sorted(unknown))}")
    found, failed = gather(wanted, (w, s, e, n))
    a.out.mkdir(parents=True, exist_ok=True)
    day, area = time.strftime("%Y-%m-%d", time.gmtime()), area_label((w, s, e, n))
    for ident, places in found.items():
        layer = BY_ID[ident]
        text = kml(layer, places, day, area, ident in failed)
        (a.out / file_name(layer)).write_text(text, "utf-8")
        print(f"{len(places):6d}  {ident}{' (second best)' * (ident in failed)}")
    for ident, why in failed.items():
        print(f"FAILED  {ident}: {why}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
