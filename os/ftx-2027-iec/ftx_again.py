"""The setup pages an administrator comes back to: radio after radio, MULE after MULE.

Radios are plugged into this MULE by USB, set up, and unplugged for good. Several can
be done at once from a USB hub, and the page finds each one as it is plugged in. A
second MULE is set up with the same phone, which has to change Wi-Fi and come back, so
the page says where to go and waits there for the new MULE's number.

The root step (ftx_setup.py apply) writes what it did with each radio to RECORD, and
this page reads it. A radio is told from another of the same make by when Linux made its
device name, because some USB chips all carry the same serial number.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ftx_durable import publish_record

#: In the setup pages' staging folder: what is being set up, and what was.
RECORD = "radios.json"
#: The root step stops a radio's setup after 300 s (ftx_setup.apply). A record of work
#: older than that and a little more was left by a restart.
WORK_S = 330
#: Radios shown as set up: this exercise day's, and no more than this many kept.
DAY_S = 12 * 3600
KEPT = 100
#: A new MULE's own Wi-Fi, before four letters or digits (Program Owner, 2026-12-29).
SETUP_WIFI = "FERAL MULE - Set Up"
#: Radios set up by one press: the ports of a large USB hub.
MOST = 16
#: How ftx_radio.py configure names the radio it set up.
RADIO_LINE = re.compile(r"^radio (![0-9a-f]{8})$", re.MULTILINE)
#: How it names firmware it was told not to touch (configure --pinned-only).
FIRMWARE_LINE = re.compile(r"^firmware (unknown|\d+\.\d+\.\d+)$", re.MULTILINE)
#: What helps a radio that answers badly.
RETRY = "Use a data cable, restart the radio, then try again."

#: Ask this server for the changing part every 4 s and put it in place only when it
#: differs, keeping ticks, typed text and the focus. A page that reloads itself loses
#: them, and starts a screen reader again from the top (WCAG 2.2, 2.2.2 and 3.2.5).
LIVE_JS = """<script>(function(){
var box=document.getElementById('live'),say=document.getElementById('say');
function part(){return box.firstElementChild}
function look(){fetch(box.dataset.from).then(function(r){
if(r.status===403){location.reload();throw 0}
if(!r.ok)throw 0;return r.text()}).then(function(t){
var d=document.createElement('div');d.innerHTML=t;var next=d.firstElementChild;
if(!next||next.dataset.is===part().dataset.is)return;
var kept={},at=document.activeElement&&document.activeElement.id;
part().querySelectorAll('input:not([type=hidden])').forEach(function(i){
kept[i.id]=i.type==='checkbox'?i.checked:i.value});
box.replaceChildren(next);
next.querySelectorAll('input:not([type=hidden])').forEach(function(i){
if(!(i.id in kept))return;
if(i.type==='checkbox')i.checked=kept[i.id];else i.value=kept[i.id]});
var f=at&&document.getElementById(at);if(f)f.focus();
say.textContent=next.dataset.say}).catch(function(){})}
setInterval(function(){if(!document.hidden)look()},4000)})()</script>"""

#: Copies the join code. Without a clipboard the code can still be selected.
COPY_JS = """<script>(function(){var b=document.getElementById('copy');
if(!navigator.clipboard)return;b.hidden=false;b.onclick=function(){
navigator.clipboard.writeText(b.dataset.code).then(function(){
b.textContent='Copied'})}})()</script>"""


@dataclass(frozen=True)
class Plugged:
    """One radio plugged in now."""

    dev: str
    name: str
    seen: int


def seen_at(dev: str) -> int:
    """Return when Linux made this device's name, 0 if it is gone."""
    try:
        return Path(dev).lstat().st_mtime_ns
    except OSError:
        return 0


def label(dev: str) -> str:
    """Return a USB device's name for a person: its make, and its last characters."""
    name = re.sub(r"^usb-|-if\d+(-port\d+)?$", "", Path(dev).name)
    make, _, serial = name.rpartition("_")
    if not make:
        return name
    return f"{make.replace('_', ' ')} ({serial[-4:]})"


def read(staging: Path) -> dict[str, Any]:
    """Return the record, empty if there is none or it cannot be read."""
    try:
        got = json.loads((staging / RECORD).read_text("utf-8"))
    except (OSError, ValueError):
        got = {}
    if not isinstance(got, dict):
        got = {}
    done = got.get("done")
    working = got.get("working")
    return {
        "working": working if isinstance(working, list) else [],
        "since": got.get("since", 0),
        "done": [r for r in done if isinstance(r, dict)]
        if isinstance(done, list)
        else [],
    }


