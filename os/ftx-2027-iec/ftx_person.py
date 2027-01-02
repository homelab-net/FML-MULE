"""One person's TAK connection file, and the link that hands it over (B-36).

iTAK does not join with a name and password here (BB-54), so each person gets a
file with the server's address, its certificate authority and their own identity.
OpenTAKServer makes the file but then lists it for everyone who is signed in, and
it holds the person's private key (BB-55). So only the setup page makes one, takes
it and deletes the listing at once; nginx refuses the same request from anyone else.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import ftx_look
import ftx_pictures
import ftx_trust

#: The app and the end of OpenTAKServer's file name for it (1.8.4, generate_zip).
APPS = {"iphone": "_CONFIG_iTAK.zip", "android": "_CONFIG.zip"}
LINK_S = 60 * 60
#: Left after the first download, for a phone that has to fetch it again.
AFTER_DOWNLOAD_S = 10 * 60
#: Making a key takes a Pi a few seconds.
MAKE_TIMEOUT_S = 60
#: Each map's ATAK source, as ftx_render.map_source_xml writes it on the node.
#: They go into the Android file, so ATAK has the maps once it imports it (B-7).
MAP_SOURCES = Path("/var/lib/fml-ftx/www/sources")
#: A map id as a source's file name may carry it into the package.
SOURCE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
#: A data package's list of what it holds (OpenTAKServer 1.8.4, generate_zip).
MANIFEST = "MANIFEST/manifest.xml"
#: The group of ATAK's own settings in that file.
ATAK_SETTINGS = "com.atakmap.app_preferences"
#: Rows asked for per listing page. OpenTAKServer 1.8.4 lists packages with no
#: order (blueprints/ots_api/api.py paginate: "pagination = db.paginate(query,
#: page=page, per_page=per_page)", sorted only when asked), so a new file can
#: be on any page: every page is read, however many there are.
LIST_PER_PAGE = 100
#: A bound on the pages read for one file name, against a server that never
#: says it has reached the last one.
LIST_MAX_PAGES = 1000


class Session(Protocol):
    """ftx_setup.OtsApi, signed in as the administrator."""

    base: str
    opener: urllib.request.OpenerDirector


class PersonError(RuntimeError):
    """The file could not be made or taken back from the listing."""


def call(
    api: Session, path: str, host: str, method: str = "GET", body: dict | None = None
) -> bytes:
    """One request in the administrator's session, under the service's name.

    OpenTAKServer writes the name it was asked by into the file as the server's
    address; asked on loopback without it, the phone would get 127.0.0.1.
    """
    request = urllib.request.Request(  # noqa: S310 (loopback http)
        api.base + path,
        None if body is None else json.dumps(body).encode(),
        {"Content-Type": "application/json", "Host": host},
        method=method,
    )
    try:
        with api.opener.open(request, timeout=MAKE_TIMEOUT_S) as r:
            data: bytes = r.read()
    except urllib.error.HTTPError as e:
        raise PersonError(f"the TAK server answered HTTP {e.code}") from e
    return data


def connection_files(api: Session, name: str, host: str) -> dict[str, bytes]:
    """Make this person's files, and leave none behind."""
    wanted = {f"{name}{end}": app for app, end in APPS.items()}

    def listed() -> list[dict[str, Any]]:
        return [p for f in wanted for p in listing(api, host, f)]

    files: dict[str, bytes] = {}
    try:
        call(api, "/api/certificate", host, "POST", {"username": name})
        for item in listed():
            path = "/api/data_packages/download?hash=" + item["hash"]
            files[wanted[item["filename"]]] = call(api, path, host)
    finally:
        for item in listed():
            call(api, "/api/data_packages?hash=" + item["hash"], host, "DELETE")
    if set(files) != set(APPS):
        raise PersonError("the TAK server did not make the file")
    try:
        files["android"] = for_atak(files["android"], name, map_sources())
    except PersonError as e:
        # The file still connects the person; the rest can be set by hand.
        print(
            f"ftx-person: the Android file has no callsign or maps: {e}",
            file=sys.stderr,
        )
    return files


