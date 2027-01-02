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
nothing. A kind asks every list it has and shows a place on several of them once.
Many have a backup, asked only when a usual list fails.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import fnmatch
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
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import ftx_tiles

Box = tuple[float, float, float, float]
#: OpenStreetMap tag keys, each with the values of it that count.
Tags = tuple[tuple[str, tuple[str, ...]], ...]
#: Fetches a URL, with a form body for a POST. A third value asks for part of a
#: file: its first byte and how many.
Fetch = Callable[..., bytes]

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

#: Overture Maps: business listings from Meta, Microsoft and others, monthly. Its
#: catalog names the release in force; its tiles hold every place at full zoom.
OVERTURE_CATALOG = "https://stac.overturemaps.org/catalog.json"
#: tiles.overturemaps.org answers 410 Gone since some time in 2026 (BB-197).
OVERTURE_TILES = (
    "https://overturemaps-extras-us-west-2.s3.amazonaws.com/tiles/{}/places.pmtiles"
)
OVERTURE_CREDIT = "Overture Maps Foundation, overturemaps.org (CDLA-Permissive-2.0)"
#: Overture scores each place from 0 to 1 for whether it exists. Lower than this
#: is more likely wrong than right by its own estimate.
OVERTURE_LEAST = 0.5
#: All the Places: what chains publish on their own store finders, weekly.
CHAINS_LATEST = "https://data.alltheplaces.xyz/runs/latest.json"
CHAINS_CREDIT = "All the Places, alltheplaces.xyz (CC0)"

#: Two entries this near, in metres, are one place on a map whatever their names.
SAME_SPOT_M = 40
#: This near, they are one if either has no name of its own.
SAME_UNNAMED_M = 100
#: This near, they are one if the names agree: lists differ on where the door is.
SAME_NAME_M = 400
METRES_PER_DEGREE = 111_320
#: Whose entries nobody official has checked, by how their IDs start.
UNOFFICIAL = ("osm", "overture", "atp")
#: One person's practice: "Dr. A Person", "A Person, MD". Two names are asked for,
#: so "City MD" stays, and the title ends the name or a comma follows, so a church
#: with "do" in its name stays. A name with no title cannot be told from a shop's.
_PERSON = re.compile(
    r"^dr\.? [\w.'-]+ [\w.' -]+|"
    r"^[\w.'-]+ [\w.' -]+,? (m\.?d|d\.?o|d\.?d\.?s|pharmd|r\.?n)\.?(,|$| p\.?c\b)"
)
_PLACE_WORD = re.compile(
    r"\b(academy|cent(er|re)|church|clinic|college|health|hospital|house|market|park"
    r"|pharmacy|school|station|store|urgent|chapel|temple|care)\b"
)
#: A warning that outlives a merge, whichever list gave it.
NOT_FOR_DRINKING = "Marked not for drinking"
#: The side, in degrees, of the squares places are compared within and next to:
#: over SAME_NAME_M anywhere in the United States.
CELL = 0.012
#: Words that do not tell one place of a kind from another.
_COMMON = frozenset(
    "a and at co company in inc llc of the pharmacy drug drugs store stores gas fuel "
    "station grocery market hardware place worship community centre center".split()
)

_NCES = "https://nces.ed.gov/opengis/rest/services/"
_FRS = "https://geodata.epa.gov/arcgis/rest/services/OEI/FRS_INTERESTS/MapServer/8"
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
    #: All the Places, by the same kind of tags.
    chains: Tags = ()
    #: Overture's own names for the kind. Left out where its entries under that
    #: name were mostly something else (docs/evidence/TBR-DATA-01).
    overture: tuple[str, ...] = ()
    #: What an Overture name must hold to count, where many did not belong.
    named: str = ""
    #: What a volunteer's or a business's entry is dropped for having in its name.
    never: str = ""
    #: What marks a place of the kind that people may not find help at.
    aside: str = ""
    #: Another copy to ask when a federal list fails or nothing else is found.
    backup: Service | None = None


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


