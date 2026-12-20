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
from pathlib import Path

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


def form(once: str, callsign: str = "", code: str = "") -> str:
    """Return the sign-up form. `once` makes a second tap harmless."""
    return (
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
        "<label><input type=checkbox name=notice value=yes required> I know that "
        "this exercise records my position, my messages and when I was "
        "connected.</label>"
        "<button class=primary>Join</button></form>"
        "<p class=hint>The administrator gives out the code. Letters, digits, spaces "
        "and dashes are fine in a callsign. It must be yours alone.</p>"
    )


def panel(csrf: str, code: str | None, qr: str | None) -> str:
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
        "<details><summary>Show a QR code for it</summary>"
        "<p class=hint>For phones already on the exercise Wi-Fi. It fills in the "
        f"code.</p>{qr or ''}</details>"
        "<p class=hint>Anyone on the Wi-Fi with this code can join. Turn it off once "
        "everyone is in. Check the accounts below for names you do not know.</p>"
        + button("off", "Turn it off")
        + button("on", "Change the code")
    )
