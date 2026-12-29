"""The setup page's list of this node's parts, and the job each one gets (FTX B-28).

ftx_hardware.py finds the parts and suggests the jobs. This holds what a person
changed, says it in plain words, and hands the result to the node file. A change
takes effect when the node is set up, so the setup Wi-Fi a person is on stays.
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ftx_hardware
from ftx_durable import publish_record
from ftx_render import SETUP_UPLINK

#: In the staging directory: the jobs a person chose, kept if the page restarts.
CHOSEN = "parts.json"
JOBS = ("phones", "mesh", "cable")
NOT_USED = "Not used"
NONE_HERE = "None found"


class Parts:
    """This node's radios and ports, and the job of each."""

    def __init__(
        self,
        staging: Path,
        sys_net: Callable[[], Path],
        radios: Callable[[], list[str]],
        channel: int | None,
        ask: Callable[[str], str | None] = ftx_hardware.ask_iw,
    ) -> None:
        """Read nothing yet: every page looks again, as parts come and go."""
        self.store, self.sys_net = staging / CHOSEN, sys_net
        self.radios, self.channel, self.ask = radios, channel, ask

    def look(self) -> tuple[ftx_hardware.Found | None, ftx_hardware.Plan]:
        """Return what is here and each part's job: the person's, else suggested."""
        found = ftx_hardware.scan(self.sys_net(), self.ask)
        if found is None:
            note = "This node's radios could not be read. Restart it, then look again."
            return None, ftx_hardware.Plan(None, None, (), (note,))
        chosen = self._chosen()
        if chosen is None:
            return found, ftx_hardware.suggest(found, self.channel)
        try:
            return found, ftx_hardware.choose(
                found, **chosen, mesh_channel=self.channel
            )
        except ftx_hardware.ChoiceError as e:
            # Unplugged since. Say so, and go on with what is here.
            plan = ftx_hardware.suggest(found, self.channel)
            note = f"Your choice changed: {e}"
            return found, ftx_hardware.Plan(
                plan.phones, plan.cable, plan.links, (note, *plan.notes)
            )

    def _chosen(self) -> dict[str, str] | None:
        try:
            kept = json.loads(self.store.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(kept, dict) or set(kept) != set(JOBS):
            return None
        return {k: str(v) for k, v in kept.items()}

    def save(self, form: dict[str, str]) -> None:
        """Keep a person's choice, or raise ChoiceError saying why it cannot work."""
        found = ftx_hardware.scan(self.sys_net(), self.ask)
        if found is None:
            raise ftx_hardware.ChoiceError("The radios could not be read. Try again.")
        chosen = {job: form.get(job, "") for job in JOBS}
        ftx_hardware.choose(found, **chosen, mesh_channel=self.channel)
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            publish_record(self.store, json.dumps(chosen))
        except OSError as e:
            why = "The choice could not be saved. Restart this node, then try again."
            raise ftx_hardware.ChoiceError(why) from e

    def apply(self, node: dict[str, Any]) -> dict[str, Any]:
        """Return the node file with this node's own Wi-Fi and network port."""
        _, plan = self.look()
        chosen = self._chosen()
        unused = SETUP_UPLINK if chosen and not chosen["cable"] else None
        mine = {
            "ap_interface": plan.phones,
            "uplink_interface": plan.cable or unused,
        }
        return {**node, **{k: v for k, v in mine.items() if v}}

    def links(self) -> list[dict[str, str]] | None:
        """Return the links to other nodes as the node file names them."""
        found, plan = self.look()
        return None if found is None else [dict(x) for x in plan.links]

    def links_now(self) -> list[dict[str, str]]:
        """Return the same links under the names the radios have right now.

        A radio tied to its address takes its fixed name at the next restart. A
        node that joins by radio needs it before that.
        """
        found, plan = self.look()
        if found is None:
            return []
        names = {r.address: r.name for r in found.radios if r.address}
        return [
            {
                "interface": names.get(x.get("address", ""), x["interface"]),
                "bearer": x["bearer"],
            }
            for x in plan.links
        ]

    # --- the page ---------------------------------------------------------------

    def summary(self) -> str:
        """List each job and the part that does it, for the page that picks a role."""
        found, plan = self.look()
        lora = self.radios()
        halow = any(x["bearer"] == "halow" for x in plan.links)
        wifi = next((x for x in self.links_now() if x["bearer"] == "wifi"), None)
        rows = [
            ("Wi-Fi for phones", plan.phones or ""),
            ("Link to other nodes", _links_said(halow, wifi, plan.cable)),
            ("LoRa radio", "Plugged in" if lora else ""),
        ]
        items = "".join(
            f"<li><b>{label}</b>: {html.escape(what) or 'none found'}</li>"
            for label, what in rows
        )
        notes = "".join(f"<p class=bad>{html.escape(n)}</p>" for n in plan.notes)
        change = "" if found is None else '<p><a href="parts">Change</a></p>'
        return (
            '<div class="card"><h2>This node has</h2>'
            f"<ul>{items}</ul>{notes}{change}</div>"
        )

    def form(self, note: str = "") -> str:
        """Let a person give each job to another part."""
        found, plan = self.look()
        if found is None:
            return f"<p class=bad>{html.escape(plan.notes[0])}</p>"
        mesh = next((x for x in self.links_now() if x["bearer"] == "wifi"), None)
        wifi = [r for r in found.radios if not r.halow]
        said = "".join(
            f"<li><b>{html.escape(r.name)}</b>: "
            f"{html.escape(ftx_hardware.describe(r, self.channel))}</li>"
            for r in found.radios
        )
        bad = f'<p class="note bad">{html.escape(note)}</p>' if note else ""
        return (
            f"{bad}<div class=card><form method=post action=parts>"
            + _pick(
                "Wi-Fi for phones",
                "phones",
                [r.name for r in wifi if r.can_host_phones()],
                plan.phones,
                optional=False,
            )
            + _pick(
                "Link to other nodes by Wi-Fi",
                "mesh",
                [r.name for r in wifi if r.can_mesh(self.channel)],
                mesh["interface"] if mesh else None,
            )
            + _pick("Network cable", "cable", list(found.ports), plan.cable)
            + "<button class=primary>Use these</button></form></div>"
            f"<div class=card><h2>What was found</h2><ul>{said}</ul>"
            "<p class=hint>Plugged something in just now? Reload this page. A HaLow "
            "radio is used by itself.</p></div>"
            '<p><a href="./">Back</a></p>'
        )


def missing(
    node: dict[str, Any], modules: dict[str, str | None] | None, lora: bool
) -> list[str]:
    """Say which parts this node was set up with and no longer has, and what to do.

    ``node`` is node.json, ``modules`` each interface's driver now. Nothing is said
    when they could not be read: the status page shows that as unknown.
    """
    said = []
    if modules is not None:
        drivers = node.get("mesh_drivers") or {}
        phones, cable = node.get("ap_interface"), node.get("uplink_interface")
        if phones and phones not in modules:
            said.append(
                f"The Wi-Fi adapter for phones ({phones}) is missing. Phones cannot "
                "join here. Plug it in, then restart this node."
            )
        for name in node.get("mesh_links") or []:
            halow = drivers.get(name) == ftx_hardware.HALOW
            what = "HaLow radio" if halow else "Wi-Fi link adapter"
            if name not in modules:
                said.append(
                    f"The {what} ({name}) is missing. Other nodes cannot be reached "
                    "by it. Plug it in, then restart this node."
                )
            elif modules[name] and drivers.get(name) not in (None, modules[name]):
                said.append(
                    f"The {what} ({name}) is a different kind now, so the link may "
                    "not work. Put the first one back, or set this node up again."
                )
        if cable and cable != SETUP_UPLINK and cable not in modules:
            said.append(
                f"The network port ({cable}) is missing. The radio links still work. "
                "If you use the cable, plug the port in, then restart this node."
            )
    if node.get("lora") and not lora:
        said.append(
            "The LoRa radio is missing. Messages cannot cross by LoRa, and people "
            "with only a Meshtastic radio are cut off. Plug it in."
        )
    return said


def _links_said(halow: bool, wifi: dict[str, str] | None, cable: str | None) -> str:
    ways = [
        *(["HaLow"] if halow else []),
        *([f"Wi-Fi ({wifi['interface']})"] if wifi else []),
        *([f"cable ({cable})"] if cable else []),
    ]
    return ", ".join(ways)


def _pick(
    label: str, name: str, options: list[str], now: str | None, *, optional: bool = True
) -> str:
    items = "".join(
        f"<option{' selected' if o == now else ''}>{html.escape(o)}</option>"
        for o in options
    )
    none = ""
    if optional or not options:
        word = NOT_USED if options else NONE_HERE
        none = f"<option value=''{'' if now else ' selected'}>{word}</option>"
    return f"<label>{label}<select name={name}>{items}{none}</select></label>"