def _nces(name: str, ident: str) -> Service:
    return Service(
        "nces",
        f"{_NCES}{name}/MapServer/0",
        "National Center for Education Statistics",
        ident,
        "NAME",
        address=("STREET", "CITY", "STATE"),
        facts=(("School year", "SCHOOLYEAR"),),
    )


def _frs(where: str, says: str) -> Service:
    """Return one kind of site from EPA's register of every site it regulates."""
    return Service(
        "epa-frs",
        _FRS,
        "EPA Facility Registry Service",
        # One site can be on the register several times over.
        "REGISTRY_ID",
        "PRIMARY_NAME",
        where,
        ("LOCATION_ADDRESS", "CITY_NAME", "STATE_CODE"),
        order="OBJECTID",
        says=says,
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
#: A note for kinds that join volunteers' places and business listings.
_UNCHECKED = "From volunteers and business listings; some are wrong or missing."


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
        (_cms(1), _usgs_2(49)),
        note="The list does not say which have an emergency department. Those "
        "marked not confirmed open have no type in it; most veterans and "
        "military hospitals are among them.",
        osm=(("amenity", ("hospital",)),),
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
            Service(
                "va",
                f"{_HRSA}13",
                "Veterans Health Administration sites, served by HRSA",
                "VHA_STA_NO",
                "VHA_STA_NAME",
                "VHA_MOBILE=0",
                says="For veterans",
            ),
        ),
        note="Health centers, rural and VA clinics, and urgent care.",
        osm=(("amenity", ("clinic",)),),
        overture=(
            "urgent_care_clinic",
            "walk_in_clinic",
            "emergency_or_urgent_care_facility",
            "primary_care_or_general_clinic",
        ),
        named=r"\b(clinic|urgent|immediate|walk.?in|family care)\b",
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
        note=_UNCHECKED,
        chains=(("amenity", ("pharmacy",)),),
        overture=("pharmacy", "drugstore"),
    ),
    Layer(
        "fire-ems",
        1,
        "Fire and EMS stations",
        "ff0060ff",
        # Ambulance stations are on the second server only.
        (_usgs("fcode=74026"), _usgs_2(50)),
        backup=_usgs_2(51),
        osm=(("amenity", ("fire_station",)),),
        overture=("fire_station", "ambulance_or_ems_service"),
        named=r"\b(fire|ems|ambulance|rescue|station)\b",
        never=r"equipment|extinguisher|foundation|\bfire inspection\b",
        aside=r"\b(training|(fire|ems|services?) academy|prevention|inspector)\b",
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
        osm=(("shop", ("supermarket",)),),
        chains=(("shop", ("supermarket",)),),
        overture=(
            "grocery_store",
            "supermarket",
            "superstore",
            "warehouse_club",
            "international_grocery_store",
            "mexican_grocery_store",
            "asian_grocery_store",
        ),
    ),
    Layer(
        "fuel",
        1,
        "Fuel stations",
        "ff00a5ff",
        osm=(("amenity", ("fuel",)),),
        note=_UNCHECKED,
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
        chains=(("amenity", ("fuel",)),),
        overture=("gas_station", "fueling_station", "truck_gas_station", "truck_stop"),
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
            Service(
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
        note="Sites that hold enough of a dangerous chemical to need an EPA plan, "
        "and plants that report toxic releases. Many are farm ammonia and water "
        "treatment. Smaller stores are not listed.",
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
        osm=(("amenity", ("police",)),),
        overture=("police_station",),
        named=r"\b(police|sheriff|marshal|law enforcement|highway patrol)\b",
        never=r"speed trap|equipment|association|f\w*ternal order|benevolent|society"
        r"|foundation|geese",
        aside=r"\b(swat|special weapons|explosives|bomb|training|impound|k-?9"
        r"|(police|enforcement|safety) academy|animal control|unit|squad|task force"
        r"|internal|detectives?|investigations?|property clerk|youth bureau"
        r"|crime lab|special victims)\b",
    ),
    Layer(
        "water-plants",
        2,
        "Drinking-water plants",
        "ffff0000",
        (
            _frs(
                "INTEREST_TYPE='WATER TREATMENT PLANT' AND ACTIVE_STATUS='ACTIVE'",
                "Placed by its address, which may be the utility's office",
            ),
        ),
        osm=(("man_made", ("water_works",)),),
        note="Plants of public water systems. Some stand for a well or a small "
        "system, and some are placed at an office.",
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
            # The same permit numbers, so one on both lists shows once.
            Service(
                "epa-npdes",
                _FRS,
                "EPA Facility Registry Service",
                "PGM_SYS_ID",
                "PRIMARY_NAME",
                "INTEREST_TYPE='POTW' AND ACTIVE_STATUS<>'TERMINATED'",
                ("LOCATION_ADDRESS", "CITY_NAME", "STATE_CODE"),
                order="OBJECTID",
            ),
        ),
        osm=(("man_made", ("wastewater_plant",)),),
    ),
    Layer(
        "schools",
        2,
        "Schools and colleges",
        "ff00ffff",
        (
            _usgs("fcode IN (73002,73003,73004,73005,73006)"),
            _nces("K12_School_Locations/EDGE_GEOCODE_PUBLICSCH_2425", "NCESSCH"),
            _nces("K12_School_Locations/EDGE_GEOCODE_PRIVATESCH_2324", "PPIN"),
            _nces(
                "Postsecondary_School_Locations/EDGE_GEOCODE_POSTSECONDARYSCH_2526",
                "UNITID",
            ),
        ),
        osm=(("amenity", ("school", "college", "university")),),
    ),
    Layer(
        "nursing-homes",
        2,
        "Nursing homes",
        "ffc080ff",
        (_cms(8), _cms(9), _cms(10), _cms(11)),
        osm=(
            ("amenity", ("nursing_home",)),
            ("social_facility", ("nursing_home",)),
        ),
        overture=("assisted_living_facility",),
    ),
    Layer(
        "prisons",
        2,
        "Prisons and jails",
        "ff404040",
        (_usgs_2(54),),
        osm=(("amenity", ("prison",)),),
        overture=("jail_or_prison",),
        named=r"\b(jail|prison|detention|correctional)\b",
    ),
    Layer(
        "aid-hubs",
        2,
        "Community centers and places of worship",
        "ffffff80",
        osm=(("amenity", ("community_centre", "place_of_worship")),),
        note=f"{_UNCHECKED} Where help often gathers, not where it is promised.",
        overture=(
            "community_center",
            "food_bank",
            "homeless_shelter",
            "*place_of_worship",
        ),
    ),
    Layer(
        "hardware",
        2,
        "Hardware and building supply",
        "ff2080c0",
        osm=(("shop", ("hardware", "doityourself")),),
        note=_UNCHECKED,
        chains=(("shop", ("hardware", "doityourself")),),
        overture=("hardware_store", "lumber_store"),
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
        osm=(("tourism", ("camp_site",)),),
        overture=("campground", "rv_park"),
    ),
    Layer(
        "trailheads",
        3,
        "Trailheads",
        "ff004080",
        (_usgs("fcode=82047"),),
        backup=_usgs_2(61),
        osm=(("highway", ("trailhead",)),),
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
                _FRS,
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
        osm=(("power", ("plant",)),),
    ),
    Layer(
        "towers",
        3,
        "Radio and cell towers",
        "ffc0c0c0",
        national="fcc",
        note="Towers registered with FCC, mostly those over 200 feet. Many cell "
        "sites are shorter and not listed.",
        osm=(
            ("man_made", ("communications_tower",)),
            ("tower:type", ("communication",)),
        ),
    ),
)
#: What each tier means to the person choosing.
TIERS = {
    1: "Tier 1: needed first",
    2: "Tier 2: useful next",
    3: "Tier 3: getting around, power and radio",
}
BY_ID = {layer.ident: layer for layer in LAYERS}