def write(staging: Path, record: dict[str, Any]) -> None:
    """As root: put the record in place for the page."""
    publish_record(staging / RECORD, json.dumps(record) + "\n", public=True)


def begin(staging: Path, waiting: list[str]) -> None:
    """As root: say which radios are being set up, the first of them now."""
    write(staging, read(staging) | {"working": waiting, "since": time.time()})


def finish(staging: Path, dev: str, why: str, said: str = "") -> None:
    """As root: note how one radio went: ``why`` not, or nothing when it is ready.

    ``said`` is the radio tool's own output.
    """
    record = read(staging)
    named = RADIO_LINE.search(said)
    row = {
        "dev": dev,
        "seen": seen_at(dev),
        "why": why,
        "firmware": bool(why and FIRMWARE_LINE.search(said)),
        "radio": named.group(1) if named else "",
        "at": time.time(),
    }
    left = [d for d in record["working"] if d != dev]
    done = [*record["done"], row][-KEPT:]
    write(staging, {"working": left, "since": time.time(), "done": done})


def wanted(form: dict[str, str], radios: list[str]) -> list[str]:
    """Return the radios ticked on the page that are still plugged in."""
    ticked = {v for k, v in form.items() if re.fullmatch(r"dev\d{1,2}", k)}
    return [d for d in radios if d in ticked][:MOST]


def _ready(record: dict[str, Any], now: float) -> list[dict[str, Any]]:
    """Return the radios set up this exercise day, each one once, newest first."""
    out: dict[str, dict[str, Any]] = {}
    for row in reversed(record["done"]):
        if row.get("why") == "" and now - row.get("at", 0) < DAY_S:
            out.setdefault(str(row.get("radio") or (row.get("dev"), row["at"])), row)
    return list(out.values())


def _last(record: dict[str, Any], radio: Plugged) -> str | None:
    """Say why this very radio is not ready, nothing if it is, None if not tried."""
    for row in reversed(record["done"]):
        if row.get("dev") == radio.dev and row.get("seen") == radio.seen:
            return str(row.get("why", ""))
    return None


def told_firmware(staging: Path, dev: str) -> bool:
    """Whether this very radio was held back for its firmware the last time."""
    seen = seen_at(dev)
    for row in reversed(read(staging)["done"]):
        if row.get("dev") == dev and row.get("seen") == seen:
            return row.get("firmware") is True
    return False


def other_firmware(said: str, pinned: str) -> str:
    """Say what a radio's other firmware means, and the two ways on."""
    found = FIRMWARE_LINE.search(said)
    have = found.group(1) if found else "unknown"
    is_ = "is unknown" if have == "unknown" else f"is {have}"
    numbers = [int(n) for n in have.split(".")] if have != "unknown" else []
    deaf = "This MULE cannot read TAK messages from it. " if numbers >= [2, 8] else ""
    return (
        f"Its firmware {is_}, and this exercise uses {pinned}. {deaf}Nothing was "
        f"changed. Best: put {pinned} on the radio first. To use it as it is, tick it "
        "again and press the button."
    )


def _named(row: dict[str, Any]) -> str:
    """Name a finished radio as its owner sees it in the Meshtastic app."""
    node = str(row.get("radio") or "")
    if node:
        return f"Radio ending <b>{html.escape(node[-4:])}</b>"
    return html.escape(label(str(row.get("dev", ""))))


def _live(body: str, say: str) -> str:
    """Wrap a page's changing part, marked so a script can tell when it changed."""
    mark = hashlib.sha256(body.encode()).hexdigest()[:16]
    return f'<div data-is={mark} data-say="{html.escape(say)}">{body}</div>'


def live(source: str, part: str) -> str:
    """Return the part with the script that keeps it current."""
    return (
        "<p id=say role=status class=hush></p>"
        f'<div id=live data-from="{source}">{part}</div>{LIVE_JS}'
        "<noscript><p>Reload this page to see what changed.</p></noscript>"
    )


def tick(radio: Plugged) -> str:
    """Name a radio's tick box, so its tick stays with it as others come and go."""
    return "r" + hashlib.sha256(f"{radio.dev} {radio.seen}".encode()).hexdigest()[:12]


