"""The setup page's choice of who shows on LoRa: everyone, or one marker a team (B-48).

The gateway keeps the rule (test/bench/team_marker.py) and reads the file written here.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any

from ftx_durable import publish_record

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test" / "bench"))
import team_marker

#: The gateway's --team-marker file, in the node's configuration folder.
FILE = "team-marker.json"
COOL_DOWN_MIN = round(team_marker.COOL_DOWN_S / 60)
EVERYONE = "Everyone, one marker each"
TEAM = "One marker for each node's team"
#: What each distance is like, for the page. Simulated: team_marker_noise.py.
FEEL = {
    20: "20 m, may flicker",
    30: "30 m, steadier",
    50: "50 m, steadiest",
}


def current(conf: Path) -> team_marker.Choice:
    """Return what is chosen now. Never chosen is everyone."""
    try:
        return team_marker.read_choice((conf / FILE).read_text("utf-8"))
    except OSError:
        return team_marker.Choice()


def chosen(form: dict[str, str]) -> dict[str, Any]:
    """Turn a form into the setting, or raise ValueError saying what is wrong."""
    name = form.get("team_name", team_marker.DEFAULT_NAME).strip()
    if not team_marker.NAME.fullmatch(name):
        raise ValueError(
            "The team name can have letters, digits, spaces, - and _, up to 20"
        )
    try:
        leave_m = int(form.get("team_leave", team_marker.DEFAULT_LEAVE_M))
    except ValueError:
        leave_m = 0
    if leave_m not in team_marker.DISTANCES:
        raise ValueError("Pick a distance from the list")
    return {"on": form.get("team") == "1", "name": name, "leave_m": leave_m}


def write(conf: Path, setting: object) -> None:
    """As root: write the setting, once it has been read as the gateway reads it."""
    text = json.dumps(setting)
    # What the page asked for has crossed from its own user to root: check it again.
    if not isinstance(setting, dict) or set(setting) != {"on", "name", "leave_m"}:
        raise ValueError("not a team marker setting")
    if setting["on"] and not team_marker.read_choice(text).on:
        raise ValueError("not a team marker setting")
    publish_record(conf / FILE, text + "\n", public=True)


def setup_field(typed: dict[str, str]) -> str:
    """Return the first setup's one question."""
    return (
        _who(typed.get("team") == "1")
        + "<p class=hint>You can change this later on the setup page.</p>"
    )


def _who(on: bool) -> str:
    return (
        "<label>Who shows on LoRa<select name=team>"
        f"<option value=0{'' if on else ' selected'}>{EVERYONE}</option>"
        f"<option value=1{' selected' if on else ''}>{TEAM}</option></select></label>"
    )


def card(conf: Path, csrf: str) -> str:
    """Return the administrator page's setting."""
    now = current(conf)
    distances = "".join(
        f"<option value={m}{' selected' if m == now.leave_m else ''}>{text}</option>"
        for m, text in FEEL.items()
    )
    state = "one marker a team" if now.on else "everyone"

    return (
        f"<details><summary>Who shows on LoRa: {state}</summary>"
        "<form method=post action=team-marker>"
        f"<input type=hidden name=csrf value={csrf}>"
        + _who(now.on)
        + "<label>Team name<input name=team_name maxlength=20 "
        f'value="{html.escape(now.name)}"></label>'
        "<p class=hint>Each node adds its number, as in Fire Team 1 (6).</p>"
        "<label>Someone this far from the team gets their own marker"
        f"<select name=team_leave>{distances}</select></label>"
        f"<p class=hint>After going in or out, a person stays so for {COOL_DOWN_MIN} "
        "minutes, unless they are twice that far away.</p>"
        "<p class=hint>People on Wi-Fi or HaLow always see everyone. People with only "
        "LoRa see the team, so they cannot message one person in it. Chat to everyone "
        "and emergencies still carry each person's own name.</p>"
        "<button>Save</button></form></details>"
    )