#: Words one list puts in a hospital's name and another leaves out: on an iPhone,
#: 2026-12-29, one campus had a pin as a "Medical Center" and another as a
#: "Hospital" (B-72). Compared without them, near names make one pin.
_HOSPITAL_WORDS = frozenset(
    "hospital hospitals medical health healthcare campus system".split()
)
#: The kinds whose names are compared that way, and the words left out.
NEARLY_SAME = {"hospitals": _HOSPITAL_WORDS}


@dataclass(frozen=True)
class Place:
    """One point, with an ID that stays the same between downloads."""

    ident: str
    name: str
    lat: float
    lon: float
    credit: str
    details: tuple[str, ...] = ()


#: The places of each kind.
Found = dict[str, list[Place]]


class SourceError(ValueError):
    """A source did not give a whole, readable answer."""


def fetch_http(
    url: str, body: bytes | None = None, part: tuple[int, int] | None = None
) -> bytes:
    """Fetch over HTTPS, trying a busy or failing server once more."""
    if not url.startswith("https://"):  # one address comes from a source's answer
        raise SourceError("not a secure address")
    request = urllib.request.Request(  # noqa: S310 (fixed https addresses above)
        url,
        data=body,
        # FCC's server answered 403 to a request with no Accept (2026-12-22).
        headers={"User-Agent": "reference-points/1", "Accept": "*/*"},
    )
    if part:
        first, many = part
        request.add_header("Range", f"bytes={first}-{first + many - 1}")
    for last in (False, True):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as r:  # noqa: S310
                if part and r.status != http.HTTPStatus.PARTIAL_CONTENT:
                    raise SourceError("the server sent the whole file, not a part")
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
    raise error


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
                details.append(NOT_FOR_DRINKING)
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


