"""How every page a person sees looks: colours, type, the mark and the signal line.

One place, so the Wi-Fi welcome, the join page, the node's own page and the
administrator's setup are one product. Each page carries the whole style inline:
nothing is fetched, so a page looks the same with no internet, in the window a phone
opens on joining the Wi-Fi, and after a takeover.

The colours are winter ground: spruce, lichen and snow. Blaze orange is what search
teams wear to be seen, so here it only ever means "this needs you".
"""

from __future__ import annotations

import html
from pathlib import Path

#: The name on every page's masthead.
PRODUCT = "FERAL MULE"

#: The one address people are given (Program Owner, 2027-01-01): the join page, the
#: browser map, live video and the setup page, all on the main MULE, whichever MULE's
#: Wi-Fi the phone is on. ots.<domain> opens the same pages and stays: TAK apps and the
#: other MULEs use it, and it is the way in for a phone that cannot look up ".local".
WEB = "mule.local"

#: Where the menu leads, by hand, when a page did not send someone on by itself. The
#: paths are on the address the person came by, so a sign-in there still counts.
#: nginx-ots.conf and nginx-portal.conf answer every one of them.
MENU = (
    ("/", "Start page"),
    ("/join.html", "Join with a TAK app"),
    ("/do.html", "What you can do"),
    ("/map?participant=1", "Map in the browser"),
    ("/map?participant=1#live", "Live video"),
    ("/places", "Places and layers"),
    ("/away.html", "Your Meshtastic radio"),
    ("/health", "Is the MULE working?"),
    ("/setup/", "Setup, for the administrator"),
)
#: There until the node has a role (ftx_setup.py). Every address leads to setup then.
SETUP_MODE = Path("/etc/fml-ftx/setup-mode")

#: Two mule's ears that are also two antennas.
MARK = (
    '<svg class=mark viewBox="0 0 32 32" aria-hidden=true fill=none '
    "stroke=currentColor stroke-width=2.6 stroke-linejoin=round "
    'stroke-linecap=round><path d="M14 27C7 21 4 11 6.5 3c6 4 8.5 13 7.5 24z"/>'
    '<path d="M18 27c7-6 10-16 7.5-24-6 4-8.5 13-7.5 24z"/></svg>'
)

