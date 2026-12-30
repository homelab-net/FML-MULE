"""The setup pages' map: drag, pinch, tap for the pin, or search (FTX experimental).

The Program Owner, 2026-12-29: "It should function like any other map search. Think
like Google Maps with a pan and click for the pin or an address search that accepts
zip code, addresses, locations etc."

A phone on the MULE's Wi-Fi has no internet of its own, so the MULE fetches the map
(ftx_setup.basemap_tile) and asks the search services. No library: nothing to vendor.
Only the setup pages use this, after the administrator has signed in.

Two services, neither with a key. A street address goes to the US Census Bureau's
geocoder first, which knows house numbers OpenStreetMap does not; everything else, and
an address it does not know, goes to OpenStreetMap's Nominatim. Nominatim's usage
policy (operations.osmfoundation.org/policies/nominatim) allows at most one request a
second and wants the application named and OpenStreetMap credited, so a search is
sent when the button is pressed, never while someone types.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

USER_AGENT = "FML-MULE-ftx/1.0"
OSM = "https://nominatim.openstreetmap.org/search"
CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
#: The maps a MULE downloads are of the United States (USGS), so the search is too.
COUNTRIES = "us,pr,gu,vi,as,mp"
MOST_FOUND = 6
MOST_LETTERS = 200
#: Seconds one service may take, and between two requests to Nominatim.
TIMEOUT_S, OSM_GAP_S = 10.0, 1.1
#: Searches and tiles remembered while the setup service runs.
KEEP_FOUND, KEEP_TILES = 100, 600
MAX_ANSWER = 1_000_000
ZIP = re.compile(r"\d{5}(-\d{4})?")
#: "1600 Pennsylvania Ave": a number, then a word.
STREET = re.compile(r"\d+[A-Za-z]?\s+\S*[A-Za-z].*")

NOTHING = "Nothing found. Add the city and state, or drag the map and tap the place."
OFFLINE = (
    "This MULE has no internet, so it cannot search. Connect it on the setup page, "
    "or type latitude and longitude."
)
SILENT = "The search did not answer. Try again, or drag the map and tap the place."

Place = dict[str, Any]


def fetch(url: str) -> Any:  # noqa: ANN401
    """Return a service's JSON answer."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310
        return json.loads(answer.read(MAX_ANSWER))


class Kept:
    """The newest few answers, for any thread."""

    def __init__(self, most: int) -> None:
        """Keep at most this many."""
        self.most = most
        self.lock = threading.Lock()
        self.held: OrderedDict[Any, Any] = OrderedDict()

    def get(self, key: Any) -> Any:  # noqa: ANN401
        """Return what is kept under this key, or nothing."""
        with self.lock:
            if key not in self.held:
                return None
            self.held.move_to_end(key)
            return self.held[key]

    def put(self, key: Any, value: Any) -> None:  # noqa: ANN401
        """Keep this, and let the oldest go."""
        with self.lock:
            self.held[key] = value
            self.held.move_to_end(key)
            while len(self.held) > self.most:
                self.held.popitem(last=False)


def _place(name: object, lat: object, lon: object, box: object = None) -> Place | None:
    """Check one answer from outside; nothing if it is not a place."""
    try:
        at = [round(float(str(lat)), 5), round(float(str(lon)), 5)]
        edges = [float(str(v)) for v in box] if isinstance(box, list) else []
    except ValueError:
        return None
    if not (abs(at[0]) <= 85 and abs(at[1]) <= 180):  # NaN fails too
        return None
    place: Place = {"name": str(name)[:MOST_LETTERS], "at": at}
    if len(edges) == 4 and all(abs(e) <= 180 for e in edges):
        place["box"] = edges  # south, north, west, east
    return place


def from_census(answer: Any) -> list[Place]:  # noqa: ANN401
    """Return the places in the Census geocoder's answer."""
    found = []
    for m in answer["result"]["addressMatches"][:MOST_FOUND]:
        at = m["coordinates"]
        found.append(_place(m["matchedAddress"], at["y"], at["x"]))
    return [p for p in found if p]


def from_osm(answer: Any) -> list[Place]:  # noqa: ANN401
    """Return the places in Nominatim's answer (format jsonv2), each name once."""
    found: dict[str, Place] = {}
    for m in answer[:MOST_FOUND]:
        name = str(m["display_name"]).removesuffix(", United States")
        place = _place(name, m["lat"], m["lon"], m.get("boundingbox"))
        if place:
            found.setdefault(place["name"], place)
    return list(found.values())