def _from_tiles(
    url: str, box: Box, fetch: Fetch
) -> Iterator[tuple[float, float, dict[str, Any]]]:
    """Give what one world-wide tile file has in and just round the box."""
    return ftx_tiles.points(lambda at, many: fetch(url, None, (at, many)), box)


def from_chains(asked: Iterable[Layer], box: Box, fetch: Fetch) -> Found:
    """Every asked kind's places in All the Places."""
    out: Found = {layer.ident: [] for layer in asked}
    for lat, lon, has in _from_tiles(
        _json(fetch(CHAINS_LATEST, None))["pmtiles_url"], box, fetch
    ):
        for ident in out:
            if not any(has.get(k) in v for k, v in BY_ID[ident].chains):
                continue
            details = [
                ", ".join(
                    t
                    for f in ("addr:street_address", "addr:city", "addr:state")
                    if (t := _text(has.get(f)))
                ),
                "From the chain's own store finder",
            ]
            name, brand = _text(has.get("name")), _text(has.get("brand"))
            if brand.casefold() not in name.casefold():
                # Some chains name a store by its town or a number alone.
                name = f"{brand} ({name})" if name else brand
            out[ident].append(
                Place(
                    f"atp:{has['@spider']}/{has.get('ref') or f'{lat:.5f},{lon:.5f}'}",
                    name or "Unnamed",
                    lat,
                    lon,
                    CHAINS_CREDIT,
                    tuple(filter(None, details)),
                )
            )
    return out


def from_overture(asked: Iterable[Layer], box: Box, fetch: Fetch) -> Found:
    """Every asked kind's places in the Overture release in force."""
    out: Found = {layer.ident: [] for layer in asked}
    release = _json(fetch(OVERTURE_CATALOG, None))["latest"]
    for lat, lon, has in _from_tiles(OVERTURE_TILES.format(release), box, fetch):
        kind = json.loads(has.get("taxonomy") or "{}").get("primary") or ""
        if (
            has.get("confidence", 0) < OVERTURE_LEAST
            or has.get("operating_status") == "permanently_closed"
        ):
            continue
        name = _text(has.get("@name"))
        for ident in out:
            layer = BY_ID[ident]
            if not any(fnmatch.fnmatchcase(kind, w) for w in layer.overture):
                continue
            if layer.named and not re.search(layer.named, name.casefold()):
                continue
            where = (json.loads(has.get("addresses") or "[]") or [{}])[0]
            address = ", ".join(
                t for f in ("freeform", "locality") if (t := _text(where.get(f)))
            )
            out[ident].append(
                Place(
                    f"overture:{has['id']}",
                    name or "Unnamed",
                    lat,
                    lon,
                    OVERTURE_CREDIT,
                    (*filter(None, [address]), "From business listings, not checked"),
                )
            )
    return out


