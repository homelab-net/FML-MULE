"""List the MULE's live camera in every TAK app's video list (B-51).

OpenTAKServer 1.8.4 lists the videos in its database. The live camera is not one of
those: it is there while the administrator has video on (ftx_video.py), and a host
that takes over must list it too. So it is added as the list is made. The app gets the
name it used for this server, and plays HLS from the portal: iTAK 2.12.3 (a real
iPhone), WinTAK 5.8.0.147 and ATAK 5.5.1.8 (an emulator) did so on 2026-12-29.
"""

from __future__ import annotations

import sys
from importlib.metadata import version
from pathlib import Path

NAME = "blueprints/marti_api/video_marti_api.py"
OLD = """                videos = db.session.execute(db.select(VideoStream)).scalars()
                videoconnections = Element("videoConnections")
"""
NEW = """                videos = [
                    *db.session.execute(db.select(VideoStream)).scalars(),
                    *ftx_live_camera(),
                ]
                videoconnections = Element("videoConnections")
"""
MARKER = """

# FTX: the live camera (ftx_video.py), while the administrator has it on.
def ftx_live_camera(setting="/etc/fml-ftx/video.json"):
    from types import SimpleNamespace

    try:
        with open(setting, encoding="utf-8") as file:
            if json.load(file) != {"on": True}:
                return []
    except (OSError, ValueError):
        return []
    feed = (
        "<feed><protocol>http</protocol><alias>Live camera</alias>"
        "<uid>fml-live-camera</uid><address/><port>80</port><roverPort>-1</roverPort>"
        "<ignoreEmbeddedKLV>false</ignoreEmbeddedKLV><preferredMacAddress/>"
        "<preferredInterfaceAddress/><path>/live/index.m3u8</path>"
        "<buffer>-1</buffer><timeout>12000</timeout><rtspReliable>0</rtspReliable></feed>"
    )
    return [SimpleNamespace(xml=feed)]
"""


def patch(source: str) -> str:
    """Add the entry once; refuse a file that is not the pinned one."""
    if MARKER in source:
        return source
    if source.count(OLD) != 1 or "\nimport json\n" not in "\n" + source:
        raise ValueError("pinned OTS video source differs")
    return source.replace(OLD, NEW).rstrip() + "\n" + MARKER


def main() -> None:
    """Patch the installed, version-checked file."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    path = Path(sys.argv[1]) / NAME
    source = patch(path.read_text("utf-8"))
    compile(source, str(path), "exec")
    path.write_text(source, "utf-8")


if __name__ == "__main__":
    main()