class Finder:
    """Turn what an administrator types into places on the map."""

    def __init__(
        self,
        position: Callable[[str], tuple[float, float]],
        online: Callable[[], bool],
        ask: Callable[[str], Any] = fetch,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """``position`` reads latitude and longitude or MGRS, or raises ValueError."""
        self.position, self.online, self.ask, self.sleep = position, online, ask, sleep
        self.kept = Kept(KEEP_FOUND)
        self.turn = threading.Lock()
        self.last = float("-inf")

    def _osm(self, words: str) -> list[Place]:
        what = "postalcode" if ZIP.fullmatch(words) else "q"
        query = urllib.parse.urlencode(
            {
                "format": "jsonv2",
                "limit": MOST_FOUND,
                "countrycodes": COUNTRIES,
                what: words[:5] if what == "postalcode" else words,
            }
        )
        with self.turn:
            self.sleep(max(0.0, self.last + OSM_GAP_S - time.monotonic()))
            try:
                return from_osm(self.ask(f"{OSM}?{query}"))
            finally:
                self.last = time.monotonic()

    def _census(self, words: str) -> list[Place]:
        query = urllib.parse.urlencode(
            {"benchmark": "Public_AR_Current", "format": "json", "address": words}
        )
        return from_census(self.ask(f"{CENSUS}?{query}"))

    def find(self, text: str) -> dict[str, Any]:
        """Return the places found, or a note that says why there are none."""
        words = " ".join(text.split())[:MOST_LETTERS]
        if not words:
            return {"places": [], "note": "Type an address, a ZIP code or a place."}
        try:
            at = _place(words, *self.position(words))
        except ValueError:
            at = None
        if at:
            return {"places": [at], "note": ""}
        key = words.casefold()
        if kept := self.kept.get(key):
            return {"places": kept, "note": ""}
        if not self.online():
            return {"places": [], "note": OFFLINE}
        services = [self._census] if STREET.fullmatch(words) else []
        silent = False
        for service in [*services, self._osm]:
            try:
                places = service(words)
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                print(f"map search: {service.__name__}: {type(e).__name__}")
                silent = True
                continue
            if places:
                self.kept.put(key, places)
                return {"places": places, "note": ""}
        return {"places": [], "note": SILENT if silent else NOTHING}


#: The deepest zoom fetched, the deepest shown (its tiles are enlarged), and the one
#: a found or known place opens at.
TILE_ZOOM, MOST_ZOOM, NEAR_ZOOM = 16, 18, 12
#: The whole of the lower 48 states.
START = (39.5, -98.5, 3.0)

STYLE = (
    "#map{position:relative;width:100%;height:min(68vh,440px);overflow:hidden;"
    "border-radius:14px;border:1.5px solid var(--sub);background:#dcdcdc;"
    "touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none}"
    "#map img{position:absolute;max-width:none;pointer-events:none}"
    "#pin{position:absolute;width:32px;height:42px;margin:-41px 0 0 -16px;"
    "pointer-events:none}#zoom{position:absolute;right:10px;bottom:26px;z-index:2}"
    "#zoom button{display:block;width:46px;height:46px;min-height:46px;padding:0;"
    "margin:8px 0 0;font-size:1.5rem;line-height:1}"
    "#credit{position:absolute;right:0;bottom:0;padding:1px 6px;font-size:.75rem;"
    "background:#fff;color:#222}"
    "#find{display:flex;gap:8px;align-items:flex-end;margin:0 0 .6rem}"
    "#find label{flex:1;min-width:0;margin:0}#find button{min-height:48px}"
    "#found{margin:0 0 .6rem}#found button{display:block;width:100%;margin:6px 0 0;"
    "text-align:left;overflow-wrap:anywhere}"
)

PAGE = """<style>%(style)s</style>
<form id=find role=search><label>Find a place
<input name=q type=search enterkeyhint=search autocomplete=off maxlength=%(letters)d
placeholder="Address, ZIP or place"></label><button>Search</button></form>
<div id=found role=status></div>
<div id=map tabindex=0 role=group aria-label="Map. Arrow keys move it, plus and minus
 zoom, Enter puts the pin in the middle.">
<div id=zoom><button type=button aria-label="Zoom in">+</button><button type=button
 aria-label="Zoom out">&minus;</button></div><span
 id=credit>Map: USGS. Places: &copy; OpenStreetMap</span></div>
<p class=hint>Drag to move, pinch to zoom, tap to put the pin. Searches go to the US
Census Bureau and OpenStreetMap, which see what you type.</p>
<script>(function(){
var m=document.getElementById('map'),form=document.getElementById('find'),
found=document.getElementById('found'),zoom=%(zoom)s,pin=null,T=256,tiles={},
P=Math.PI,mid=world(%(lat)s,%(lon)s),down={},moved=false,pinch=null,late=0;
function world(a,o){return[(o+180)/360,(1-Math.asinh(Math.tan(a*P/180))/P)/2]}
function place(w){return[Math.atan(Math.sinh(P*(1-2*w[1])))*180/P,w[0]*360-180]}
function field(){return document.getElementsByName('position')[0]}
function size(){return T*Math.pow(2,zoom)}
function at(x,y){var s=size();return[mid[0]+(x-m.clientWidth/2)/s,
mid[1]+(y-m.clientHeight/2)/s]}
function spot(e){var r=m.getBoundingClientRect();
return[e.clientX-r.left-m.clientLeft,e.clientY-r.top-m.clientTop]}
function say(t){found.textContent=t}
function draw(){var W=m.clientWidth,H=m.clientHeight;if(!W)return;
var s=size();mid[0]=mid[0]-Math.floor(mid[0]);
mid[1]=Math.min(1-H/2/s,Math.max(H/2/s,mid[1]));if(s<H)mid[1]=.5;
var z=Math.min(%(deep)d,Math.max(0,Math.round(zoom))),n=Math.pow(2,z),a=at(0,0),
b=at(W,H),want={},wait=false,k,i,x,y;
for(x=Math.floor(a[0]*n);x<b[0]*n;x++)for(y=Math.max(0,Math.floor(a[1]*n));
y<Math.min(n,b[1]*n);y++){k=z+'/'+x+'/'+y;want[k]=1;if(!tiles[k]){
i=document.createElement('img');i.alt='';i.draggable=false;i.z=z;i.x0=x;i.y0=y;
i.onload=function(){this.ok=1;later()};
i.onerror=function(){this.bad=1;this.style.visibility='hidden';later()};
i.src='basemap/'+z+'/'+((x%%n+n)%%n)+'/'+y;tiles[k]=i;m.insertBefore(i,m.firstChild)}
if(!tiles[k].ok&&!tiles[k].bad)wait=true}
for(k in tiles){i=tiles[k];if(!want[k]&&(!wait||i.z!==z&&!i.ok)){i.src='';i.remove();
delete tiles[k];continue}
var c=Math.pow(2,i.z),q=s/c;i.style.left=((i.x0/c-a[0])*s)+'px';
i.style.top=((i.y0/c-a[1])*s)+'px';i.style.width=i.style.height=(q+.5)+'px';
i.style.zIndex=i.z===z?1:0}
if(pin){var d=pin.w[0]-mid[0];d-=Math.round(d);pin.style.left=(d*s+W/2)+'px';
pin.style.top=((pin.w[1]-mid[1])*s+H/2)+'px'}}
function later(){if(!late)late=requestAnimationFrame(function(){late=0;draw()})}
function drop(w){if(!pin){pin=document.createElement('div');pin.id='pin';
pin.style.zIndex=2;pin.innerHTML='<svg viewBox="0 0 32 42" width=32 height=42><path '+
'd="M16 41C16 41 30 25 30 15A14 14 0 1 0 2 15C2 25 16 41 16 41Z" fill="#c5221f" '+
'stroke="#fff" stroke-width=2 /><circle cx=16 cy=15 r=5 fill="#fff" /></svg>';
m.appendChild(pin)}pin.w=[w[0]-Math.floor(w[0]),w[1]];later()}
function choose(w){drop(w);var p=place(pin.w);
field().value=p[0].toFixed(5)+', '+p[1].toFixed(5)}
function by(d,x,y){var o=at(x,y),n=Math.min(%(most)d,Math.max(1,zoom+d));zoom=n;
var s=size();mid=[o[0]-(x-m.clientWidth/2)/s,o[1]-(y-m.clientHeight/2)/s];later()}
function step(d){var n=Math.round(zoom)+d;by(n-zoom,m.clientWidth/2,m.clientHeight/2)}
function two(){var k=Object.keys(down);if(k.length<2)return null;
var a=down[k[0]],b=down[k[1]];return{d:Math.hypot(a[0]-b[0],a[1]-b[1])||1,
x:(a[0]+b[0])/2,y:(a[1]+b[1])/2}}
m.onpointerdown=function(e){if(e.target.closest('#zoom')||e.button)return;
if(!Object.keys(down).length){moved=false;m.from=spot(e)}
down[e.pointerId]=spot(e);m.setPointerCapture(e.pointerId);
if(pinch=two())moved=true};
m.onpointermove=function(e){var o=down[e.pointerId];if(!o)return;var p=spot(e);
if(!moved&&Math.hypot(p[0]-m.from[0],p[1]-m.from[1])<8)return;
down[e.pointerId]=p;moved=true;var s=size(),t=two();
if(t&&pinch){mid[0]-=(t.x-pinch.x)/s;mid[1]-=(t.y-pinch.y)/s;
by(Math.log2(t.d/pinch.d),t.x,t.y);pinch=t}
else{mid[0]-=(p[0]-o[0])/s;mid[1]-=(p[1]-o[1])/s;later()}};
m.onpointerup=function(e){if(!down[e.pointerId])return;delete down[e.pointerId];
pinch=two();if(!moved)choose(at.apply(null,spot(e)))};
m.onpointercancel=function(e){delete down[e.pointerId];pinch=two()};
m.addEventListener('wheel',function(e){e.preventDefault();var p=spot(e);
by(Math.max(-1,Math.min(1,-e.deltaY/240)),p[0],p[1])},{passive:false});
m.onkeydown=function(e){if(e.target!==m)return;var s=size()/80,k=e.key;
if(k==='ArrowLeft')mid[0]-=1/s;else if(k==='ArrowRight')mid[0]+=1/s;
else if(k==='ArrowUp')mid[1]-=1/s;else if(k==='ArrowDown')mid[1]+=1/s;
else if(k==='+'||k==='=')step(1);else if(k==='-')step(-1);
else if(k==='Enter')choose(mid);else return;e.preventDefault();later()};
var zs=document.querySelectorAll('#zoom button');
zs[0].onclick=function(){step(1)};zs[1].onclick=function(){step(-1)};
function go(p){var w=world(p.at[0],p.at[1]),b=p.box;mid=w.slice();zoom=15;
if(b){var a=world(b[1],b[2]),c=world(b[0],b[3]);
zoom=Math.max(4,Math.min(16,Math.log2(Math.min(
m.clientWidth/T/Math.abs(c[0]-a[0]||1e-9),
m.clientHeight/T/Math.abs(c[1]-a[1]||1e-9)))))}choose(w)}
form.onsubmit=function(e){e.preventDefault();var b=form.querySelector('button');
b.disabled=true;say('Searching.');
fetch('find?q='+encodeURIComponent(form.q.value)).then(function(r){if(!r.ok)throw r;
return r.json()}).then(function(r){say(r.note);if(!r.places.length)return;
form.q.blur();go(r.places[0]);if(r.places.length<2)return say(r.places[0].name);
say('Showing the first. Not it? Pick another:');r.places.forEach(function(p){
var o=document.createElement('button');o.type='button';o.textContent=p.name;
o.onclick=function(){go(p);say(p.name)};found.appendChild(o)})})
.catch(function(){say(%(silent)s)}).then(function(){b.disabled=false})};
document.addEventListener('change',function(e){if(e.target!==field())return;
var v=e.target.value.match(
/^\\s*(-?\\d+(?:\\.\\d+)?)\\s*[, ]\\s*(-?\\d+(?:\\.\\d+)?)\\s*$/);
if(v&&Math.abs(v[1])<=85&&Math.abs(v[2])<=180){mid=world(+v[1],+v[2]);
zoom=Math.max(zoom,%(near)d);drop(mid.slice())}});
new ResizeObserver(later).observe(m);draw()})()</script>"""


def show(lat: float = START[0], lon: float = START[1], zoom: float = START[2]) -> str:
    """Return the map and its search, for a page with a ``position`` field after it."""
    return PAGE % {
        "style": STYLE,
        "letters": MOST_LETTERS,
        "lat": max(-85.0, min(85.0, float(lat))),
        "lon": float(lon),
        "zoom": float(zoom),
        "deep": TILE_ZOOM,
        "most": MOST_ZOOM,
        "near": NEAR_ZOOM,
        "silent": json.dumps(SILENT),
    }


def recent(
    check: Callable[[], bool],
    for_s: float = 20.0,
    clock: Callable[[], float] = time.monotonic,
) -> Callable[[], bool]:
    """Ask at most every few seconds: a map asks for dozens of tiles at once."""
    said: list[tuple[float, bool]] = []

    def ask() -> bool:
        if not said or clock() - said[0][0] > for_s:
            answer = check()
            said[:] = [(clock(), answer)]
        return said[0][1]

    return ask