STYLE = (
    ":root{color-scheme:light dark;--bg:#edf1ee;--card:#fff;--ink:#14211b;"
    "--sub:#4d5d55;--line:#cbd6cf;--acc:#1d694d;--ok:#1d694d;--warn:#994800;"
    "--bad:#b3261e;--btn:#1d694d;--onbtn:#fff;--chip:#e2eae5;--blaze:#e8590c;--tab:#fff}"
    "@media (prefers-color-scheme:dark){:root{--bg:#101a15;--card:#192620;"
    "--ink:#e9f0eb;--sub:#aabab1;--line:#33453c;--acc:#7cd0a9;--ok:#7cd0a9;"
    "--warn:#f3a45c;--bad:#ff9a8a;--btn:#7cd0a9;--onbtn:#0e2018;--chip:#23332b;"
    "--blaze:#ff7a2e;--tab:#41574c}}"
    "*,*::before,*::after{box-sizing:border-box}[hidden]{display:none!important}"
    "html{-webkit-text-size-adjust:100%}"
    "body{margin:0;background:var(--bg);color:var(--ink);overflow-wrap:anywhere;"
    'font:1.0625rem/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}'
    "main{max-width:36rem;margin:0 auto;padding:0 16px 48px}"
    ".marking{margin:0;padding:.3rem 16px;background:var(--ink);color:var(--bg);"
    "text-align:center;font-weight:700;print-color-adjust:exact;"
    "-webkit-print-color-adjust:exact}"
    # Focus is shown on every control, for a keyboard or a switch.
    ":focus-visible{outline:3px solid var(--blaze);outline-offset:2px}"
    ".top{display:flex;align-items:center;justify-content:space-between;gap:12px;"
    "max-width:36rem;margin:0 auto;padding:12px 16px;min-height:60px}"
    ".brand{display:flex;align-items:center;gap:8px;font-weight:700;"
    "letter-spacing:.02em;color:var(--acc)}.mark{width:26px;height:26px;flex:none}"
    # The menu: a list over the page, opened by hand. No script, so it always works.
    ".menu{position:relative;border:0;margin-left:auto;order:2}.menu[open]{padding:0}"
    ".menu summary{white-space:nowrap;min-height:44px;padding:0 .9rem;gap:8px;"
    "border:1.5px solid var(--line);border-radius:12px;background:var(--card)}"
    ".menu summary::after,"
    ".menu[open] summary::after{display:none}.menu summary::before{content:'';"
    "width:18px;height:12px;border:solid currentColor;border-width:2px 0;"
    "background:linear-gradient(currentColor,currentColor) center/100% 2px no-repeat}"
    ".menu nav{position:absolute;z-index:5;top:50px;right:0;width:min(19rem,88vw);"
    "padding:4px 16px;background:var(--card);border:1.5px solid var(--line);"
    "border-radius:16px;box-shadow:0 8px 28px #0004}"
    ".top .menu nav a,.places a{display:flex;align-items:center;min-height:48px;"
    "color:var(--ink);font-size:1rem;font-weight:600;text-decoration:none;"
    "border-top:1px solid var(--line)}"
    ".top .menu nav a:first-child,.places a:first-child{border-top:0}"
    ".top a{display:inline-flex;align-items:center;min-height:44px;"
    "color:var(--sub);font-size:.9rem}"
    "h1{font-size:1.9rem;line-height:1.15;letter-spacing:-.02em;font-weight:700;"
    "margin:.5rem 0 .6rem;text-wrap:balance}"
    "h2{font-size:1.25rem;line-height:1.3;letter-spacing:-.01em;margin:0 0 .4rem}"
    "h3{font-size:1.0625rem;margin:1.2rem 0 .3rem}"
    "p{margin:.5rem 0}a{color:inherit;text-underline-offset:.15em}"
    "code{font:inherit;font-weight:600;font-variant-numeric:tabular-nums slashed-zero}"
    "ul,ol{padding-left:1.4rem;margin:.6rem 0}li{margin:.45rem 0}"
    ".card{background:var(--card);border:1px solid var(--line);border-radius:18px;"
    "padding:18px;margin:0 0 14px}"
    ".card>:last-child,.card>:last-child>:last-child{margin-bottom:0}"
    ".card>details:last-child{margin-bottom:-10px}"
    ".card.warn{border:2px solid var(--blaze)}"
    ".card.warn>h2{color:var(--warn)}"
    ".sub,.hint{color:var(--sub);font-size:.95rem}"
    ".k{color:var(--sub);font-size:.9rem;margin:0}"
    ".steps{display:flex;gap:6px;margin:8px 0 10px}.steps span{flex:1;height:5px;"
    "border-radius:3px;background:var(--line)}.steps .on{background:var(--acc)}"
    # The signal line: how far this phone's connection reaches. Always the truth.
    ".trail{display:flex;list-style:none;margin:1rem 0 1.2rem;padding:0}"
    ".trail li{position:relative;flex:1;margin:0;padding:36px 4px 0;font-size:.9rem;"
    "line-height:1.3;text-align:center;color:var(--sub)}"
    ".trail li::before{content:'';position:absolute;z-index:1;top:4px;left:50%;"
    "width:22px;height:22px;margin-left:-11px;border-radius:50%;"
    "border:2px solid var(--sub);background:var(--bg)}"
    ".trail li+li::after{content:'';position:absolute;top:13px;right:50%;width:100%;"
    "border-top:4px dotted var(--line)}"
    ".trail .done,.trail .now{color:var(--ink);font-weight:600}"
    ".trail .done::before{border-color:var(--ok);background:var(--ok) "
    "radial-gradient(circle,var(--card) 0 3.5px,transparent 4.5px)}"
    ".trail li.done::after{border-top:4px solid var(--ok)}"
    ".trail .now::before{border:4px solid var(--acc)}"
    ".trail .stop::before{border:4px solid var(--blaze)}"
    ".trail .stop{color:var(--warn);font-weight:600}"
    ".trail b{position:absolute;width:1px;height:1px;overflow:hidden;"
    "clip-path:inset(50%)}"
    "@media (prefers-reduced-motion:no-preference){"
    ".trail .now::before{animation:seek 2s ease-out infinite}"
    "@keyframes seek{from{box-shadow:0 0 0 0 color-mix(in srgb,var(--acc) 45%,"
    "transparent)}70%,to{box-shadow:0 0 0 9px transparent}}}"
    # What the phone check found, in words (phone-check.js).
    ".checks{list-style:none;padding:0;margin:.4rem 0}.checks li{margin:0;"
    "padding:.65rem 0;border-top:1px solid var(--line)}"
    ".checks li:first-child{border-top:0}.checks span{color:var(--sub)}"
    # Being in is the news: it goes under the signal line, and the way in steps back.
    ".arrived{margin:0 0 14px;padding:16px 18px;border-radius:18px;"
    "background:var(--btn);color:var(--onbtn);font-weight:600}"
    "label{display:block;margin:1rem 0 0;color:var(--sub);font-size:.95rem}"
    "input,textarea,select{display:block;width:100%;max-width:100%;min-height:48px;"
    "margin:.3rem 0 0;padding:.5rem .8rem;font:inherit;font-size:1.0625rem;"
    "color:var(--ink);background:var(--card);border:1.5px solid var(--sub);"
    "border-radius:12px}input[type=hidden]{display:none}"
    # WCAG 2.2 2.5.8: targets "at least 24 by 24 CSS pixels" (setup_layout.py).
    # In px, not em: inside a label's smaller text 1.5em came to 22 px (CI).
    "input[type=checkbox]{display:inline-block;width:24px;height:24px;"
    "min-height:0;margin:0 .5rem 0 0;vertical-align:middle;accent-color:var(--btn)}"
    ".agree{display:grid;grid-template-columns:24px 1fr;gap:12px;align-items:start;"
    "min-height:44px}.agree input[type=checkbox]{margin:0}"
    # A long list of them: a row each, with the text beside its box, not under it.
    ".ticks .agree{margin:0;align-items:center}.ticks+h2{margin-top:1.4rem}"
    "button.primary+button{margin-top:.7rem}"
    "button{font:inherit;min-height:46px;padding:.5rem 1.1rem;border-radius:12px;"
    "border:1.5px solid var(--line);background:var(--card);color:var(--ink);"
    "cursor:pointer}"
    "button:active,.button:active,.choice:active,.go:active{filter:brightness(.92)}"
    "button:disabled{opacity:.7}"
    "button.primary{display:block;width:100%;min-height:54px;margin:1.1rem 0 0;"
    "background:var(--btn);color:var(--onbtn);border:0;font-weight:650}"
    ".button{display:inline-block;min-height:46px;padding:.6rem 1.1rem;"
    "border-radius:12px;border:1.5px solid currentColor;text-decoration:none;"
    "font-weight:650}"
    # The one thing to do next, the full width of the thumb's reach.
    ".next .button{display:block;margin:.2rem 0;min-height:54px;"
    "padding:.85rem 1.1rem;text-align:center;background:var(--btn);"
    "border-color:var(--btn);color:var(--onbtn)}"
    ".in .next .button{background:none;color:inherit;border-color:var(--line)}"
    # Two taps that open ATAK, each with what it will ask.
    ".taps{list-style:none;padding:0}.taps li{margin:0 0 1.1rem}"
    ".taps .button{display:flex;align-items:center;justify-content:center;"
    "min-height:54px;margin:0 0 .5rem}.taps span{color:var(--sub);font-size:.95rem}"
    ".tabs{display:flex;gap:4px;padding:4px;margin:0 0 14px;border-radius:14px;"
    "background:var(--chip)}.tabs a{flex:1;min-height:46px;padding:.6rem;"
    "border-radius:11px;text-align:center;text-decoration:none;font-weight:600}"
    ".tabs .on{background:var(--tab);box-shadow:0 1px 3px #0003}"
    # A row that leads somewhere, or opens.
    ".go,summary{display:flex;align-items:center;justify-content:space-between;"
    "gap:12px;min-height:52px;padding:.7rem 0;font-weight:600;"
    "text-decoration:none;cursor:pointer}.go{border-top:1px solid var(--line)}"
    "details{margin:0;border-top:1px solid var(--line)}"
    "details[open]{padding-bottom:.8rem}summary{list-style:none}"
    "summary::-webkit-details-marker{display:none}"
    ".go::after,summary::after{content:'';flex:none;width:9px;height:9px;"
    "margin-right:4px;border:solid var(--sub);border-width:2.5px 2.5px 0 0;"
    "transform:rotate(45deg)}summary::after{transform:rotate(135deg)}"
    "details[open]>summary::after{transform:rotate(-45deg)}"
    "table{width:100%;border-collapse:collapse;margin:.5rem 0}"
    "td,th{border-top:1px solid var(--line);padding:.5rem .4rem;text-align:left;"
    "}td:last-child,th:last-child,td code{white-space:nowrap}"
    # Large text on a small phone: a password may break rather than run off the page.
    "main{container-type:inline-size}@container (max-width:14em)"
    "{td:last-child,th:last-child,td code{white-space:normal}}"
    ".chips{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;"
    "margin:0 0 14px}.chip{background:var(--card);border:1px solid var(--line);"
    "border-radius:12px;padding:12px;font-size:.95rem}"
    ".dot{display:inline-block;width:10px;height:10px;border-radius:50%;"
    "margin:0 7px 0 0;background:var(--sub)}.dot.ok{background:var(--ok)}"
    ".dot.bad{background:var(--blaze)}"
    ".choice{display:block;width:100%;text-align:left;margin:10px 0;padding:16px;"
    "border:1.5px solid var(--line);border-radius:16px;background:var(--card);"
    "color:var(--ink);text-decoration:none;white-space:normal;height:auto}"
    ".choice b{display:block}"
    ".choice span{display:block;color:var(--sub);font-size:.95rem;font-weight:400}"
    ".code{font-size:2.4em;font-weight:700;letter-spacing:.1em}"
    ".joincode{font-size:1.2em;font-weight:700;letter-spacing:.05em}"
    ".address{font-size:1.9rem;letter-spacing:-.01em;margin:.2rem 0}"
    ".long{font-size:1.3rem}"
    # Said aloud, not shown (ftx_again.live).
    ".hush{position:absolute;width:1px;height:1px;margin:0;overflow:hidden;"
    "clip-path:inset(50%)}"
    ".bad{color:var(--bad)}.ok{color:var(--ok)}.unknown{color:var(--warn)}"
    ".note{border-radius:12px;padding:12px 14px;background:var(--chip);"
    "margin:0 0 14px}.note.act{border-left:5px solid var(--blaze)}"
    ".safety{margin:0 0 1rem;color:var(--sub);font-size:.95rem}"
    "fieldset{min-width:0;margin:.6em 0;border:1px solid var(--line);"
    "border-radius:14px}fieldset button{padding:.65em}"
    ".channel{background:#fff;width:min(280px,100% - 16px);padding:8px}"
    ".disconnect button{width:100%;padding:.8em}"
    ".disconnect [value=confirm]{background:#902020;color:#fff;border:0}"
    # Drawings of where to tap (ftx_pictures.py).
    ".pic{display:block;width:min(100%,280px);margin:.8rem auto .2rem;color:var(--ink);"
    "font:600 13px system-ui,sans-serif}.pic text{fill:var(--sub)}.pic .strong{"
    "fill:var(--ink)}.pic .edge{fill:var(--bg);stroke:var(--sub);stroke-width:2}"
    ".pic .field{fill:var(--line)}.pic .sheet{fill:var(--card);stroke:var(--line)}"
    ".pic .file{fill:none;stroke:var(--acc);stroke-width:2}.pic .ink{fill:var(--ink)}"
    ".pic .chosen{fill:var(--acc)}.pic .tap{fill:none;stroke:var(--blaze);"
    "stroke-width:3}"
    # The card an administrator holds up, or prints and pins to a wall.
    ".scan{display:grid;gap:14px}.scan svg{display:block;width:min(100%,260px);"
    "height:auto;margin:.4rem auto;border-radius:12px}.phones{display:grid;gap:14px}"
    "@media (min-width:600px){.scan,.phones{grid-template-columns:1fr 1fr}}"
    "@media print{@page{margin:12mm}:root{color-scheme:light;--bg:#fff;--card:#fff;"
    "--ink:#000;--sub:#333;--line:#999;--acc:#1d694d;--chip:#fff;"
    "--warn:#994800;--bad:#b3261e}"
    ".note{border:1px solid var(--line)}html{font-size:12.5px}"
    "main,.top{max-width:none;padding:0}.top{min-height:0;margin:0 0 8px}"
    ".noprint{display:none!important}.scan,.phones{grid-template-columns:1fr 1fr}"
    ".card{break-inside:avoid;padding:12px;margin:0}.scan,.phones{margin:0 0 10px}"
    ".scan svg{width:52mm}h1{font-size:2rem}}"
    ".row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;"
    "align-items:center;padding:6px 0;border-top:1px solid var(--line)}"
    ".row form{margin:0}.row button{display:inline-block;width:auto}"
    # Places a phone can take (ftx_places.py). The dot is its colour on the map.
    ".box div{display:flex;align-items:center;gap:10px;padding:.55rem 0;"
    "border-top:1px solid var(--line);font-weight:600}.box div:first-child{"
    "border-top:0}.box div::before{content:'';flex:none;width:12px;height:12px;"
    "border-radius:50%;background:currentColor}.box small{color:var(--sub)}"
    "dl{margin:0}dt{color:var(--sub);font-size:.95rem}"
    "dd{margin:0 0 .8rem;font-weight:600}"
    ".get{display:flex;gap:.7rem;align-items:center;min-height:52px;padding:.4rem 0;"
    "border-top:1px solid var(--line);color:inherit}.get span{flex:1}"
    ".get i{width:18px;height:18px;border-radius:50%;border:1px solid #8888}"
    # The four steps after joining (ftx_person.py): done when the MULE sees it or the
    # person says so (phone-check.js).
    ".confirm{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:.8rem}"
    # What you can do (templates/do.html): help first, and what is on now.
    ".help{border-left:6px solid var(--bad)}.does{font-weight:600;margin:.2rem 0 .6rem}"
    ".does.ok::before,.does.off::before{content:'';display:inline-block;width:10px;"
    "height:10px;border-radius:50%;margin-right:8px;background:var(--ok)}"
    ".does.off::before{background:var(--sub)}"
    ".confirm p{flex-basis:100%;margin:0}.step.done{border:2px solid var(--ok)}"
)