def _pick(radios: list[Plugged], failed: dict[str, str], csrf: str) -> str:
    """Offer the radios that are plugged in and not set up yet."""
    rows = "".join(
        f"<label class=agree for={tick(r)}><input type=checkbox id={tick(r)} "
        f"name=dev{n} "
        f'value="{html.escape(r.dev)}"><span>{html.escape(r.name)}'
        + (
            f"<br><b class=bad>Not set up.</b> {html.escape(failed[r.dev])}"
            if r.dev in failed
            else ""
        )
        + "</span></label>"
        for n, r in enumerate(radios)
    )
    count = len(radios)
    title = "Radio found" if count == 1 else f"{count} radios found"
    return (
        f"<section class=card><h2>{title}</h2>"
        "<form method=post action=radios>"
        f'<input type=hidden name=csrf value="{html.escape(csrf)}">'
        "<p>Tick the team's radios. Setting one up <b>replaces its main channel, "
        f"region and radio settings</b>.</p>{rows}"
        "<button class=primary id=go>Set up</button></form></section>"
    )


def radios_part(
    staging: Path,
    radios: list[str],
    gateway: str | None,
    waiting: bool,
    csrf: str,
    now: float | None = None,
) -> str:
    """Return the changing part of the radios page.

    ``radios`` are those that may be set up: never this MULE's own. ``gateway`` is
    None when the MULE does not know which one is its own; then none is offered.
    """
    now = time.time() if now is None else now
    record = read(staging)
    working = record["working"] if now - record["since"] < WORK_S else []
    ready = _ready(record, now)
    tally = ""
    if ready:
        rows = "".join(f"<li>{_named(r)}</li>" for r in ready)
        tally = (
            f"<section class=card><h2>Set up today: {len(ready)}</h2>"
            "<p class=hint>A radio's name in the Meshtastic app and in Bluetooth ends "
            f"in the same four characters.</p><ul>{rows}</ul></section>"
        )
    if gateway is None:
        body = (
            "<section class='card warn'><h2>Not possible yet</h2><p>This MULE does not "
            "know which radio is its own. Finish setting it up first.</p></section>"
        )
        return _live(body, "Not possible yet")
    if working or waiting:
        left = len(working)
        name = html.escape(label(working[0])) if working else "Starting"
        more = f"<p>{left - 1} more after this one.</p>" if left > 1 else ""
        body = (
            f"<section class=card><h2>Setting up</h2><p><b>{name}</b></p>{more}"
            "<p>Leave it plugged in. It takes up to two minutes, and the radio "
            "restarts.</p></section>"
        )
        return _live(body + tally, "Setting up. Leave the radio plugged in.")
    there = [Plugged(d, label(d), seen_at(d)) for d in radios]
    state = {r.dev: _last(record, r) for r in there}
    good = [r for r in there if state[r.dev] == ""]
    todo = [r for r in there if state[r.dev] != ""]
    parts, say = [], []
    if good:
        word = "it" if len(good) == 1 else "them"
        names = "".join(f"<li>{html.escape(r.name)}</li>" for r in good)
        parts.append(
            f"<section class=arrived><h2>Ready. Unplug {word}.</h2><ul>{names}</ul>"
            "<p>Then plug in the next radio, or go back to setup.</p></section>"
        )
        say.append(f"Ready. Unplug {word}.")
    if todo:
        failed = {r.dev: why for r in todo if (why := state[r.dev])}
        parts.append(_pick(todo[:MOST], failed, csrf))
        say.append("A radio was not set up." if failed else "Radio found.")
    if not there:
        parts.append(
            "<section class=card><h2>Plug in a radio</h2><p>Use a USB <b>data</b> "
            "cable from the radio to this MULE. A USB hub takes several at once. This "
            "page finds them by itself.</p><p class=hint>Nothing after 10 seconds? "
            "Try another cable: many only charge. Then turn the radio on.</p>"
            "</section>"
        )
        say.append("No radio plugged in.")
    return _live("".join(parts) + tally, " ".join(say))


