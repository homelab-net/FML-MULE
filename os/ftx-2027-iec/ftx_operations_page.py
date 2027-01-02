#!/usr/bin/env python3
"""The Operations page: who, where and what still works, at a glance (B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Program Owner, 2027-01-01.
Served by ftx_setup.py to a signed-in administrator only. It draws the summary that
ftx_operations.py writes; ftx_operations_words.py has every sentence and
ftx_operations_map.py the map.

The browser asks for the changing part every REFRESH_S. When that stops, the page
says so itself: everything turns gray but the emergencies, which stay red and then
say when they were last seen.
"""

from __future__ import annotations

import html
import json
import time
from pathlib import Path
from typing import Any

import ftx_operations_log as logbook
import ftx_operations_map as chart
import ftx_operations_words as words

REFRESH_S = 10
#: With nothing new for this long the browser calls the page old by itself.
LOST_S = 35
#: People shown before "Everyone".
FIRST = 8

CSS = """<style>
main:has(#ops){max-width:72rem}body:has(#ops) .top{max-width:72rem}
.opsgrid{display:grid;gap:14px;grid-template-columns:minmax(0,1fr);align-items:start}
.opsgrid>.card{margin:0}.opsgrid{margin-bottom:14px}#aim{border:0;margin:0}
.menu summary{white-space:nowrap}
@media (min-width:900px){.opsgrid{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);
grid-template-areas:'a b' 'c b' 'c d';grid-template-rows:auto auto 1fr}
.g-needs{grid-area:a}.g-map{grid-area:b}.g-people{grid-area:c}.g-links{grid-area:d}}
.fresh{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 16px;
color:var(--sub);font-size:.95rem;margin:0 0 14px}.fresh b{color:var(--ink)}
.sos{background:#b3261e;color:#fff;border-radius:18px;padding:16px 18px;
margin:0 0 14px}.sos h2{font-size:1.5rem;margin:0;color:#fff}.sos p{margin:.4rem 0 0}
.calm{margin:0 0 14px}.old{display:none;background:#14211b;color:#fff;
border:3px solid #ffb35c;border-radius:18px;padding:16px 18px;margin:0 0 14px;
font-weight:600}
.stale .old{display:block}.stale .big{display:none}
.stale .card:not(.g-map),.stale .live{filter:grayscale(1);
opacity:.6}
.todo{list-style:none;margin:0;padding:0}.todo li{margin:0;padding:.7rem 0;
border-top:1px solid var(--line)}.todo li:first-child{border:0;padding-top:.1rem}
.big{display:flex;gap:22px;margin:.2rem 0 .8rem;color:var(--sub);font-size:.95rem;
line-height:1.2}.big b{display:block;font-size:2rem;color:var(--ink);
font-variant-numeric:tabular-nums}.big .q b,.who .q b{color:var(--warn)}
.who .e b{color:var(--bad)}
.who{list-style:none;margin:0;padding:0}.who li{display:grid;margin:0;gap:0 12px;
grid-template-columns:minmax(0,1fr) auto;padding:.55rem 0;
border-top:1px solid var(--line)}.who li>*{overflow-wrap:anywhere}
.who b:nth-child(2),.who span:nth-child(4){text-align:right}
.who span{color:var(--sub);font-size:.95rem}
#map{position:relative;touch-action:none;border-radius:12px;overflow:hidden;
background:#e2eae5;color:#14211b;min-height:120px;cursor:grab}
#map svg{display:block;width:100%;height:auto;user-select:none;-webkit-user-select:none}
#map text{font:600 13px system-ui,sans-serif}
#map .names text{paint-order:stroke;stroke:#fff;stroke-width:4px;stroke-linejoin:round}
#map p{margin:0;padding:16px}.aim #map::after{content:'';position:absolute;
left:calc(50% - 15px);top:calc(50% - 15px);width:30px;height:30px;pointer-events:none;
background:linear-gradient(#b3261e,#b3261e) 50%/3px 100% no-repeat,
linear-gradient(#b3261e,#b3261e) 50%/100% 3px no-repeat}
.zoom{display:flex;gap:8px;margin:10px 0 0}.zoom button{width:auto;min-width:52px;
margin:0}.zoom button:last-child{flex:1}
.linked{list-style:none;margin:0;padding:0}.linked li{margin:0;padding:.55rem 0;
border-top:1px solid var(--line)}.linked li:first-child{border:0}
.linked .lost{color:var(--warn);font-weight:600}.linked .unknown{color:var(--sub)}
</style><noscript><meta http-equiv=refresh content=30></noscript>"""