@functools.cache
def _words(name: str, also: frozenset[str] = frozenset()) -> frozenset[str]:
    """Return what in a name tells it from others of its kind.

    With ``also``, those words are left out too, and "St" is read as "Saint", as
    a hospital's name is written either way (NEARLY_SAME).
    """
    plain = name.casefold().replace("'", "").replace("\u2019", "")
    words = re.findall(r"[^\W\d_]+", plain)
    if also:
        words = ["saint" if w == "st" else w for w in words]
    return frozenset(w for w in words if w not in _COMMON and w not in also)


def _metres(a: Place, b: Place) -> float:
    east = (a.lon - b.lon) * math.cos(math.radians(a.lat))
    return math.hypot(a.lat - b.lat, east) * METRES_PER_DEGREE


def _same(a: Place, b: Place, kind: str = "") -> bool:
    """Say whether two lists mean one place of a kind."""
    source, other = (p.ident.split(":")[0] for p in (a, b))
    if source == other != "overture":
        return a.ident == b.ident  # a list knows its own entries apart
    apart = _metres(a, b)
    if apart > SAME_NAME_M or apart <= SAME_SPOT_M:  # a city has millions of pairs
        return apart <= SAME_SPOT_M
    one, two = _words(a.name), _words(b.name)
    if not one or not two:
        return apart <= SAME_UNNAMED_M
    if one <= two or two <= one:
        return True
    also = NEARLY_SAME.get(kind)
    if not also:
        return False
    # B-72: the same hospital under two names, so long as each keeps a word of
    # its own: "Medical Center" alone names no hospital.
    one, two = _words(a.name, also), _words(b.name, also)
    return bool(one and two) and (one <= two or two <= one)


def _fuller(name: str, than: str) -> bool:
    """Whether a name says more than another: more words, or else more letters."""
    words = len(re.findall(r"[^\W_]+", name)), len(re.findall(r"[^\W_]+", than))
    return words[0] > words[1] or (words[0] == words[1] and len(name) > len(than))


def _joined(first: list[Place], second: list[Place], kind: str = "") -> list[Place]:
    """Add to one list what a second has that is not on it already.

    A place on both keeps the first list's ID, credit and details. For a kind
    in NEARLY_SAME it takes the fuller of the two names (B-72).
    """
    out = list(first)
    cells: dict[tuple[int, int], list[int]] = {}

    def cell(p: Place) -> tuple[int, int]:
        return math.floor(p.lat / CELL), math.floor(p.lon / CELL)

    for i, p in enumerate(first):
        cells.setdefault(cell(p), []).append(i)
    for p in second:
        y, x = cell(p)
        near = (i for a in (-1, 0, 1) for b in (-1, 0, 1)
                for i in cells.get((y + a, x + b), ()))  # fmt: skip
        i = next((i for i in near if _same(p, out[i], kind)), None)
        if i is None:
            cells.setdefault((y, x), []).append(len(out))
            out.append(p)
            continue
        if NOT_FOR_DRINKING in p.details and NOT_FOR_DRINKING not in out[i].details:
            details = (*out[i].details, NOT_FOR_DRINKING)
            out[i] = dataclasses.replace(out[i], details=details)
        if kind in NEARLY_SAME and _fuller(p.name, out[i].name):
            out[i] = dataclasses.replace(out[i], name=p.name)
    return out