#: What each state of a stop on the signal line is called aloud.
STATES = {"done": "done", "now": "next", "stop": "not working", "": "not yet"}
#: A person's way in: the Wi-Fi, the TAK app, and the others seeing them.
STOPS = ("This Wi-Fi", "TAK app", "On the map")


#: Said beside every way in (Program Owner, 2027-01-01, with the Operations page).
NOTICE = (
    "Administrators can see where you are, when you were last heard, which MULE you "
    "are on, your pins and who you message. They can also get the text of private "
    "messages. Kept 30 days after the exercise."
)

BRAND = f"<span class=brand>{MARK}{PRODUCT}</span>"


#: The settings every node of an exercise shares; ``marking`` there is the label.
DEPLOYMENT = Path("/etc/fml-ftx/deployment.yml")
#: The label the setup page offers. TAK itself has no marking to set.
EXERCISE = "EXERCISE"


def marking(path: Path | None = None) -> str:
    """Return this exercise's label, or nothing. A page never fails for want of it."""
    import yaml

    try:
        return str(yaml.safe_load((path or DEPLOYMENT).read_text()).get("marking", ""))
    except (OSError, ValueError, AttributeError, yaml.YAMLError):
        return ""


def band(label: str) -> str:
    """Return the strip across the top of a page that carries the label."""
    return f"<p class=marking>{html.escape(label)}</p>" if label else ""