JS = """<script>(function(){
var ops=document.getElementById('ops'),view=null,drag=null,last=Date.now(),busy=0,
aim=document.getElementById('aim');
function map(){return document.getElementById('map')}
function size(){var w=Math.round(map().clientWidth)||360;
return 'w='+w+'&h='+Math.round(w<480?w*1.15:Math.min(w*.85,600))}
function check(){var old=Date.now()-last>LOST*1000;
document.body.classList.toggle('stale',old||!!ops.querySelector('[data-stale]'));
if(old)ops.querySelectorAll('[data-old]').forEach(function(e){
e.textContent=e.getAttribute('data-old')})}
function load(){if(busy&&Date.now()-busy<9000)return;busy=Date.now();
var mine=busy,stop=new AbortController(),t=setTimeout(function(){stop.abort()},8000);
var q='operations?part&'+size()+
(view?'&z='+view.z+'&lat='+view.lat+'&lon='+view.lon:'');
fetch(q,{signal:stop.signal,cache:'no-store'}).then(function(r){
if(r.status==403){location.reload();throw r}if(!r.ok)throw r;return r.text()})
.then(function(t){if(mine!=busy||drag)return;
var open=[],n=document.createElement('div');
ops.querySelectorAll('details[open]').forEach(function(d){open.push(d.id)});
n.innerHTML=t;var was=map(),now=n.querySelector('#map');
if(was&&now&&was.innerHTML==now.innerHTML)now.replaceWith(was);
ops.replaceChildren.apply(ops,Array.from(n.childNodes));
open.forEach(function(i){var d=document.getElementById(i);if(d)d.open=true});
last=Date.now();check()}).catch(function(){}).then(function(){
clearTimeout(t);if(mine==busy)busy=0})}
function now(){var s=document.getElementById('opsmap');return s&&{z:+s.dataset.z,
lat:+s.dataset.lat,lon:+s.dataset.lon}}
function move(dx,dy){var v=now();if(!v)return;var n=256*Math.pow(2,v.z),
y=(1-Math.asinh(Math.tan(v.lat*Math.PI/180))/Math.PI)/2*n-dy;
v.lon=Math.max(-180,Math.min(180,v.lon-dx/n*360));
v.lat=Math.atan(Math.sinh(Math.PI*(1-2*y/n)))*180/Math.PI;view=v;busy=0;load()}
ops.addEventListener('click',function(e){var b=e.target.closest('[data-zoom]');
if(!b)return;var by=b.dataset.zoom;if(by=='fit')view=null;else{var v=view||now();
if(!v)return;v.z=Math.max(WIDEST,Math.min(CLOSEST,v.z+ +by));view=v}busy=0;load()});
ops.addEventListener('pointerdown',function(e){var s=e.target.closest('#map svg');
if(!s||!e.isPrimary)return;drag={x:e.clientX,y:e.clientY,s:s,
k:s.viewBox.baseVal.width/s.clientWidth}});
addEventListener('pointermove',function(e){if(!drag||!e.isPrimary)return;
drag.s.style.transform='translate('+(e.clientX-drag.x)+'px,'+(e.clientY-drag.y)+'px)'});
function drop(e){if(!drag||!e.isPrimary)return;
var d=drag,x=e.clientX-d.x,y=e.clientY-d.y;
drag=null;if(e.type=='pointerup'&&Math.hypot(x,y)>6)move(x*d.k,y*d.k);
else
d.s.style.transform=''}
addEventListener('pointerup',drop);addEventListener('pointercancel',drop);
if(aim)aim.addEventListener('toggle',function(){
document.body.classList.toggle('aim',aim.open);if(aim.open)view=view||now()});
document.querySelectorAll('form[data-place]').forEach(function(f){
f.addEventListener('submit',function(){var v=now();if(v&&!f.at.value)
f.at.value=v.lat.toFixed(6)+', '+v.lon.toFixed(6)})});
addEventListener('visibilitychange',function(){if(!document.hidden){check();load()}});
setInterval(load,EVERY*1000);setInterval(check,2000);check();load()})()</script>"""