def gather(
    wanted: Iterable[str],
    box: Box,
    fetch: Fetch = fetch_http,
    progress: Callable[[str], None] = lambda _title: None,
    today: Callable[[], date] = date.today,
) -> tuple[dict[str, list[Place]], dict[str, str]]:
    """Return each kind's places in the box, and why for each that failed.

    Every list a kind has is asked, and a place on several shows once, as the
    first of them has it, but for a hospital's name: the fullest (B-72). A kind
    in both answers is second best: a list of its failed, so it may be
    incomplete.
    """
    asked, done = set(wanted), 0
    layers = [layer for layer in LAYERS if layer.ident in asked]
    wide = rough(box)
    found: Found = {layer.ident: [] for layer in layers}
    failed: dict[str, str] = {}

    osm = {x.ident: x.osm for x in layers if x.osm}
    chains = [x for x in layers if x.chains]
    listed = [x for x in layers if x.overture]
    federal = [x for x in layers if x.services or x.national]
    steps = len(federal) + sum(map(bool, (osm, chains, listed)))

    def tell(title: str) -> None:
        nonlocal done
        done += 1
        progress(f"{title} (step {done} of {steps})")

    def lost(ident: str, e: Exception, whose: str = "") -> None:
        why = whose + (_text(e) or type(e).__name__)
        failed[ident] = f"{failed[ident]}; then {why}" if ident in failed else why

    def add(ident: str, source: Callable[[], list[Place]]) -> bool:
        try:
            places = source()
        except BAD_ANSWER as e:
            lost(ident, e)
            return False
        found[ident] = _joined(found[ident], places, ident) if found[ident] else places
        return True

    def fall_back(layer: Layer) -> None:
        if (backup := layer.backup) is not None:
            add(layer.ident, lambda: from_service(backup, wide, fetch))

    for layer in federal:
        tell(layer.title)
        if not all([add(layer.ident, one) for one in _usual(layer, box, fetch, today)]):
            fall_back(layer)
    # Each of these is asked once for every kind.
    shared: list[tuple[str, Iterable[str], Callable[[], Found]]] = [
        ("OpenStreetMap", osm, lambda: from_osm(osm, wide, fetch)),
        (
            "All the Places",
            [x.ident for x in chains],
            lambda: from_chains(chains, box, fetch),
        ),
        (
            "Overture Maps",
            [x.ident for x in listed],
            lambda: from_overture(listed, box, fetch),
        ),
    ]
    for title, idents, source in shared:
        if not idents:
            continue
        tell(title)
        try:
            answer = source()
        except BAD_ANSWER as e:
            for ident in idents:
                lost(ident, e, f"{title}: ")
            continue
        for ident, places in answer.items():
            found[ident] = _joined(found[ident], places, ident)
    for layer in layers:
        # A kind with no federal list has not tried its backup.
        if layer.ident in failed and not found[layer.ident] and not layer.services:
            fall_back(layer)
    for ident, places in found.items():
        once = {
            p.ident: _set_aside(BY_ID[ident], p)
            for p in places
            if inside(box, p.lat, p.lon) and not _unfit(BY_ID[ident], p)
        }
        found[ident] = sorted(once.values(), key=lambda p: (p.name, p.ident))
    # Second best and empty is no proof there is nothing: the kind failed.
    found = {k: v for k, v in found.items() if v or k not in failed}
    return found, failed


def _unfit(layer: Layer, p: Place) -> bool:
    """Say whether an unofficial entry's name shows it is not of this kind."""
    if p.ident.split(":")[0] not in UNOFFICIAL:
        return False
    name = p.name.casefold()
    if _PERSON.search(name) and not _PLACE_WORD.search(name):
        return True
    return bool(layer.never and re.search(layer.never, name))


def _set_aside(layer: Layer, p: Place) -> Place:
    """Mark a unit or office of the kind that is not a place to go for help."""
    name = p.name.casefold()
    # "Highway patrol unit 1" is the name of a station house.
    if not layer.aside or re.search(r"station|highway patrol", name):
        return p
    if not re.search(layer.aside, name):
        return p
    return dataclasses.replace(p, name=f"{p.name} (may not be a station)")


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


def note(layer: Layer, second_best: bool) -> str:
    """Return what to say of a kind, and that a usual list of its failed."""
    if not second_best:
        return layer.note
    return (
        f"A usual list did not answer, so this may be incomplete. {layer.note}".strip()
    )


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
