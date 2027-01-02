"""Sign-up with the exercise code, so joining needs no administrator.

The Program Owner's baseline for the FTX (2026-12-19): a person types their callsign
and the exercise code, their account is made and the file for their phone downloads.
This is an exercise deviation: a shared code says that someone was told it, not who
they are. FML-ADR-090 (proposed) records what the product should do instead.

The administrator turns it on and off, or changes the code, on the setup page. It is
off until then. The standby keeps a copy, so a code already handed out still works
after a takeover.
"""

from __future__ import annotations

import hmac
import html
import json
import re
import secrets
from collections.abc import Callable
from pathlib import Path

import ftx_look
from ftx_durable import publish_record

#: Capitals and digits, with none that read alike (no I, O, 0 or 1).
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
#: Attempts from one phone in ten minutes. The code has 40 bits.
ATTEMPTS, WINDOW_S = 20, 10 * 60


def plain(typed: str) -> str:
    """Return a code as typed, without spaces, dashes or lower case."""
    return re.sub(r"[^A-Z0-9]", "", typed.upper())


def callsign_name(typed: str) -> str:
    """Return the account name for a callsign: "Rescue 12" is rescue_12."""
    return re.sub(r"[\s-]+", "_", typed.strip()).lower()


class SignUp:
    """The exercise code, kept in one file that also says sign-up is on."""

    def __init__(self, path: Path) -> None:
        """Remember where the code is kept."""
        self.path = path

    def code(self) -> str | None:
        """Return the code while sign-up is on. An unreadable file means off."""
        try:
            code = json.loads(self.path.read_text("utf-8"))["code"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        good = isinstance(code, str) and re.fullmatch(f"[{ALPHABET}]{{8}}", code)
        return code if good else None

    def turn_on(self) -> str:
        """Turn sign-up on with a new code; an earlier code stops working."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        publish_record(self.path, json.dumps({"code": code}))
        return code

    def turn_off(self) -> None:
        """Turn sign-up off. Accounts already made keep working."""
        publish_record(self.path, json.dumps({"code": None}))

    def accepts(self, typed: str) -> bool:
        """Whether this is the code, while sign-up is on."""
        code = self.code()
        return code is not None and hmac.compare_digest(
            code.encode(), plain(typed).encode()
        )


def shown(code: str) -> str:
    """Return the code as it is read out: ABCD-EFGH."""
    return f"{code[:4]}-{code[4:]}"


#: The card's code comes after the #, which no request and no log holds. Asking for
#: /stay marks this phone as let through, so it keeps a Wi-Fi without internet; asked
#: for as a picture, which this page's policy allows, and never shown.
FROM_CARD = """<script>
(function(){var c=/^#code=([A-Z0-9]{8})$/.exec(location.hash),
i=document.querySelector('input[name=code]');
if(c&&!i.value)i.value=c[1];
new Image().src='/stay';})();
</script>"""


def form(once: str, callsign: str = "", code: str = "") -> str:
    """Return the sign-up form. `once` makes a second tap harmless."""
    return (
        "<p class=hint>Have <b>iTAK</b> or <b>ATAK</b> on this phone already, and turn "
        "any VPN off.</p>"
        "<form method=post action=/join/ "
        "onsubmit=\"var b=this.querySelector('button');b.disabled=true;"
        "b.textContent='Making your file...'\">"
        f'<input type=hidden name=once value="{html.escape(once)}">'
        "<label>Your callsign"
        f'<input name=callsign value="{html.escape(callsign)}" required '
        "maxlength=32 autocapitalize=none autocorrect=off autocomplete=off "
        "spellcheck=false></label>"
        "<label>Exercise code"
        f'<input name=code value="{html.escape(code)}" required maxlength=20 '
        "autocapitalize=characters autocorrect=off autocomplete=off "
        "spellcheck=false></label>"
        "<label class=agree><input type=checkbox name=notice value=yes required>"
        "<span>I know that this exercise records my position, my messages and when I "
        f"was connected.</span></label><p class=note>{ftx_look.NOTICE}</p>"
        "<button class=primary>Join</button></form>"
        "<p class=hint>The administrator gives out the code. Letters, digits, spaces "
        "and dashes are fine in a callsign. It must be yours alone.</p>" + FROM_CARD
    )


def wifi_text(ssid: str, password: str) -> str:
    """Return what a phone's camera reads as "join this Wi-Fi"."""

    def safe(text: str) -> str:
        return re.sub(r'([\\;,:"])', r"\\\1", text)

    return f"WIFI:T:WPA;S:{safe(ssid)};P:{safe(password)};;"


#: What to do on each phone, for the card. The pages say the same as they go.
CARD_STEPS = {
    "iPhone, with iTAK": (
        "Scan code 1 and join the Wi-Fi. If a window opens, tap <b>Done</b>.",
        "Scan code 2 and open the page. Type your callsign and tap <b>Join</b>. Your "
        "file downloads.",
        "In iTAK: Settings, Network, Servers, the plus sign, <b>Upload Server "
        "Package</b>. Pick the file from Downloads.",
        "Allow <b>Local Network</b> and <b>Location</b>.",
    ),
    "Android, with ATAK": (
        "Scan code 1 and join the Wi-Fi. If asked, tap <b>Keep this Wi-Fi</b>.",
        "Scan code 2 and open the page. Type your callsign and tap <b>Join</b>.",
        "Tap <b>Get ATAK ready</b>, then <b>Yes</b> in ATAK. Go back to the page.",
        "Tap <b>Connect ATAK</b>, then <b>Yes</b>. Allow <b>Location</b>.",
    ),
}


def card_steps() -> str:
    """Return the steps for each kind of phone, side by side."""
    phones = "".join(
        f"<section class=card><h2>{phone}</h2><ol>"
        + "".join(f"<li>{step}</li>" for step in steps)
        + "</ol></section>"
        for phone, steps in CARD_STEPS.items()
    )
    return f"<div class=phones>{phones}</div>"


def invite(
    ssid: str,
    password: str | None,
    code: str | None,
    domain: str,
    draw: Callable[[str], str | None],
) -> str:
    """Return the join card, to hold up or print: Wi-Fi, sign-up, then the steps."""
    missing = "<p class=bad>The QR code could not be drawn.</p>"
    if password is None:
        wifi = "<p class=bad>This node cannot read the Wi-Fi password.</p>"
    else:
        wifi = (
            (draw(wifi_text(ssid, password)) or missing)
            + f"<p>Network <b>{html.escape(ssid)}</b><br>Password "
            f"<code id=wifi-password>{html.escape(password)}</code></p>"
        )
    safe = html.escape(domain)
    if code is None:
        join = "<p>Joining with a code is <b>off</b>. Turn it on under People.</p>"
    else:
        # After the #, so the code is in no request and no log (FROM_CARD).
        join = (
            (draw(f"https://{ftx_look.WEB}/join/#code={code}") or missing)
            + f"<p>Or go to <b>{ftx_look.WEB}</b><br>Exercise code "
            f"<code>{shown(code)}</code></p>"
        )
    return (
        "<p class=safety>This is an exercise system. It does <b>not</b> replace your "
        "radio or 911.</p>"
        "<p><b>Before you come:</b> install iTAK or ATAK while you have internet. "
        "<b>Before you scan:</b> turn off any VPN.</p>"
        "<div class=noprint><button class=primary type=button onclick=print()>"
        "Print this card</button>"
        "<p class=hint>Whoever sees this card can join the exercise.</p></div>"
        "<div class=scan>"
        f"<section class=card><h2>1. Join the Wi-Fi</h2>{wifi}</section>"
        f"<section class=card><h2>2. Sign up</h2>{join}</section></div>"
        f"{card_steps()}"
        "<p class=note>The browser warns <b>once</b> that the connection is not "
        "private, because this network has its own certificate. Check that the "
        f"address is <b>{ftx_look.WEB}</b>, then continue. Stop at any other warning "
        "and ask the administrator.</p><p class=note>If "
        f"<b>{ftx_look.WEB}</b> does not open on a phone, go to "
        f"<b>http://go.{safe}</b> there. The address is then <b>ots.{safe}</b>.</p>"
    )


def panel(csrf: str, code: str | None) -> str:
    """Return the administrator's sign-up controls."""
    hidden = f"<input type=hidden name=csrf value={csrf}>"

    def button(value: str, text: str, kind: str = "") -> str:
        return (
            f"<form method=post action=signup>{hidden}"
            f"<input type=hidden name=set value={value}>"
            f"<button{kind}>{text}</button></form>"
        )

    if code is None:
        return (
            "<p class=sub>Joining with a code is <b>off</b>. Turn it on and people add "
            "themselves from the page that opens on the Wi-Fi.</p>"
            + button("on", "Turn on joining with a code", " class=primary")
        )
    return (
        "<p class=sub>People join with this exercise code:</p>"
        '<p style="font-size:2rem;margin:.3rem 0"><b>'
        f"<code id=exercise-code>{shown(code)}</code></b></p>"
        "<p><a class=button href=invite>Show or print the join card</a></p>"
        "<p class=hint>Anyone on the Wi-Fi with this code can join. Turn it off once "
        "everyone is in. Check the accounts below for names you do not know.</p>"
        + button("off", "Turn it off")
        + button("on", "Change the code")
    )