def script() -> str:
    """Return the page's script with its numbers in place."""
    values = {
        "LOST*": f"{LOST_S}*",
        "EVERY*": f"{REFRESH_S}*",
        "WIDEST": str(chart.WIDEST),
        "CLOSEST": str(chart.CLOSEST),
    }
    text = JS
    for name, value in values.items():
        text = text.replace(name, value)
    return text


def read(path: Path) -> dict[str, Any] | None:
    """Return the summary as it is now, or None when there is none."""
    try:
        found = json.loads(path.read_text("utf-8"))
        if "recording" not in found:  # an earlier version's, just after an update
            return None
        return words.aged(found, time.monotonic())
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _card(area: str, title: str, body: str, warn: bool = False) -> str:
    more = " warn" if warn else ""
    return f'<section class="card g-{area}{more}"><h2>{title}</h2>{body}</section>'


def _emergencies(s: dict[str, Any]) -> str:
    active, _old = words.emergencies(s)
    if not active:
        line = html.escape(words.no_emergency_line(s))
        calm = line.startswith("No emergency received. ")
        tone = "" if calm else " act"
        return f'<p class="note calm{tone}">{line}</p>'
    then = {**s, "late": float("inf")}
    out = ""
    for e in active:
        place, age = words.emergency_place(e, s["people"])
        where = words.nowhere_line(e, s)
        if place:
            spot = chart.where_line((place[0], place[1]), s["mules"])
            where = f"Position {words.ago(age)} old: {spot}."
        old = html.escape(words.emergency_line(e, then), quote=True)
        out += (
            f"<section class=sos><h2>Emergency: "
            f"{html.escape(e['callsign'] or 'name not known')}</h2>"
            f'<p data-old="{old}">{html.escape(words.emergency_line(e, s))}</p>'
            f"<p>{html.escape(where)}</p></section>"
        )
    return out


def _needs(s: dict[str, Any]) -> str:
    found = words.needs(s)
    unknown = [] if words.stale(s) else words.not_known(s)
    rows = "".join(f"<li>{html.escape(x)}</li>" for x in found)
    if unknown:
        listed = html.escape(", ".join(unknown))
        rows += f"<li class=sub>Not known: {listed}.</li>"
    if rows:
        return _card("needs", "Needs you", f"<ul class=todo>{rows}</ul>", warn=True)
    top = html.escape(words.headline(s))
    was = ""
    if words.stale(s) and (silent := words.quiet(s)):
        names = ", ".join(p["callsign"] for p in silent)
        was = f"<p>Quiet when last seen: {html.escape(names)}.</p>"
    return _card("needs", "Needs you", f"<p>{top}</p>{was}")


def route(p: dict[str, Any]) -> str:
    """Say by which way someone is heard."""
    if p["blocked"]:
        return "Blocked"
    if p["web"]:
        return "Browser map"
    if p["wifi"]:
        return f"On the Wi-Fi of {p['wifi']}"
    if p["lora_age"] is not None and p["lora_age"] <= (p["age"] or 0) + 60:
        return "By LoRa radio"
    if p["was_on"]:
        return f"Last on the Wi-Fi of {p['was_on']}"
    return "Not on a mule's Wi-Fi now"


def _row(p: dict[str, Any], tone: str) -> str:
    heard = "never heard" if p["never"] else f"{words.ago(p['age'])} ago"
    if p["age"] is None and not p["never"]:
        heard = "time unknown"
    place = f"position {words.ago(p['point_age'])} old" if p["point"] else "no position"
    return (
        f"<li class={tone or 'on'}><b>{html.escape(p['callsign'])}"
        f"{', emergency' if tone == 'e' else ''}</b>"
        f"<b>{heard}</b><span>{html.escape(route(p))}</span><span>{place}</span></li>"
    )