def listing(api: Session, host: str, filename: str) -> list[dict[str, Any]]:
    """Return every listed package with this file name, from every page.

    OpenTAKServer 1.8.4 filters by file name on the server
    (data_package_api.py: "query = search(query, DataPackage, "filename")",
    an exact match), and answers "total_pages"; every page is read in case a
    server ignores the filter, and the name is matched here as well. Read
    with one per_page=1000 page, a file made after the thousandth package was
    never found, so it was never deleted and stayed listed for every
    signed-in user with the person's private key in it (hunt finding 2).
    """
    found: list[dict[str, Any]] = []
    for page in range(1, LIST_MAX_PAGES + 1):
        query = urllib.parse.urlencode(
            {"filename": filename, "page": page, "per_page": LIST_PER_PAGE}
        )
        body = json.loads(call(api, "/api/data_packages?" + query, host))
        rows = body.get("results") or []
        found += [p for p in rows if p.get("filename") == filename]
        total = body.get("total_pages")
        if not rows or (type(total) is int and page >= total):
            return found
        if type(total) is not int and len(rows) < LIST_PER_PAGE:
            return found
    raise PersonError(f"the TAK server listed more than {LIST_MAX_PAGES} pages")


def map_sources(folder: Path | None = None) -> dict[str, bytes]:
    """Return each map's ATAK source by map id, or none if there are no maps."""
    found: dict[str, bytes] = {}
    for path in sorted((folder or MAP_SOURCES).glob("*.xml")):
        if not SOURCE_NAME.fullmatch(path.stem):
            continue
        try:
            found[path.stem] = path.read_bytes()
        except OSError:
            continue  # being replaced by a map change: the rest still go
    return found