def places() -> str:
    """Return a link to each place in the menu."""
    return "".join(f'<a href="{to}">{name}</a>' for to, name in MENU)


def menu(*, set_up: bool = True) -> str:
    """Return the menu in a page's top corner; none until the MULE is set up."""
    if not set_up:
        return ""
    return (
        "<details class='menu noprint'><summary>Menu</summary>"
        f"<nav aria-label=Menu>{places()}</nav></details>"
    )


def masthead(link: str = "", *, with_menu: bool = True) -> str:
    """Return the top of a page: the mark, the name, a link if any, and the menu."""
    shown = menu(set_up=with_menu and not SETUP_MODE.exists())
    return f"<header class=top>{BRAND}{link}{shown}</header>"


def trail(*states: str) -> str:
    """Return the signal line with each stop done, now, stop (broken) or not yet."""
    stops = "".join(
        f'<li class="{state}">{name}<b>: {STATES[state]}</b></li>'
        for name, state in zip(STOPS, states, strict=True)
    )
    return (
        f"<ol class=trail id=trail role=list>{stops}</ol>"
        "<div id=arrived role=status></div>"
    )


def document(
    title: str, body: str, *, head: str = "", link: str = "", with_menu: bool = True
) -> str:
    """Return a whole page. The title is escaped here; the rest is HTML already.

    with_menu is off in the window a phone opens by itself on joining the Wi-Fi: it
    cannot open an https page with this network's own certificate.
    """
    return (
        "<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width, initial-scale=1">'
        f"{head}<title>{html.escape(title)}</title><style>{STYLE}</style></head>"
        f"<body>{band(marking())}{masthead(link, with_menu=with_menu)}"
        f"<main>{body}</main></body></html>"
    )