def _people(s: dict[str, Any]) -> str:
    alarm = {words.who(e, s["people"]) for e in words.emergencies(s)[0]}
    raised = [p for p in s["people"] if p["uid"] in alarm]
    silent = [p for p in words.quiet(s) if p["uid"] not in alarm]
    tone = {p["uid"]: "q" for p in silent} | {p["uid"]: "e" for p in raised}
    apart = [p for p in s["people"] if p["uid"] not in alarm]
    never = [p for p in apart if p["never"]]
    gone = [p for p in apart if not p["never"] and (p["age"] or 0) > words.GONE_S]
    left = {p["uid"] for p in [*never, *gone]}
    rest = sorted(
        (p for p in s["people"] if p["uid"] not in left and p["uid"] not in tone),
        key=lambda p: -(p["age"] or 0),
    )
    today = [*raised, *silent, *rest]
    lately = sum(1 for p in today if p["age"] is not None and p["age"] <= words.QUIET_S)
    counts = (
        f"<div class=big><div><b>{len(today)}</b>heard in 24 h</div>"
        f"<div><b>{lately}</b>in the last 10 min</div>"
        f"<div{' class=q' if silent else ''}><b>{len(silent)}</b>quiet</div></div>"
    )
    rows = [_row(p, tone.get(p["uid"], "")) for p in today]
    body = counts + f"<ul class=who>{''.join(rows[:FIRST])}</ul>"
    if len(rows) > FIRST:
        body += (
            f"<details id=everyone><summary>{len(rows) - FIRST} more</summary>"
            f"<ul class=who>{''.join(rows[FIRST:])}</ul></details>"
        )
    for key, said, them in (
        ("gone", "not heard for over a day", gone),
        ("never", "joined, never heard", never),
    ):
        if them:
            body += (
                f"<details id={key}><summary>{len(them)} {said}</summary>"
                f"<ul class=who>{''.join(_row(p, '') for p in them)}</ul></details>"
            )
    if note := words.untracked(s):
        body += f"<p class=hint>{html.escape(note)}</p>"
    body += (
        "<p class=hint>Quiet may only mean out of range. Only who was heard is listed: "
        "count people by voice.</p>"
    )
    return _card("people", "People, longest silence first", body)


def _map(s: dict[str, Any], width: int, height: int, asked: chart.View | None) -> str:
    drawn = chart.draw(s, width, height, asked)
    unplaced = [m["name"] for m in s["mules"] if not m["point"]]
    body = (
        f"<div id=map>{drawn or '<p>Nobody has sent a position yet.</p>'}</div>"
        "<div class=zoom><button type=button data-zoom=1 aria-label='Zoom in'>+"
        "</button><button type=button data-zoom=-1 aria-label='Zoom out'>&minus;"
        "</button><button type=button data-zoom=fit>Fit everyone</button></div>"
    )
    if unplaced:
        names = html.escape(", ".join(unplaced))
        body += f"<p>Not on the map: {names}. Set its place below.</p>"
    body += (
        "<p class=hint>A hollow dot is someone quiet. An age is how old the position "
        "is, from 5 minutes on. A mule is drawn where its nearest phone is, unless set "
        "by hand. Lines are links, not how far a signal reaches. A dot without a name "
        "had no room for it: zoom in.</p>"
    )
    return _card("map", "Map", body)


def _links(s: dict[str, Any]) -> str:
    old, rows = words.stale(s), ""
    for x in s["links"]:
        state = "unknown" if old else x["state"]
        kind = {"ok": "", "none": "unknown", "one-way": "lost"}.get(state, state)
        pair = f"{x['a']} to {x['b']}: " if len(s["mules"]) > 2 else ""
        line = html.escape(pair + words.link_line(x, old))
        rows += f'<li class="{kind}">{line}</li>'
    if not rows:
        rows = "<li class=unknown>No other mule is known here yet.</li>"
    return _card("links", "Links between mules", f"<ul class=linked>{rows}</ul>")