def radios_page(part: str, address: str) -> str:
    """Return the page that sets up radios one after another."""
    away = f"https://{html.escape(address)}/away.html"
    return (
        "<p>For radios that people carry, or that stay on high ground as relays. "
        "Each leaves this MULE once it is set up.</p>"
        + live("radios?part", part)
        + "<section class=card><h2>What to do with a finished radio</h2>"
        "<details><summary>Give it to a person</summary><p>They pair it with their "
        "phone, then follow:</p>"
        f"<p><b>{away}</b></p></details>"
        "<details><summary>Use it as a relay</summary><p>It passes the team's messages "
        "on by itself, with no phone. Put it high and in the open, with a battery, "
        "where it reaches both a MULE and the people beyond.</p><p>A message is passed "
        "on three times at most.</p></details>"
        "<details><summary>No cable, or the radio stays with its owner</summary>"
        "<p>Show them the channel QR code, on the setup page under <b>Radios</b>. "
        "They scan it inside the Meshtastic app.</p></details></section>"
        '<nav aria-label="Setup"><a class=go href="./">Back to setup</a>'
        '<a class=go href="add-mule">Set up another MULE</a></nav>'
    )


def mules_part(waiting: int, csrf: str) -> str:
    """Return the changing part of the add-a-MULE page: is one asking to join."""
    if not waiting:
        return _live(
            "<section class=card><h2>Waiting for the new MULE</h2><p>When it asks to "
            "join, the box for its number appears here.</p></section>",
            "Waiting for the new MULE.",
        )
    return _live(
        "<section class='card warn'><h2>A MULE is asking to join</h2>"
        "<form method=post action=add-mule>"
        f'<input type=hidden name=csrf value="{html.escape(csrf)}">'
        "<label for=number>Number shown on the new MULE</label>"
        "<input id=number name=code inputmode=numeric autocomplete=off required>"
        "<p class=hint>The first MULE you approve becomes the backup: it can take "
        "over, "
        "so it gets a copy of everything, passwords included.</p>"
        "<button class=primary id=go>Approve</button></form></section>",
        "A MULE is asking to join.",
    )


def mules_page(part: str, code: str | None, ssid: str, address: str) -> str:
    """Return the steps that set up another MULE with this same phone."""
    here = f"https://{html.escape(address)}/setup/"
    wifi = f"<b>{html.escape(ssid)}</b>" if ssid else "this Wi-Fi"
    if code:
        shown = html.escape(code)
        first = (
            "<li><b>Copy the join code.</b> You need it on the new MULE."
            f"<br><span class=joincode>{shown}</span><br>"
            f'<button type=button id=copy hidden data-code="{shown}">Copy the code'
            f"</button>{COPY_JS}</li>"
        )
        choose = "Choose <b>Join by radio</b> and paste the code."
    else:
        first = (
            "<li><b>Connect the two MULEs with an Ethernet cable.</b> This exercise "
            "has no join code.</li>"
        )
        choose = "Choose <b>Join by cable</b>."
    return (
        "<p>One phone is enough. It changes Wi-Fi twice, so read this first.</p>"
        "<section class=card><h2>On the new MULE</h2><ol>"
        f"{first}"
        "<li><b>Turn the new MULE on</b> near this one. In your phone's Wi-Fi "
        f"settings, join <b>{SETUP_WIFI}</b> and four letters or digits.</li>"
        f"<li>Open <b>{here}</b> there. It is the same address, on the other MULE, so "
        "your browser warns about the certificate again.</li>"
        "<li>If it asks for a Wi-Fi password first, choose one, then join its Wi-Fi "
        f"again with it.</li><li>{choose}</li>"
        "<li><b>Remember the six-digit number</b> it shows.</li></ol>"
        "<h2>Back here</h2><ol start=7>"
        f"<li>Join {wifi} again and open <b>{here}</b>.</li>"
        "<li>Open <b>Set up another MULE</b> and type the number below.</li>"
        "</ol></section>"
        + live("add-mule?part", part)
        + '<nav aria-label="Setup"><a class=go href="./">Back to setup</a>'
        '<a class=go href="radios">Set up radios</a></nav>'
    )


def way_back(address: str, ssid: str = "") -> str:
    """Tell someone on a new MULE's setup Wi-Fi how to get back to the host."""
    wifi = f"<b>{html.escape(ssid)}</b>" if ssid else "the exercise Wi-Fi"
    return (
        "<h2>Back to the main MULE</h2><ol>"
        f"<li>In your phone's Wi-Fi settings, join {wifi}.</li>"
        f"<li>Open <b>https://{html.escape(address)}/setup/</b>.</li></ol>"
    )