def _zip(entries: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return out.getvalue()


def with_callsign(settings: bytes, callsign: str) -> bytes:
    """Return ATAK's settings with this callsign.

    Without it ATAK keeps the name it picked at its first start, and the map shows
    a stranger (BB-98).
    """
    root = ET.fromstring(settings)  # noqa: S314 (our own server)
    group = root.find(f"preference[@name='{ATAK_SETTINGS}']")
    if group is None:
        group = ET.SubElement(root, "preference", version="1", name=ATAK_SETTINGS)
    entry = ET.SubElement(
        group, "entry", {"key": "locationCallsign", "class": "class java.lang.String"}
    )
    entry.text = callsign
    made: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return made


def for_atak(package: bytes, callsign: str, sources: dict[str, bytes]) -> bytes:
    """Return ATAK's connection file with the callsign and the map sources.

    OpenTAKServer's ATAK file is an outer package holding one inner package: the
    settings, the server's authority and the person's certificate, each listed in
    the inner MANIFEST/manifest.xml. The sources go beside them and into that
    list, so one import connects the person, names them and adds the maps. Every
    other entry is copied unchanged. Raises PersonError if the file is not laid out so.
    """
    try:
        outer = zipfile.ZipFile(io.BytesIO(package))
        packed = [n for n in outer.namelist() if n.endswith(".zip")]
        if len(packed) != 1:
            raise PersonError("the file does not hold one inner package")
        inner = zipfile.ZipFile(io.BytesIO(outer.read(packed[0])))
        names = inner.namelist()
        prefs = [n for n in names if n.endswith("/preference.pref")]
        if len(prefs) != 1 or MANIFEST not in names:
            raise PersonError("the inner package has no settings or no list")
        listed = ET.fromstring(inner.read(MANIFEST))  # noqa: S314 (our own server)
        contents = listed.find("Contents")
        if contents is None:
            raise PersonError("the inner package's list has no contents")
        folder = prefs[0].rpartition("/")[0]
        added = {f"{folder}/{i}.xml": data for i, data in sorted(sources.items())}
        for entry in added:
            ET.SubElement(contents, "Content", ignore="false", zipEntry=entry)
        kept = {n: inner.read(n) for n in names if n != MANIFEST}
        kept[prefs[0]] = with_callsign(kept[prefs[0]], callsign)
        manifest = ET.tostring(listed, encoding="utf-8")
        repacked = _zip({**kept, **added, MANIFEST: manifest})
        return _zip(
            {n: repacked if n == packed[0] else outer.read(n) for n in outer.namelist()}
        )
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as e:
        raise PersonError(f"the file could not be read: {e}") from e


class Links:
    """Links that each hand over one person's files for a short time."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Hold nothing yet. A restart of the setup page ends every link."""
        self.clock = clock
        self._held: dict[str, tuple[str, dict[str, bytes], float, str]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def add(self, name: str, files: dict[str, bytes], note: str = "") -> str:
        """Return a new link's token; the person's earlier link stops working."""
        token, now = secrets.token_urlsafe(24), self.clock()
        with self._lock:
            kept = {k: v for k, v in self._held.items() if v[0] != name and v[2] > now}
            self._held = {**kept, self._key(token): (name, files, now + LINK_S, note)}
        return token

    def name(self, token: str) -> str | None:
        """Whose link this is, or None once it has ended."""
        with self._lock:
            held = self._held.get(self._key(token))
        return held[0] if held and held[2] > self.clock() else None

    def note(self, token: str) -> str:
        """Return what was stored with a live link, such as a password.

        On every call while the link lasts, not once: a phone that left the
        page for the TAK app may reload it, and the same link hands over the
        person's identity file anyway, which is worth more than the password.
        """
        with self._lock:
            held = self._held.get(self._key(token))
        return held[3] if held and held[2] > self.clock() else ""

    def take(self, token: str, app: str) -> bytes | None:
        """Return the file for this app, and shorten what is left of the link."""
        now = self.clock()
        with self._lock:
            held = self._held.get(self._key(token))
            if held is None or held[2] <= now or app not in held[1]:
                return None
            ends = min(held[2], now + AFTER_DOWNLOAD_S)
            self._held = {
                **self._held,
                self._key(token): (held[0], held[1], ends, held[3]),
            }
        return held[1][app]


IPHONE = """<h2>iPhone</h2><ol>
<li>{got}</li>
<li>Open iTAK. Go to Settings, Network, Servers, the plus sign, then <b>Upload
Server Package</b>, and pick the file from Downloads.</li>
<li>Allow <b>Local Network</b> and <b>Location</b> if asked. Then come back here.</li>
</ol>"""
#: On the phone's own page the file comes by itself (START); elsewhere it is a button.
FETCHED = """Your file downloads by itself. Nothing came?
<a href="{token}/iphone.zip">Download it again</a>."""
FETCH = """<a class=button href="{token}/iphone.zip">Download the iPhone file</a>"""
#: ATAK fetches both files itself (ftx_trust.py). The order matters: a new ATAK
#: refuses the second until it has the first.
ANDROID = (
    """<h2>Android</h2><ol class=taps>
<li><a class=button href="{trust}">Get ATAK ready</a>
<span>ATAK opens. New to it? Agree to its terms. When it asks to import, tap
<b>Yes</b>, then <b>Done</b> if it shows a setup page. Come back here.</span></li>
<li><a class=button href="{connect}">Connect ATAK</a>
<span>Tap <b>Yes</b> again. Allow <b>Location</b> if asked. ATAK now has your name, the
server and the maps.</span></li></ol>
<details><summary>If ATAK does not open or connect</summary><ol>
<li>Open ATAK once, accept its terms and let it reach its map. Then come back and
<a href="{token}/android.zip">download the Android file</a>.</li>
<li>In Chrome, tap the three dots, then <b>Downloads</b>.{menu}</li>
<li>Beside the file, tap the three dots, then <b>Share</b>. Do not tap
<b>Open</b>.{file}</li>
<li>Choose <b>ATAK</b>. It opens and takes the file.{share}</li>
</ol></details>""".replace("{menu}", ftx_pictures.MENU)
    .replace("{file}", ftx_pictures.FILE)
    .replace("{share}", ftx_pictures.SHARE)
)
#: Filled in by templates/phone-check.js, with what ftx_go.py knows.
#: WinTAK 5.8 takes the ATAK file whole, but keeps the callsign it had.
COMPUTER = """<h2>Computer with WinTAK</h2>
<p class=next>
<a class=button href="{token}/android.zip">Download the WinTAK file</a></p>
<ol><li>In WinTAK, open the menu at the top left. Choose <b>Import Manager</b>, then
<b>Import Files</b>, and pick <b>tak-android.zip</b> from Downloads.</li>
<li><b>TAK Network Status</b>, at the bottom right, turns green.</li>
<li>In the same menu, choose <b>Settings</b>, <b>My Preferences</b>,
<b>My Callsign</b>, and type <b>{name}</b>.</li>
<li>If the map says <b>NO GPS</b>, click it and set where you are.</li></ol>"""
WARNING = """<p class=note>This page and its file are your identity on TAK. Do not send
them to anyone. Delete the file, if you have one, once your app is connected.</p>"""
#: Starts the iPhone's download once; coming back to the page does not repeat it.
#: It waits for the sign-in below, which leaving the page could cut off.
START = """<script>
addEventListener('load',function(){{var k='ftx-iphone-{token}';
if(sessionStorage.getItem(k))return;sessionStorage.setItem(k,1);
Promise.race([window.signedIn,new Promise(function(r){{setTimeout(r,6000)}})])
.then(function(){{location.href='{token}/iphone.zip'}});}});
</script>"""
#: Signs this browser in to OpenTAKServer's map (1.8.4), as its own sign-in page
#: does: POST /api/login, then the two entries its pages look for. An
#: administrator's browser is left alone.
BROWSER = """<section class=card><h2>Browser map</h2>
<p id=map-state class=hint>Use this if you have no TAK app.</p>
<p id=map-open hidden><a class=button href="/map?participant=1">Open the
browser map</a></p><details id=map-manual><summary>Sign in on another
browser</summary><p>User name <code id=map-user>{name}</code>, password
<code id=map-password>{password}</code>. Your TAK app does not need them. Note them
now: this page shows them only until this link ends.</p></details></section><script>
window.signedIn=(async function(){{
var q=function(i){{return document.getElementById(i)}},n=q('map-user').textContent,
say=function(t){{q('map-state').textContent=t}},
fail=function(t){{say(t);q('map-manual').open=true}},
ask=function(p,b){{return fetch('/api/'+p,{{method:'POST',
headers:{{'Content-Type':'application/json'}},body:JSON.stringify(b)}})}},
who={{username:n,password:q('map-password').textContent,remember:true}};
try{{if(localStorage.getItem('administrator')==='true')
return say('This browser is signed in as the administrator.');
var r=await ask('login',who);
if(!r.ok){{var o=await ask('logout',{{}});
if(!o.ok&&localStorage.getItem('loggedIn')==='true'&&
localStorage.getItem('username')!==n)
return fail('Someone else is still signed in on this browser. '+
'Sign out on the map first.');
if(!o.ok)throw o.status;
localStorage.removeItem('loggedIn');localStorage.removeItem('username');
r=await ask('login',who)}}
if(!r.ok)throw r.status;
localStorage.setItem('loggedIn','true');localStorage.setItem('username',n);
say('This browser is signed in as '+n+'.');q('map-open').hidden=false;
}}catch(e){{fail('This browser could not sign in. Use the name and password below.')
}}}})();
</script>"""


#: One step of the path after joining (FINAL-SPRINT.md, part 2): done when the node
#: sees it (data-seen, from /phone.json) or the person says so. phone-check.js
#: shows the buttons; without JavaScript every step still reads in order.
STEP = """<section class="card step" id=step-{key} data-step={key}{seen}{none}>
<h2>{n}. {title}</h2>{inner}<div class=confirm hidden><p class=hint data-said
role=status></p><button type=button data-mark=done>{done}</button><button
type=button data-mark=skip>Skip this step</button></div></section>"""
#: Said once all four are done or skipped on purpose.
PATH_DONE = "<div id=path-done role=status></div>"
#: The fourth step: what the node sees, then the test message only the person can.
CHECK = """<p class=hint>The MULE checks what it can see: your connection, your
position, the map and the layers.</p><div id=phone-check data-path="{who}"><p>You are
connected when your own position shows on the map in your TAK app.</p></div>
<p>Then send a message to <b>All Chat Rooms</b> and ask someone to answer.</p>"""
#: The map step for each app. ATAK and WinTAK have the maps from the file already.
MAP_HOW = {
    "iphone": "Open iTAK. Go to Settings, Map Source, the plus sign, then <b>Add "
    "Map Source</b>, and pick the file from Downloads.",
    "android": "The file you joined with already holds the maps. In ATAK, tap the "
    "map icon at the top, then <b>Mobile</b>, and tap the map's name.",
    "computer": "The file you imported holds the maps. In WinTAK, open the map "
    "list and check the map's name. Not yet tried on WinTAK.",
}
#: The places page and the one package for ATAK (ftx_places.py), by plain HTTP on
#: the node the phone is on (nginx-portal.conf, /points/).
PLACES = "http://go.{domain}/points/current/"


def device(agent: str) -> str:
    """Return which steps this browser is shown first: iphone, android or computer."""
    if "iPhone" in agent or "iPad" in agent:
        return "iphone"
    if "Android" in agent:
        return "android"
    return "computer" if "Windows" in agent else ""


def map_titles(sources: dict[str, bytes]) -> list[tuple[str, str]]:
    """Return (map id, title) for each source, in the order given."""
    found = []
    for ident, data in sources.items():
        try:
            title = ET.fromstring(data).findtext("name") or ident  # noqa: S314 (ours)
        except ET.ParseError:
            title = ident
        found.append((ident, title))
    return found


def map_step(kind: str, maps: list[tuple[str, str]]) -> str:
    """Return step 2, the node's map in the app."""
    if not maps:
        return STEP.format(
            n=2, key="map", seen="", none=" data-none", title="The node's map",
            inner="<p>This MULE has no map yet. Nothing to do here.</p>", done="",
        )  # fmt: skip
    # Satellite is the main map, so it comes first (ftx_render.map_steps).
    maps = sorted(maps, key=lambda m: "imagery" not in m[0])
    names = ", ".join(f"<b>{html.escape(t)}</b>" for _, t in maps)
    get = "".join(
        f'<p class=next><a class=button href="/sources/{html.escape(i)}.xml">'
        f"Get {html.escape(t)}</a></p>"
        for i, t in maps
    )
    again = " Do this once for each map." if len(maps) > 1 else ""

    def how(app: str) -> str:
        first = get if app == "iphone" else ""
        return f"{first}<p>{MAP_HOW[app]}{again if app == 'iphone' else ''}</p>"

    if kind:
        inner = how(kind)
    else:
        inner = (
            f"<h3>iPhone</h3>{how('iphone')}<h3>Android</h3>{how('android')}"
            f"<h3>WinTAK</h3>{how('computer')}"
        )
    inner = (
        f"<p>The exercise area without internet: {names}.</p>{inner}"
        "<p class=hint>Select it in the app's list of maps and look at the map once "
        "here, so it is kept for later.</p>"
    )
    return STEP.format(
        n=2, key="map", seen=" data-seen=map", none="", title="The node's map",
        inner=inner, done="The map shows",
    )  # fmt: skip


def own_package(kind: str, own: dict[str, Any]) -> str:
    """Return the administrator's own TAK package, as step 3 offers it.

    own is ftx_own_package.offer(): its name, its address on this site, its size.
    """
    name = html.escape(own["name"])
    at = html.escape(own["href"])
    size = f"{own['size_mb']:g} MB"
    how = {
        "iphone": "<li>It saves to Files, Downloads.</li><li>In iTAK open "
        "<b>Layers</b>, the plus sign, <b>Add Mission Package</b>, <b>Local "
        "Device</b>, and pick the file.</li>",
        "android": "<li>In Chrome, tap the three dots, <b>Downloads</b>, then beside "
        "the file the three dots, <b>Share</b> and <b>ATAK</b>.</li>",
        "computer": "<li>In WinTAK, <b>Import Manager</b>, <b>Import Files</b>, and "
        "pick the file.</li>",
    }
    steps = how.get(kind) or (
        f"<li>iPhone:</li>{how['iphone']}<li>Android:</li>{how['android']}"
        f"<li>WinTAK:</li>{how['computer']}"
    )
    return (
        f"<h3>From the administrator</h3><p><b>{name}</b>, {size}.</p>"
        f'<p class=next><a class=button href="{at}" download>Download the '
        f"administrator's package</a></p><ol>{steps}</ol><p class=hint>Not yet "
        "tried in ATAK, iTAK or WinTAK. TAK Aware and TAKX: a download only. The "
        "browser map cannot import it.</p>"
    )


def layer_step(
    kind: str, layers: bool, domain: str, own: dict[str, Any] | None = None
) -> str:
    """Return step 3: the places as layers in the app, and the administrator's own.

    own is the administrator's own TAK package (ftx_own_package.offer()), or None.
    """
    mine = own_package(kind, own) if own else ""
    if not layers and not mine:
        return STEP.format(
            n=3, key="layers", seen="", none=" data-none", title="Layers",
            inner="<p>This MULE has no layers yet. Nothing to do here.</p>", done="",
        )  # fmt: skip
    if not layers:
        return STEP.format(
            n=3, key="layers", seen=" data-seen=layers", none="", title="Layers",
            inner=mine, done="The layers show",
        )  # fmt: skip
    at = html.escape(PLACES.format(domain=domain))
    how = {
        "iphone": f'<p class=next><a class=button href="{at}">Open the places'
        "</a></p><ol><li>Tap each kind you need. It saves to Files, Downloads.</li>"
        "<li>In iTAK open <b>Layers</b>, the plus sign, <b>Add Mission Package</b>, "
        "<b>Local Device</b>, and pick the file.</li></ol>",
        "android": f'<p class=next><a class=button href="{at}places.zip">Download '
        "all places</a></p><p>One package for all. In Chrome, tap the three dots, "
        "<b>Downloads</b>, then beside <b>places.zip</b> the three dots, "
        "<b>Share</b> and <b>ATAK</b>.</p>",
        "computer": f'<p class=next><a class=button href="{at}places.zip">Download '
        "all places</a></p><p>The same package as ATAK. In WinTAK, <b>Import "
        "Manager</b>, <b>Import Files</b>, and pick <b>places.zip</b>. Not yet tried "
        "on WinTAK.</p>",
    }
    if kind:
        inner = how[kind]
    else:
        inner = (
            f"<h3>iPhone</h3>{how['iphone']}<h3>Android</h3>{how['android']}"
            f"<h3>WinTAK</h3>{how['computer']}"
        )
    inner = (
        "<p>Hospitals, water, fuel and more, from public lists. Any may be closed or "
        f"wrong.</p>{inner}{mine}"
    )
    return STEP.format(
        n=3, key="layers", seen=" data-seen=layers", none="", title="Layers",
        inner=inner, done="The layers show",
    )  # fmt: skip


def has_layers() -> bool:
    """Whether this node holds places a phone can take."""
    import ftx_places  # only here: it brings the places' own modules

    listed = ftx_places.read_set()
    return bool(listed) and any("file" in e for e in listed["layers"])


def path(
    connect: str,
    who: str,
    kind: str,
    domain: str,
    maps: list[tuple[str, str]] | None,
    layers: bool | None,
    own: dict[str, Any] | None = None,
) -> str:
    """Return the four steps after joining: connect, the map, layers, check.

    own is the administrator's own TAK package (ftx_own_package.offer()), or None.
    """
    maps = map_titles(map_sources()) if maps is None else maps
    layers = has_layers() if layers is None else layers
    return (
        STEP.format(
            n=1, key="connect", seen=" data-seen=tak", none="",
            title="Connect your app", inner=connect, done="My app is connected",
        )
        + map_step(kind, maps)
        + layer_step(kind, layers, domain, own)
        + STEP.format(
            n=4, key="check", seen="", none="", title="Check",
            inner=CHECK.format(who=html.escape(who)), done="Someone answered",
        )
        + PATH_DONE
    )  # fmt: skip


#: Kept by a browser that joined, so it is not shown an empty form again (BB-132):
#: the account name and the person's link, which may have ended. It shows only who
#: this browser joined as, to that browser; it lets nobody in.
JOINED_COOKIE = "ftxjoined"
JOINED_S = 3 * 24 * 3600
#: An account name as the setup page takes it (ftx_setup.USERNAME_PATTERN), and a
#: token as Links.add makes it.
_JOINED = re.compile(r"([A-Za-z0-9_.]{1,64})/([A-Za-z0-9_-]{1,64})")


def joined_cookie(name: str, token: str) -> str:
    """Return the Set-Cookie value that remembers this browser joined.

    For https only, out of reach of scripts, sent on a link from go.<domain>
    (SameSite=Lax, not Strict: that page is http, another site to the browser).
    """
    return (
        f"{JOINED_COOKIE}={name}/{token}; Path=/; Max-Age={JOINED_S}; Secure; "
        "HttpOnly; SameSite=Lax"
    )


def joined_from(header: str) -> tuple[str, str] | None:
    """Return (name, token) from a Cookie header, or None if this browser has not."""
    for part in header.split(";"):
        key, _, value = part.strip().partition("=")
        if key == JOINED_COOKIE and (m := _JOINED.fullmatch(value)):
            return m[1], m[2]
    return None


#: The browser map's sign-in for someone who joined: participants never see
#: OpenTAKServer's own (nginx-ots.conf sends its sign-in page here). It signs in as
#: OpenTAKServer's page does, POST /api/login, and sets the two entries its pages read.
MAP_SIGN_IN = """<section class=card><h2>Browser map</h2>
<p id=map-state class=hint>Use this if you have no TAK app.</p>
<p id=map-open hidden><a class=button href="/map?participant=1">Open the browser
map</a></p><form id=map-sign-in><input type=hidden id=map-user value="{name}">
<label>Your map password<input id=map-password type=password required
autocomplete=current-password></label><button class=primary>Sign in to the map</button>
<p class=hint>It was on your connection page. Lost it? Ask the administrator.</p>
</form></section><script>
(function(){{var q=function(i){{return document.getElementById(i)}},
n=q('map-user').value,f=q('map-sign-in'),say=function(t){{q('map-state').textContent=t}},
ready=function(){{f.hidden=true;q('map-open').hidden=false;
say('This browser is signed in as '+n+'.')}};
if(localStorage.getItem('loggedIn')==='true'&&localStorage.getItem('username')===n)
ready();
f.addEventListener('submit',async function(e){{e.preventDefault();
try{{var r=await fetch('/api/login',{{method:'POST',
headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{username:n,
password:q('map-password').value,remember:true}})}});
if(!r.ok)return say(r.status===400||r.status===401?'That password did not work. '+
'Check it and try again, or ask the administrator.':'The map did not answer. Wait a '+
'minute and try again.');
localStorage.setItem('loggedIn','true');localStorage.setItem('username',n);ready();
}}catch(x){{say('This page cannot reach the MULE. Check that you are on the exercise '+
'Wi-Fi, then try again.')}}}});}})();
</script>"""


def joined(
    name: str,
    link: str | None,
    agent: str = "",
    domain: str = "ftx.lan",
    maps: list[tuple[str, str]] | None = None,
    layers: bool | None = None,
    own: dict[str, Any] | None = None,
) -> str:
    """Return the page for a browser that joined already: who, and its checks.

    link is the path of the person's own steps while it lasts, else None. own is
    the administrator's own TAK package (ftx_own_package.offer()), or None.
    """
    who = html.escape(name)
    if link:
        connect = (
            f'<p class=next><a class=button href="{html.escape(link)}">Your '
            "connection steps</a></p><p class=hint>They hold your file until the link "
            "ends, an hour after you joined.</p>"
        )
    else:
        connect = (
            "<p>Your link has ended. If your TAK app is not connected, ask the "
            "administrator for a new phone file.</p>"
        )
    return (
        f"<p class=arrived>You joined as {who}.</p>"
        + ftx_look.trail("done", "now", "")
        + path(connect, name, device(agent), domain, maps, layers, own)
        + '<script src="/phone-check.js"></script>'
        + MAP_SIGN_IN.format(name=who)
        + '<a class=go href="/join/?again=1">Join as someone else</a>'
    )


def steps(
    token: str,
    name: str,
    agent: str = "",
    password: str = "",
    domain: str = "ftx.lan",
    maps: list[tuple[str, str]] | None = None,
    layers: bool | None = None,
    own: dict[str, Any] | None = None,
) -> str:
    """Return the path after the join form, this device's way first.

    maps and layers are what the node holds; None reads them from the node. own is
    the administrator's own TAK package (ftx_own_package.offer()), or None.
    """
    safe = html.escape(token)
    host = f"ots.{domain}"
    links = {
        "token": safe,
        # Public, so plain HTTP will do; the person's own file never goes that way.
        "trust": html.escape(ftx_trust.link(f"http://{host}/{ftx_trust.NAME}")),
        "connect": html.escape(
            ftx_trust.link(f"https://{host}/setup/file/{token}/android.zip")
        ),
    }
    android = ANDROID.format(**links)

    def iphone(got: str) -> str:
        return IPHONE.format(got=got.format(token=safe))

    computer = COMPUTER.format(token=safe, name=html.escape(name))

    def other(*kinds: str) -> str:
        return f"<details><summary>Another device</summary>{''.join(kinds)}</details>"

    kind = device(agent)
    if kind == "iphone":
        body = iphone(FETCHED) + START.format(token=safe) + other(android, computer)
    elif kind == "android":
        body = android + other(iphone(FETCH), computer)
    elif kind == "computer":
        body = computer + other(iphone(FETCH), android)
    else:
        body = iphone(FETCH) + android + other(computer)
    body = ftx_look.trail("done", "now", "") + path(
        body, name, kind, domain, maps, layers, own
    )
    body += '<script src="/phone-check.js"></script>'
    if password:
        body += BROWSER.format(name=html.escape(name), password=html.escape(password))
    # Whoever got a file from the administrator never saw the join form.
    return body + f"<p class=note>{ftx_look.NOTICE}</p>" + WARNING