def part(
    s: dict[str, Any] | None,
    width: int = 360,
    height: int = 340,
    asked: chart.View | None = None,
) -> str:
    """Return the part of the page that changes."""
    if s is None:
        return (
            "<p class='note bad' data-stale role=alert>Nothing could be read on this "
            "mule. Use voice radio and the paper roster.</p>"
        )
    clock = {"ok": "clock confirmed", "bad": "clock not confirmed"}.get(
        s["clock"], "clock not checked"
    )
    version = html.escape(s["version"] or "unknown")
    at = time.strftime("%H:%M:%S", time.localtime(s["at"]))
    old = words.stale(s)
    banner = (
        f"Not current since {at[:5]}. Use voice radio until this page is back. What "
        "is below is old."
    )
    return (
        f"<p class=old role=alert{' data-stale' if old else ''}>{banner}</p>"
        + _emergencies(s)
        + f"<p class=fresh><span>Seen from <b>{html.escape(s['node'])}</b>, the main "
        f"mule</span><span>Read at {at}, {clock}, version {version}</span></p>"
        "<div class=opsgrid>"
        + _needs(s)
        + _map(s, width, height, asked)
        + _people(s)
        + _links(s)
        + "</div>"
    )


def place_form(s: dict[str, Any] | None, csrf: str) -> str:
    """Return the form that sets a mule's place by hand."""
    if s is None or not s["mules"]:
        return ""
    chosen = "".join(
        f'<option value="{html.escape(m["id"])}">{html.escape(m["name"])}</option>'
        for m in s["mules"]
        if chart_id(m["id"])
    )
    if not chosen:
        return ""
    return (
        "<div class=card><details id=aim><summary>Set a mule's place by hand"
        "</summary><p>Move the map until the red cross is on the mule. Then press "
        "<b>Put it here</b>. It stays there until you change it, even if the mule "
        "moves.</p><form method=post action=operations-place data-place>"
        f"<input type=hidden name=csrf value={csrf}>"
        f"<label>Mule<select name=mule>{chosen}</select></label>"
        "<label>Latitude, longitude (empty: the red cross)<input name=at "
        "inputmode=text autocomplete=off placeholder='38.80000, -104.80000'></label>"
        "<button class=primary name=do value=set>Put it here</button>"
        "<button name=do value=clear formnovalidate>Use its phones' place again"
        "</button></form></details></div>"
    )


def log_body(events: list[dict[str, Any]], kind: str) -> str:
    """Return the log, newest first, with a choice of what to show."""
    picks = "".join(
        f"<option value={k}{' selected' if k == kind else ''}>{v}</option>"
        for k, v in logbook.KINDS.items()
    )
    choose = (
        "<form class=card action=operations-log><label>Show<select name=kind "
        f"onchange='this.form.submit()'><option value=''>Everything</option>{picks}"
        "</select></label><noscript><button>Show</button></noscript></form>"
    )
    rows = "".join(
        f"<li class={'e' if e.get('kind') == 'emergency' else 'on'}>"
        f"<b>{html.escape(e['text'])}</b>"
        f"<span>{words.clock_time(e['at'])}</span></li>"
        for e in events
    )
    body = f"<ul class=who>{rows}</ul>" if rows else "<p>Nothing is in it yet.</p>"
    return (
        f"{CSS}{choose}<div class=card><p class=hint>Newest first, at most "
        f"{logbook.SHOWN}. Times are when this mule learned of it, by its clock. For "
        "messages it shows who wrote to whom, not the text.</p>"
        f"{body}</div>"
    )


def chart_id(box: str) -> bool:
    """Whether this is a mule's own identity, not only the address of one missing."""
    return len(box) == 6 and all(c in "0123456789abcdef" for c in box)


def placed(form: dict[str, str], known: dict[str, Any], now: float) -> dict[str, Any]:
    """Return the places set by hand with this form's change; ValueError if wrong."""
    box = form.get("mule", "")
    if not chart_id(box):
        raise ValueError("Choose a mule")
    rest = {k: v for k, v in known.items() if k != box}
    if form.get("do") == "clear":
        return rest
    try:
        lat, lon = (float(x) for x in form.get("at", "").split(","))
    except ValueError:
        raise ValueError("Write the place as latitude, longitude") from None
    if not (abs(lat) <= 85 and abs(lon) <= 180):  # also refuses "nan"
        raise ValueError("That latitude or longitude does not exist")
    return {**rest, box: {"point": [lat, lon], "at": int(now)}}
